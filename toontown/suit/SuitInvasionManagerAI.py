import json
import os
import random
import time
from direct.directnotify import DirectNotifyGlobal
from toontown.battle import SuitBattleGlobals
from toontown.suit import SuitDNA
from toontown.toonbase import GameConfig
from toontown.toonbase import ToontownGlobals

class SuitInvasionManagerAI:
    """One Cog invasion at a time in this district. Summoned by a Toon, or started now and then by itself, like the live game's."""
    notify = DirectNotifyGlobal.directNotify.newCategory('SuitInvasionManagerAI')
    RandomCogCount = 1000
    RandomDelay = (10 * 60, 25 * 60)       # seconds between one random invasion ending (or the server starting) and the next
    EXCLUDED = ()
    DurationMinutes = 30                     # an invasion also ends by itself after this long (gameconfig.json: invasion_minutes), so one nobody finishes does not run forever
    SAFE_DISTRICTS = ('Silly Meadow',)       # districts that never have an invasion

    def __init__(self, air):
        self.air = air
        self.cogType = None
        self.skeleton = 0
        self.numSuits = 0
        self.total = 0
        self.nextUpdate = 0
        self.endsAt = 0.0
        self.startedAt = 0 # when the current invasion began (0 = no invasion)

    def getInvadingCog(self):
        if self.cogType is None:
            return None, 0
        return self.cogType, self.skeleton

    def getInvading(self):
        return self.cogType is not None

    def isSafeDistrict(self):
        return getattr(self.air, 'districtName', '') in self.SAFE_DISTRICTS

    def scheduleRandom(self, first=True):
        if self.isSafeDistrict():
            return
        taskMgr.remove('suitInvasionRandom')
        delay = random.uniform(60, 4 * 60) if first else random.uniform(*self.RandomDelay)      # the first one comes soon after the district opens
        taskMgr.doMethodLater(delay, self.__randomInvasion, 'suitInvasionRandom')

    def __bagFile(self):
        district = ''.join(c if c.isalnum() else '_' for c in (getattr(self.air, 'districtName', '') or 'district'))
        return '/ot/data/invasion_bag_%s.json' % district

    def __nextRandomCog(self):
        """The next cog from this district's shuffled bag: every cog type comes once before any comes twice (the bag is kept in the data folder, so a restart does not reset it)."""
        names = [n for n in SuitDNA.suitHeadTypes if n not in self.EXCLUDED]
        bag = []
        try:
            with open(self.__bagFile(), encoding='utf-8') as f:
                bag = [n for n in json.load(f) if n in names]
        except (OSError, ValueError):
            bag = []
        if not bag:
            bag = list(names)
            random.shuffle(bag)
            last = getattr(self, 'lastRandomCog', None)
            if len(bag) > 1 and bag[-1] == last:          # the cog dealt first (taken from the end) must not repeat the previous one
                bag[0], bag[-1] = bag[-1], bag[0]
        cog = bag.pop()
        self.lastRandomCog = cog
        try:
            path = self.__bagFile()
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(bag, f)
            os.replace(path + '.tmp', path)
        except OSError:
            self.notify.warning('could not save the invasion bag')
        return cog

    def __randomInvasion(self, task):
        if not self.getInvading():
            self.startInvasion(self.__nextRandomCog(), self.RandomCogCount, random.random() < 0.1)
        self.scheduleRandom(False)
        return task.done

    def startInvasion(self, cogType, numSuits, skeleton=False):
        if self.isSafeDistrict() or self.getInvading() or cogType not in SuitDNA.suitHeadTypes:
            return False
        self.cogType = cogType
        self.skeleton = 1 if skeleton else 0
        self.numSuits = self.total = int(numSuits)
        self.nextUpdate = self.total - max(1, self.total // 10)
        self.notify.warning('invasion begins: %s x%d skeleton=%d' % (cogType, numSuits, self.skeleton))
        self.__broadcast(ToontownGlobals.SuitInvasionBegin)
        taskMgr.remove('suitInvasionTimeout')
        seconds = max(0.1, float(GameConfig.get('invasion_minutes', self.DurationMinutes))) * 60
        self.endsAt = time.time() + seconds
        self.startedAt = int(time.time()) # timestamp when the invasion started
        taskMgr.doMethodLater(seconds, self.__timeout, 'suitInvasionTimeout')
        taskMgr.remove('suitInvasionTick')
        taskMgr.doMethodLater(60.0, self.__tick, 'suitInvasionTick')
        self.__publish()
        self.__pushNotice()
        return True

    def secondsLeft(self):
        return max(0, int(self.endsAt - time.time() + 0.999)) if self.getInvading() else 0

    def minutesLeft(self):
        return (self.secondsLeft() + 59) // 60

    def __tick(self, task):
        """Every minute the district's statistics are sent again, so every client's countdown on the Districts page stays true."""
        if not self.getInvading():
            return task.done
        self.__publish()
        return task.again

    def __pushNotice(self):
        """Ask the server's push service (docker/auth_service.py) to tell the players who turned on Cog invasion notifications. It reads this file
        every few seconds; it keeps one message per few minutes so three districts invading at once is not three messages."""
        try:
            folder = '/ot/data/push'
            if not os.path.isdir(folder):
                return
            attrs = SuitBattleGlobals.SuitAttributes.get(self.cogType)
            plural = 'Skelecogs' if self.skeleton else (attrs['pluralname'] if attrs else 'Cogs')
            district = getattr(self.air, 'districtName', '') or 'Toontown'
            text = '%s are invading %s! About %d minutes left. Join the fight!' % (plural, district, self.minutesLeft())
            with open(os.path.join(folder, 'auto.jsonl'), 'a') as f:
                f.write(json.dumps({'topic': 'invasions', 'title': 'Cog invasion!', 'text': text[:200], 'url': '/play/'}) + '\n')
        except Exception:
            self.notify.warning('could not queue the invasion notification', exc_info=True)

    def __timeout(self, task):
        self.notify.warning('invasion of %s ends: time is up with %d left' % (self.cogType, self.numSuits))
        self.stopInvasion()
        return task.done

    def stopInvasion(self):
        if not self.getInvading():
            return
        taskMgr.remove('suitInvasionTimeout')
        taskMgr.remove('suitInvasionTick')
        self.endsAt = 0.0
        self.startedAt = 0 # reset the timestamp after the invasion ends
        self.__broadcast(ToontownGlobals.SuitInvasionEnd)
        self.cogType = None
        self.skeleton = 0
        self.numSuits = self.total = 0
        self.__publish()
        for sp in list(getattr(self.air, 'suitPlanners', {}).values()):
            try:
                sp.flyAwayInvasionSuits()
            except Exception:
                self.notify.warning('could not send the invasion Cogs away', exc_info=True)

    def handleSuitDefeated(self):
        if not self.getInvading():
            return
        self.numSuits -= 1
        if self.numSuits <= 0:
            self.stopInvasion()
            return
        if self.numSuits <= self.nextUpdate:
            self.nextUpdate = self.numSuits - max(1, self.total // 10)
            self.__broadcast(ToontownGlobals.SuitInvasionUpdate)
        self.__publish()

    def sendBulletin(self, avId):
        if self.getInvading() and getattr(self.air, 'newsManager', None):
            self.air.newsManager.sendUpdateToAvatarId(avId, 'setInvasionStatus', [ToontownGlobals.SuitInvasionBulletin, self.cogType, self.numSuits, self.skeleton])

    def __broadcast(self, msgType):
        if getattr(self.air, 'newsManager', None):
            self.air.newsManager.sendUpdate('setInvasionStatus', [msgType, self.cogType, max(0, self.numSuits), self.skeleton])

    def __publish(self):
        """Let the Districts page in every district see this one's invasion."""
        stats = getattr(self.air, 'districtStats', None)
        if stats is not None:
            stats.b_setInvasion(self.cogType or '', self.skeleton, ToontownGlobals.packInvasionRemaining(max(0, self.numSuits), self.secondsLeft()))
        self.__writeStatus()

    STATUS_DIR = '/ot/data/invasions'
    def __statusFile(self):
        """The path of this district's invasion file, e.g. Toon Valley -> /ot/data/invasions/Toon_Valley.json."""
        district = ''.join(c if c.isalnum() else '_' for c in (getattr(self.air, 'districtName', '') or 'district'))
        return os.path.join(self.STATUS_DIR, district + '.json')

    def __writeStatus(self):
        """Save this district's invasion to its file for /api/invasions (docker/auth_service.py). No invasion: no file."""
        try:
            path = self.__statusFile()
            if not self.getInvading(): # no invasion: remove the file, so this district drops off the list
                if os.path.exists(path):
                    os.remove(path)
                return
            os.makedirs(self.STATUS_DIR, exist_ok=True)
            attrs = SuitBattleGlobals.SuitAttributes.get(self.cogType)
            # some Cog names hold a hidden \x03 (where a long name may wrap in the game's speech bubbles): keep the plain name
            data = {'district': self.air.districtName, 'asOf': int(time.time()), 'startTimestamp': self.startedAt,
                    'cogType': self.cogType, 'type': attrs['name'].replace('\x03', '') if attrs else 'Cog',
                    'skeleton': bool(self.skeleton), 'remaining': max(0, self.numSuits),
                    'total': self.total, 'endsAt': int(self.endsAt)}
            with open(path + '.tmp', 'w') as f:
                json.dump(data, f)
            os.replace(path + '.tmp', path)
        except Exception as e:
            # this must never stop the invasion or a battle: just note it in the district's log
            self.notify.warning('could not write the invasion status file: %s' % e)
