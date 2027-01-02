import json
import os
import time
import traceback

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectGlobalUD import DistributedObjectGlobalUD
from direct.distributed.PyDatagram import PyDatagram
from otp.distributed.OTPDCHelpers import otpAiFormatUpdate
from toontown.chat.ChatFilter import POLICY
from toontown.friends.ToonGroupsUD import ToonGroupsUDMixin
from toontown.makeatoon import Makeover

STATESERVER_OBJECT_DELETE_RAM = 2007
CHANNEL_CLIENT_BROADCAST = 4014
TOONTOWNCLIENT_FRIEND_OFFLINE = 3502


class ToonPresenceUD(DistributedObjectGlobalUD, ToonGroupsUDMixin):
    """Knows which toons are playing, in any district, and carries the messages that must reach a toon in another district:
    a friend coming or going, and the Go To (teleport to a friend) questions and answers. Each district's AI tells it when a
    toon arrives or leaves; a client can only ask it to pass a Go To message on to a friend."""
    notify = DirectNotifyGlobal.directNotify.newCategory('ToonPresenceUD')
    STATUS_FILE = '/ot/data/online.json'          # who is playing, for the Discord status script (counts only)
    STATUS_EVERY = 30.0

    def __init__(self, air):
        DistributedObjectGlobalUD.__init__(self, air)
        self.online = {}                    # avId -> set of that toon's friends' avIds (kept a moment after it leaves, see LEFT_GRACE)
        self.district = {}                  # avId -> name of the district the toon is in: the toons playing right now
        self.trueFriends = {}               # avId -> the toon's True Friends (friends with the friend code set): who may read its open chat as typed
        self.pendingRemovals = {}           # toAvId -> set of fromAvIds removed while toAvId was in disconnect grace period
        self.typedWhispersEnabled = simbase.config.GetBool('want-typed-private-whispers', False)
        self.detailsAsked = {}              # avId of a client -> when it last asked for a toon's details
        self.gracePeriod = simbase.config.GetFloat('avatar-disconnect-grace-period', 60.0)
        self.avatarSessionTokens = {}       # avId -> sessionToken
        self.avatarAccounts = {}            # avId -> accountId
        self.avId2districtId = {}           # avId -> districtId
        self.disconnectedAvatars = {}       # avId -> {'accountId', 'taskName', 'timestamp'}
        self.account2ghostedAv = {}         # accountId -> avId
        taskMgr.doMethodLater(self.STATUS_EVERY, self.__writeStatus, 'toonPresenceStatus')
        self.initGroups()                   # the group tracker (ToonGroupsUD.py)

    def __writeStatus(self, task):
        """Write how many toons are playing (in total and in each district) for the Discord status script. Counts only, no names."""
        try:
            counts = {}
            for avId in self.district:
                name = self.district[avId] or 'Unknown'
                counts[name] = counts.get(name, 0) + 1
            data = {'updated': int(time.time()), 'total': len(self.district), 'districts': counts}
            tmp = self.STATUS_FILE + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(data, f)
            os.replace(tmp, self.STATUS_FILE)
        except Exception:
            self.notify.warning('could not write the status file')
        return task.again

    # ---- from the districts
    # A toon changing district (or going through Go To) leaves its old district a moment before the new one reports it,
    # so its friends are told it left only if it has not turned up again by then.
    LEFT_GRACE = 30.0

    def avatarOnline(self, avId, friends, districtName, trueFriends=()):
        pending = self.pendingRemovals.pop(avId, None)
        friendsSet = set(friends) - (pending or set())
        self.trueFriends[avId] = set(trueFriends) - (pending or set())
        if self.online.get(avId) != friendsSet or self.district.get(avId) != districtName:
            self.notify.info('toon %s is playing in %s' % (avId, districtName))
        arrived = self.district.get(avId) != districtName
        # returning: this toon is already known (it just changed district, and the new district may report it before the old one reports it gone)
        returning = avId in self.online or taskMgr.hasTaskNamed(self.__leftTask(avId))
        taskMgr.remove(self.__leftTask(avId))
        known = self.online.get(avId, set())
        self.online[avId] = friendsSet
        self.district[avId] = districtName
        for friendId in friendsSet:
            if friendId in self.district:
                if avId in self.online.get(friendId, ()):
                    if returning and friendId in known:
                        # Either client may have missed an update while reconnecting. Resync both, including on the
                        # district's periodic refresh, without repeating the log on message (2 means quiet).
                        self.sendUpdateToAvatarId(friendId, 'friendOnline', [avId, 2])
                        self.sendUpdateToAvatarId(avId, 'friendOnline', [friendId, 2])
                    else:
                        self.sendUpdateToAvatarId(friendId, 'friendOnline', [avId, 1])
                        self.sendUpdateToAvatarId(avId, 'friendOnline', [friendId, 1])
            elif friendId not in self.online:
                # A friend's departure may have happened while this client was disconnected. Keep the district-change
                # grace period for friends still in self.online, but clear friends already known to have left.
                self.sendUpdateToAvatarId(avId, 'friendOnline', [friendId, 0])
        if arrived:
            messenger.send('toonPresenceOnline', [avId])          # (the party UberDOG sends the toon its invites and parties)
        if pending:
            for fromAvId in pending:
                self.__sendRemoveFriendToAI(avId, fromAvId)
                self.sendUpdateToAvatarId(avId, 'friendRemoved', [fromAvId])

    def avatarOffline(self, avId, districtName):
        if avId not in self.online or self.district.get(avId) != districtName:
            return                       # the toon already arrived in another district: this is the old district catching up
        self.notify.info('toon %s left %s' % (avId, districtName))
        self.district.pop(avId, None)
        # keep its friends (for when it turns up again) but stop Go To and the counts until then
        taskMgr.doMethodLater(self.LEFT_GRACE, self.__toldLeft, self.__leftTask(avId), extraArgs=[avId])

    @staticmethod
    def __leftTask(avId):
        return 'toonPresenceLeft-%d' % avId

    def __toldLeft(self, avId):
        if avId in self.district:
            return                       # it came back
        self.groupsToonGone(avId)
        messenger.send('toonPresenceOffline', [avId])
        friends = self.online.pop(avId, set())
        self.trueFriends.pop(avId, None)
        pending = self.pendingRemovals.pop(avId, None)
        if pending:
            for fromAvId in pending:
                self.__removeFriendFromOfflineDb(avId, fromAvId, attempt=1)
        for friendId in friends:
            if friendId in self.district and avId in self.online.get(friendId, ()):
                self.sendUpdateToAvatarId(friendId, 'friendOnline', [avId, 0])

    def districtSweep(self, districtName, avIds):
        """A district's full list of its toons, sent every minute: anyone we think is in that district but is not on the list left."""
        here = set(avIds)
        for avId in [a for a, d in self.district.items() if d == districtName and a not in here]:
            self.avatarOffline(avId, districtName)

    def friendshipMade(self, avIdA, avIdB):
        alreadyA = avIdB in self.online.get(avIdA, ())
        alreadyB = avIdA in self.online.get(avIdB, ())
        for me, other in ((avIdA, avIdB), (avIdB, avIdA)):
            pending = self.pendingRemovals.get(me)
            if pending is not None:
                pending.discard(other)
                if not pending:
                    self.pendingRemovals.pop(me, None)
            if me in self.online:
                self.online[me].add(other)
        if avIdA in self.district and avIdB in self.district:
            if not alreadyA:
                self.sendUpdateToAvatarId(avIdA, 'friendOnline', [avIdB, 1])
            if not alreadyB:
                self.sendUpdateToAvatarId(avIdB, 'friendOnline', [avIdA, 1])

    def trueFriendsPlaying(self, avId):
        """The toons that are playing now and are True Friends of this toon, from both sides (each has the other as a True Friend)."""
        return [friendId for friendId in self.trueFriends.get(avId, ())
                if friendId in self.district and avId in self.trueFriends.get(friendId, ())]

    def trueFriendsInSameDistrict(self, avId):
        """Mutual True Friends currently playing in the same district as avId."""
        here = self.district.get(avId)
        if not here:
            return []
        return [friendId for friendId in self.trueFriends.get(avId, ())
                if self.district.get(friendId) == here and avId in self.trueFriends.get(friendId, ())]

    def __sendRemoveFriendToAI(self, toAvId, fromAvId):
        nm = getattr(self.air, 'netMessenger', None)
        if nm is not None:
            try:
                nm.send('toonPresenceRemoveFriend', [toAvId, fromAvId])
            except Exception:
                self.notify.warning('could not notify district to remove friend %s from %s: %s' % (fromAvId, toAvId, traceback.format_exc()))

    # ---- ending a friendship: the other toon's district and phone are told so the removal sticks even if disconnected
    def relayRemoveFriend(self, toAvId):
        fromAvId = self.air.getAvatarIdFromSender()
        if not fromAvId or not toAvId or fromAvId == toAvId:
            return
        wasFriend = toAvId in self.online.get(fromAvId, ())
        if not wasFriend:
            return
        self.trueFriends.get(fromAvId, set()).discard(toAvId)
        self.trueFriends.get(toAvId, set()).discard(fromAvId)
        if fromAvId in self.online:
            self.online[fromAvId].discard(toAvId)
        if toAvId in self.district:
            if toAvId in self.online:
                self.online[toAvId].discard(fromAvId)
            self.pendingRemovals.setdefault(toAvId, set()).add(fromAvId)
            self.__sendRemoveFriendToAI(toAvId, fromAvId)
            self.sendUpdateToAvatarId(toAvId, 'friendRemoved', [fromAvId])
        elif toAvId in self.online:
            self.online[toAvId].discard(fromAvId)
            self.pendingRemovals.setdefault(toAvId, set()).add(fromAvId)
            self.__sendRemoveFriendToAI(toAvId, fromAvId)
            self.sendUpdateToAvatarId(toAvId, 'friendRemoved', [fromAvId])
        else:
            self.__removeFriendFromOfflineDb(toAvId, fromAvId, attempt=1)

    def __removeFriendFromOfflineDb(self, toAvId, fromAvId, attempt=1):
        if attempt == 1 and hasattr(self.air, 'getActivated'):
            def onActivated(activated):
                if activated:
                    self.pendingRemovals.setdefault(toAvId, set()).add(fromAvId)
                    self.__sendRemoveFriendToAI(toAvId, fromAvId)
                    return
                self.__updateOfflineRemoveDb(toAvId, fromAvId, attempt)
            self.air.getActivated(toAvId, onActivated)
            return
        self.__updateOfflineRemoveDb(toAvId, fromAvId, attempt)

    def __updateOfflineRemoveDb(self, toAvId, fromAvId, attempt=1):
        try:
            dclass = self.air.dclassesByName['DistributedToonUD']
            if dclass is None:
                self.notify.warning('could not remove friend %s from offline toon %s: DistributedToonUD missing' % (fromAvId, toAvId))
                return
        except Exception:
            self.notify.warning('could not look up DistributedToonUD for %s: %s' % (toAvId, traceback.format_exc()))
            return

        def got(dc, fields):
            try:
                if dc is None or not fields or 'setFriendsList' not in fields:
                    return
                current = [(entry[0], entry[1]) for entry in fields['setFriendsList'][0]]
                new = [entry for entry in current if entry[0] != fromAvId]
                if len(new) == len(current):
                    return

                def saved(result):
                    if result is not None and attempt < 3:
                        self.__updateOfflineRemoveDb(toAvId, fromAvId, attempt + 1)

                self.air.dbInterface.updateObject(self.air.dbId, toAvId, dclass, {'setFriendsList': (new,)},
                                                  {'setFriendsList': (current,)}, saved)
            except Exception:
                self.notify.warning('could not remove friend %s from offline toon %s: %s' % (fromAvId, toAvId, traceback.format_exc()))

        try:
            self.air.dbInterface.queryObject(self.air.dbId, toAvId, got, dclass=dclass, fieldNames=('setFriendsList',))
        except Exception:
            self.notify.warning('could not query offline toon %s to remove friend %s: %s' % (toAvId, fromAvId, traceback.format_exc()))

    # ---- whispers to a friend who is not in the sender's view: a client cannot send to an object it cannot see (Astron ejects it),
    # so the whisper goes through here. kind: 0 typed text, 1 Speed Chat, 2 custom Speed Chat, 3 emote
    def relayWhisper(self, toAvId, kind, value, text):
        fromAvId = self.air.getAvatarIdFromSender()
        if kind == 0:
            if not self.typedWhispersEnabled or fromAvId == toAvId:
                return
            # Friendship comes from the districts. Check both directions so one
            # stale list cannot authorize delivery after a friendship is removed.
            if not (self.__friends(fromAvId, toAvId) and self.__friends(toAvId, fromAvId)):
                return
            login = self.air.astronLoginManager if self.air.astronLoginManager is not None else self
            # District presence can outlive a disconnected or unloaded Toon.
            # Login (or ToonPresence under OtpGo) owns the authenticated avatar sessions.
            if (login.avatarAccounts.get(fromAvId) != self.air.getAccountIdFromSender()
                    or fromAvId not in login.avatarSessionTokens or toAvId not in login.avatarSessionTokens
                    or fromAvId in login.disconnectedAvatars or toAvId in login.disconnectedAvatars):
                return
            allowed, clean, seconds = POLICY.check(fromAvId, text, 'whisper', toAvId)
            if allowed:
                self.sendUpdateToAvatarId(toAvId, 'whisperFrom', [fromAvId, 0, 0, clean])
            elif getattr(self.air, 'chatAgent', None) is not None:
                self.air.chatAgent.notifyWhisperBlocked(fromAvId, seconds)
        elif kind in (1, 2, 3) and self.__friends(fromAvId, toAvId):
            self.sendUpdateToAvatarId(toAvId, 'whisperFrom', [fromAvId, kind, value, text[:256]])

    # ---- Go To: a toon asks a friend (in any district) if it can come to them
    def __friends(self, a, b):
        """True when a and b are both playing and b has a as a friend."""
        return a in self.district and b in self.district and a in self.online.get(b, ())

    # ---- another toon's details, for the toon details panel: read from the database, whether or not that toon is playing
    DETAILS_COOLDOWN = 0.5               # seconds a client must wait between two requests

    def requestAvatarDetails(self, avId):
        asker = self.air.getAvatarIdFromSender()
        if not asker or not avId:
            return
        now = time.time()
        if now - self.detailsAsked.get(asker, 0.0) < self.DETAILS_COOLDOWN:
            return
        self.detailsAsked[asker] = now
        if len(self.detailsAsked) > 500:
            self.detailsAsked = {a: t for a, t in self.detailsAsked.items() if now - t < 10.0}

        def refuse():
            self.sendUpdateToAvatarId(asker, 'avatarDetailsResponse', [avId, 1, b'', b'', [], 0, 0, 0, 0])

        def answer(dclass, fields):
            try:
                if dclass != self.air.dclassesByName['DistributedToonUD'] or not fields:
                    return refuse()

                def get(name, default):
                    value = fields.get(name)
                    return value[0] if value else default
                experience, inventory = get('setExperience', None), get('setInventory', None)
                if experience is None or inventory is None:
                    return refuse()
                self.sendUpdateToAvatarId(asker, 'avatarDetailsResponse', [avId, 0, experience, inventory,
                 list(get('setTrackAccess', [0, 0, 0, 0, 1, 1, 0])), get('setMaxHp', 15), get('setHp', 15),
                 get('setDefaultShard', 0), get('setLastHood', 0)])
            except Exception:
                self.notify.warning('could not answer a details request for toon %s: %s' % (avId, traceback.format_exc()))
                refuse()
        try:
            self.air.dbInterface.queryObject(self.air.dbId, avId, answer)
        except Exception:
            self.notify.warning('could not ask the database for toon %s: %s' % (avId, traceback.format_exc()))
            refuse()

    # ---- a toon's own doodle, for the call-a-doodle button in battle (the client cannot ask the database for a pet itself)
    def requestPetDetails(self, petId):
        asker = self.air.getAvatarIdFromSender()
        if not asker or not petId:
            return
        now = time.time()
        if now - self.detailsAsked.get(('pet', asker), 0.0) < self.DETAILS_COOLDOWN:
            return
        self.detailsAsked[('pet', asker)] = now

        def refuse():
            self.sendUpdateToAvatarId(asker, 'petDetailsResponse', [petId, 1, '', []])

        def answer(dclass, fields):
            try:
                if not fields or 'setPetName' not in fields:
                    return refuse()

                def get(name, default):
                    value = fields.get(name)
                    return value[0] if value else default
                if get('setOwnerId', 0) != asker:
                    return refuse()               # only the owner may ask
                look = [get('setHead', -1), get('setEars', -1), get('setNose', -1), get('setTail', -1), get('setBodyTexture', 0),
                        get('setColor', 0), get('setColorScale', 0), get('setEyeColor', 0), get('setGender', 0)]
                self.sendUpdateToAvatarId(asker, 'petDetailsResponse', [petId, 0, get('setPetName', 'Doodle'), look])
            except Exception:
                self.notify.warning('could not answer a doodle request for %s: %s' % (petId, traceback.format_exc()))
                refuse()
        try:
            self.air.dbInterface.queryObject(self.air.dbId, petId, answer)
        except Exception:
            self.notify.warning('could not ask the database for doodle %s: %s' % (petId, traceback.format_exc()))
            refuse()

    def relayTeleportQuery(self, toAvId):
        fromAvId = self.air.getAvatarIdFromSender()
        if self.__friends(fromAvId, toAvId):
            self.sendUpdateToAvatarId(toAvId, 'teleportQueryFrom', [fromAvId])
        else:
            # not playing, or not a friend: the asker is told it cannot be done
            self.sendUpdateToAvatarId(fromAvId, 'teleportResponseFrom', [toAvId, 0, 0, 0, 0])

    def relayTeleportResponse(self, toAvId, available, shardId, hoodId, zoneId):
        fromAvId = self.air.getAvatarIdFromSender()
        if self.__friends(fromAvId, toAvId):
            self.sendUpdateToAvatarId(toAvId, 'teleportResponseFrom', [fromAvId, available, shardId, hoodId, zoneId])

    def relayTeleportGiveup(self, toAvId):
        fromAvId = self.air.getAvatarIdFromSender()
        if self.__friends(fromAvId, toAvId):
            self.sendUpdateToAvatarId(toAvId, 'teleportGiveupFrom', [fromAvId])

    # ---- client configuration (typed whispers + moderator-added whitelist words) for OtpGo
    def requestClientConfig(self):
        extraWords = []
        try:
            with open('/ot/data/mod/whitelist_add.txt', encoding='utf-8') as f:
                extraWords = [w for w in f.read().split('\n') if w][:1000]
        except OSError:
            pass
        avId = self.air.getAvatarIdFromSender()
        accountId = self.air.getAccountIdFromSender()
        args = [extraWords, int(bool(self.typedWhispersEnabled))]
        if avId:
            self.sendUpdateToAvatarId(avId, 'clientConfig', args)
        elif accountId:
            self.sendUpdateToAccountId(accountId, 'clientConfig', args)

    # ---- makeover (replaces AstronLoginManager.requestMakeover under OtpGo)
    def requestMakeover(self, avId, dna, newName):
        accountId = self.air.getAccountIdFromSender()
        if not accountId:
            return

        def answer(result):
            self.sendUpdateToAccountId(accountId, 'makeoverResponse', [avId, result])

        accountDclass = self.air.dclassesByName.get('Account') or self.air.dclassesByName.get('AccountUD')
        if not avId or accountDclass is None:
            answer(Makeover.FAILED)
            return

        def onAccount(dclass, fields):
            if dclass is None or not fields or 'ACCOUNT_AV_SET' not in fields:
                answer(Makeover.FAILED)
                return
            avList = list(fields['ACCOUNT_AV_SET'][0])
            if avId not in avList:
                self.notify.warning('account %s tried to make over avatar %s not in its list' % (accountId, avId))
                channel = self.GetAccountConnectionChannel(accountId)
                self.air.eject(channel, 152, 'Tried to make over an avatar not in the account!')
                return
            self.air.dbInterface.queryObject(self.air.dbId, avId, onAvatar)

        def onAvatar(dclass, fields):
            toonDclass = self.air.dclassesByName['DistributedToonUD']
            if dclass != toonDclass or not fields:
                answer(Makeover.FAILED)
                return
            try:
                oldDna = fields['setDNAString'][0]
                problem = Makeover.problem(oldDna, dna)
                if problem:
                    self.notify.warning('makeover of %s refused: %s' % (avId, problem))
                    answer(Makeover.NOT_ALLOWED)
                    return

                cost = Makeover.cost()
                money = fields.get('setMoney', (0,))[0]
                bank = fields.get('setBankMoney', (0,))[0]
                if money + bank < cost:
                    answer(Makeover.NOT_ENOUGH_BEANS)
                    return

                fromJar = min(money, cost)
                newFields = {
                    'setDNAString': (dna,),
                    'setMoney': (money - fromJar,),
                    'setBankMoney': (bank - (cost - fromJar),),
                }
                oldFields = {
                    'setDNAString': (oldDna,),
                    'setMoney': (money,),
                    'setBankMoney': (bank,),
                }
                oldTops = fields.get('setClothesTopsList', ([],))[0]
                oldBottoms = fields.get('setClothesBottomsList', ([],))[0]
                tops, bottoms = Makeover.preserveClothes(oldDna, dna, oldTops, oldBottoms)
                for field, before, after in (
                    ('setClothesTopsList', oldTops, tops),
                    ('setClothesBottomsList', oldBottoms, bottoms),
                ):
                    if list(before) != after:
                        newFields[field] = (after,)
                        oldFields[field] = (before,)
                if newName:
                    newFields['WishNameState'] = ('OPEN',)
                    newFields['WishName'] = ('',)
                    oldFields['WishNameState'] = (fields['WishNameState'][0],)
                    oldFields['WishName'] = (fields['WishName'][0],)

                def onUpdated(updatedFields):
                    if updatedFields:
                        answer(Makeover.FAILED)
                        return
                    self.air.writeServerEvent('makeover', avId, accountId, '%d|%d' % (cost, newName))
                    answer(Makeover.OK)

                self.air.dbInterface.updateObject(
                    self.air.dbId, avId, toonDclass, newFields, oldFields, onUpdated
                )
            except Exception:
                self.notify.warning('makeover of %s failed: %s' % (avId, traceback.format_exc()))
                answer(Makeover.FAILED)

        self.air.dbInterface.queryObject(
            self.air.dbId, accountId, onAccount, dclass=accountDclass, fieldNames=('ACCOUNT_AV_SET',)
        )

    # ---- mobile reconnect / ghosted-avatar grace & district-down cleanup (OtpGo)
    def sendAvatarDisconnectedState(self, avId, disconnected):
        avDclass = self.air.dclassesByName['DistributedToonUD']
        dg = otpAiFormatUpdate(avDclass, 'setDisconnectedState', avId, avId, self.air.ourChannel, [disconnected])
        self.air.send(dg)

    def sendAvatarGraceTimedOut(self, avId):
        avDclass = self.air.dclassesByName['DistributedToonUD']
        dg = otpAiFormatUpdate(avDclass, 'setGraceTimedOut', avId, avId, self.air.ourChannel, [1])
        self.air.send(dg)

    def cancelGhostedAvatar(self, avId):
        info = self.disconnectedAvatars.pop(avId, None)
        if not info:
            return False
        taskMgr.remove(info['taskName'])
        accountId = info['accountId']
        if self.account2ghostedAv.get(accountId) == avId:
            del self.account2ghostedAv[accountId]
        return True

    def registerAvatarSession(self, accountId, avId, sessionToken):
        if not accountId or not avId or not sessionToken:
            return
        wasGhosted = False
        info = self.disconnectedAvatars.get(avId)
        if info and info['accountId'] == accountId:
            wasGhosted = self.cancelGhostedAvatar(avId)
        self.avatarSessionTokens[avId] = sessionToken
        self.avatarAccounts[avId] = accountId
        if wasGhosted:
            self.notify.info('Avatar %s (account %s) reconnected within grace period' % (avId, accountId))
            self.sendAvatarDisconnectedState(avId, 0)

    def handleAvatarCleanDisconnect(self, accountId, avId):
        if not avId:
            return
        if self.avatarAccounts.get(avId) not in (None, accountId):
            return
        self.cancelGhostedAvatar(avId)
        self.avatarSessionTokens.pop(avId, None)
        self.avatarAccounts.pop(avId, None)
        self.avId2districtId.pop(avId, None)

    def handleAvatarConnectionLost(self, accountId, avId, sessionToken):
        if self.avatarSessionTokens.get(avId) != sessionToken:
            return
        if avId in self.disconnectedAvatars:
            return
        taskName = 'avatar-grace-timeout-%d' % avId
        self.disconnectedAvatars[avId] = {
            'accountId': accountId,
            'taskName': taskName,
            'timestamp': time.time(),
        }
        self.account2ghostedAv[accountId] = avId
        self.air.setOwner(avId, 0)
        self.sendAvatarDisconnectedState(avId, 1)
        taskMgr.doMethodLater(self.gracePeriod, self._handleGraceTimeout, taskName, extraArgs=[avId], appendTask=True)

    def _handleGraceTimeout(self, avId, task):
        self.finalizeGhostedAvatar(avId, graceTimedOut=True)
        return task.done

    def finalizeGhostedAvatar(self, avId, graceTimedOut=False):
        info = self.disconnectedAvatars.pop(avId, None)
        if not info:
            return
        taskMgr.remove(info['taskName'])
        accountId = info['accountId']
        if self.account2ghostedAv.get(accountId) == avId:
            del self.account2ghostedAv[accountId]
        self.unloadAvatarFromServer(accountId, avId, graceTimedOut=graceTimedOut)

    def unloadAvatarFromServer(self, accountId, avId, graceTimedOut=False):
        self.avatarSessionTokens.pop(avId, None)
        self.avatarAccounts.pop(avId, None)
        self.avId2districtId.pop(avId, None)
        if graceTimedOut:
            self.sendAvatarGraceTimedOut(avId)
        channel = self.GetAccountConnectionChannel(accountId)
        cleanupDg = PyDatagram()
        cleanupDg.addServerHeader(avId, channel, STATESERVER_OBJECT_DELETE_RAM)
        cleanupDg.addUint32(avId)
        self.air.send(cleanupDg)
        offlineDg = PyDatagram()
        offlineDg.addServerHeader(CHANNEL_CLIENT_BROADCAST, channel, TOONTOWNCLIENT_FRIEND_OFFLINE)
        offlineDg.addUint32(avId)
        self.air.send(offlineDg)

    def setAvatarDistrict(self, avId, districtId):
        self.avId2districtId[avId] = districtId

    def handleDistrictDown(self, districtId):
        self.notify.warning('District %s went down; cleaning up active avatars and disconnecting clients.' % districtId)
        affectedAvIds = [
            avId for avId in (
                set(self.avId2districtId.keys())
                | set(self.avatarSessionTokens.keys())
                | set(self.disconnectedAvatars.keys())
            )
            if self.avId2districtId.get(avId) == districtId
        ]
        for avId in affectedAvIds:
            self.cancelGhostedAvatar(avId)
            self.avatarSessionTokens.pop(avId, None)
            self.avId2districtId.pop(avId, None)
            accountId = self.avatarAccounts.pop(avId, None)
            channel = self.GetAccountConnectionChannel(accountId) if accountId else self.air.ourChannel
            cleanupDg = PyDatagram()
            cleanupDg.addServerHeader(avId, channel, STATESERVER_OBJECT_DELETE_RAM)
            cleanupDg.addUint32(avId)
            self.air.send(cleanupDg)
            if accountId:
                self.air.eject(channel, 153, 'The district you were playing on has been reset.')
