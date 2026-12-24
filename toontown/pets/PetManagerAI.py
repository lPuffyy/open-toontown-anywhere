import random
import time
import traceback
from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject
from toontown.pets.PetZone import PetZone
from toontown.pets import PetUtil, PetTraits, PetMood
from toontown.pets.PetNameGenerator import PetNameGenerator

class PetManagerAI(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('PetManagerAI')

    SPAWN_DELAY = 8.0
    QUERY_TIMEOUT = 15.0
    MAX_SAVES_PER_TICK = 32

    def __init__(self, air):
        self.air = air
        self.toons = {}
        self.arrived = {}
        self.locations = {}
        self.zones = {}
        self.pets = {}
        self.loading = {}
        self.battleLoads = {}
        self.battleSnapshots = {}
        self.estateLoads = {}
        self.estatePets = {}
        self.retiring = {}
        self.retry = {}
        self.nextSave = {}
        if simbase.wantPets:
            self.accept('avatarEntered', self._toonEntered)
            self.accept('avatarExited', self._toonExited)
            for toon in list(air.doId2do.values()):
                if hasattr(toon, 'getPetId') and getattr(toon, 'isPlayerControlled', lambda: False)():
                    self._toonEntered(toon)
            taskMgr.doMethodLater(4.0, self.__watchToons, 'petMgrWatchToons')

    def _toonEntered(self, toon):
        previous = self.toons.get(toon.doId)
        if previous is toon:
            return
        if previous is not None:
            self._toonExited(previous)
        self.toons[toon.doId] = toon
        self.arrived[toon.doId] = time.monotonic()
        self.accept(toon.getZoneChangeEvent(), self._toonMoved, [toon])
        self._toonMoved(toon)

    def _toonMoved(self, toon, *_):
        old = self.locations.get(toon.doId)
        new = toon.getLocation()
        if old == new:
            return
        self.locations[toon.doId] = new
        if old in self.zones:
            self.zones[old].remove(toon.doId)
        if new in self.zones:
            self.zones[new].add(toon.doId)

    def _toonExited(self, toon):
        avId = toon.doId
        if self.toons.get(avId) is not toon:
            return
        self.ignore(toon.getZoneChangeEvent())
        del self.toons[avId]
        self.arrived.pop(avId, None)
        self.retry.pop(avId, None)
        self._cancelWorldLoad(avId)
        old = self.locations.pop(avId, None)
        if old in self.zones:
            self.zones[old].remove(avId)

    def getPetZone(self, pet):
        location = pet.getLocation()
        if location not in self.zones:
            from toontown.toon.DistributedToonAI import DistributedToonAI
            toons = self.air.getObjectsOfClassInZone(*location, DistributedToonAI)
            self.zones[location] = PetZone(self, location, toons)
            self._setEstateTraversal(location, True)
        return self.zones[location]

    def releasePetZone(self, location):
        del self.zones[location]
        self._setEstateTraversal(location, False)

    def _setEstateTraversal(self, location, active):
        estateMgr = self.air.estateMgr
        if estateMgr is None:
            return
        owner = estateMgr.getOwnerFromZone(location[1])
        if owner:
            estate = estateMgr.estate.get(owner)
            if estate is not None and estate.zoneId == location[1]:
                estate.setPetTraversal(active)

    def _snapshot(self, pet):
        brain = getattr(pet, 'brain', None)
        if brain is not None and brain.zone is not None:
            brain.zone.flush()
        fields = {'setLastSeenTimestamp': (int(time.time()),),
                  'setTrickAptitudes': (list(pet.getTrickAptitudes()),)}
        for comp in PetMood.PetMood.Components:
            name = comp[0].upper() + comp[1:]
            fields['set' + name] = (float(getattr(pet, 'get' + name)()),)
        return fields

    def _recordBattleSnapshot(self, pet, fields=None):
        petId = pet.doId
        entry = self.battleSnapshots.get(petId)
        if petId not in self.battleLoads or entry is None or entry[0] != pet.getOwnerId():
            return
        self.battleSnapshots[petId] = (entry[0], fields if fields is not None else self._snapshot(pet))

    def savePet(self, pet):
        if self.air.doId2do.get(pet.doId) is not pet or pet.isDeleted():
            return
        try:
            fields = self._snapshot(pet)
            self._recordBattleSnapshot(pet, fields)
            previous = getattr(pet, '_savedPetFields', {})
            changed = {key: value for key, value in fields.items()
                       if key == 'setLastSeenTimestamp' or value != previous.get(key)}
            self.air.dbInterface.updateObject(self.air.dbId, pet.doId,
                                              self.air.dclassesByName['DistributedPetAI'], changed)
            pet._savedPetFields = fields
        except Exception:
            self.notify.warning('could not save pet %s: %s' % (pet.doId, traceback.format_exc()))

    def _cancelQuery(self, context):
        cancel = getattr(self.air.dbInterface, 'cancelQueryObject', None)
        if context is not None and cancel is not None:
            cancel(context)

    def _cancelWorldLoad(self, avId):
        entry = self.loading.pop(avId, None)
        if entry is not None:
            self._cancelQuery(entry[2])

    def _backoff(self, avId, petId):
        oldId, attempts, _ = self.retry.get(avId, (None, 0, 0))
        attempts = min(attempts + 1, 5) if oldId == petId else 1
        self.retry[avId] = petId, attempts, time.monotonic() + 4 * 2 ** attempts

    def __canHavePet(self, zoneId, petOwnerId = None):
        """Pets come along in playgrounds and out in an estate's grounds, never into a house. In someone else's estate a pet may only
        stay while that estate's owner is out in the grounds too (the owner's own doodle is there whenever the owner is)."""
        from toontown.hood import ZoneUtil
        if ZoneUtil.isPlayground(zoneId):
            return True
        estateMgr = getattr(self.air, 'estateMgr', None)
        if estateMgr is None:
            return False
        ownerId = estateMgr.getOwnerFromZone(zoneId)
        if not ownerId or zoneId in estateMgr.getEstateHouseZones(ownerId):
            return False
        if petOwnerId is None or petOwnerId == ownerId:
            return True
        host = self.air.doId2do.get(ownerId)
        return host is not None and host.zoneId in estateMgr.getEstateZones(ownerId)

    def __watchToons(self, task):
        try:
            self.__watchToonsBody()
        except Exception:
            self.notify.warning('pet watch failed: ' + traceback.format_exc())
        return task.again

    def __watchToonsBody(self):
        now = time.monotonic()
        for petId, pet in list(self.retiring.items()):
            if self.air.doId2do.get(petId) is not pet:
                del self.retiring[petId]
        for avId in self.pets.keys() | self.toons.keys():
            try:
                self._watchOwner(avId, now)
            except Exception:
                self.notify.warning('pet watch failed for %s: %s' % (avId, traceback.format_exc()))
        due = sorted((deadline, avId) for avId, deadline in self.nextSave.items() if deadline <= now)
        for _, avId in due[:self.MAX_SAVES_PER_TICK]:
            self.savePet(self.pets[avId])
            self.nextSave[avId] = now + 60

    def _watchOwner(self, avId, now):
        av = self.toons.get(avId)
        if av is not None and self.air.doId2do.get(avId) is not av:
            self._toonExited(av)
            av = None
        petId = av.getPetId() if av is not None else 0
        eligible = bool(petId and self.__canHavePet(av.zoneId, avId))
        pet = self.pets.get(avId)
        if pet is not None and (self.air.doId2do.get(pet.doId) is not pet or pet.isDeleted()
                                or not eligible or pet.doId != petId or av.zoneId != pet.zoneId):
            if self.air.doId2do.get(pet.doId) is pet and not pet.isDeleted():
                self._recordBattleSnapshot(pet)
                pet.requestDelete()
                self.retiring[pet.doId] = pet
            del self.pets[avId]
            self.nextSave.pop(avId, None)
        if avId in self.loading:
            request, deadline, _ = self.loading[avId]
            sameLocation = eligible and request[:2] == (petId, av.zoneId)
            if not sameLocation or deadline <= now:
                self._cancelWorldLoad(avId)
                if sameLocation:
                    self._backoff(avId, petId)
        if eligible and petId in self.estatePets:
            estate, estatePet = self.estatePets[petId]
            if estatePet.getOwnerId() == avId:
                self.retireEstatePet(estate, estatePet)
        if (not eligible or now - self.arrived[avId] < self.SPAWN_DELAY
                or avId in self.pets or avId in self.loading or petId in self.air.doId2do
                or petId in self.battleLoads or petId in self.estateLoads or petId in self.retiring):
            return
        oldId, _, retryAt = self.retry.get(avId, (None, 0, 0))
        if oldId != petId or retryAt <= now:
            self.__spawn(av, petId, av.zoneId)

    def __spawn(self, av, petId, zoneId):
        avId = av.doId
        request = (petId, zoneId, object())
        deadline = time.monotonic() + self.QUERY_TIMEOUT
        self.loading[avId] = (request, deadline, None)

        def got(dclass, fields):
            entry = self.loading.get(avId)
            if entry is None or entry[0] is not request:
                return
            self.loading.pop(avId)
            if time.monotonic() >= deadline:
                self._backoff(avId, petId)
                return
            if (self.air.doId2do.get(avId) is not av
                    or av.getPetId() != petId or av.zoneId != zoneId
                    or not self.__canHavePet(zoneId, avId) or avId in self.pets
                    or petId in self.battleLoads or petId in self.estateLoads
                    or petId in self.air.doId2do or petId in self.retiring):
                return
            if fields is None or dclass is None:
                self._backoff(avId, petId)
                return
            if dclass.getName() != 'DistributedPet' or fields.get('setOwnerId', (0,))[0] != avId:
                self.notify.warning('ignoring invalid doodle %s for toon %s (dclass=%s, owner=%s)'
                                    % (petId, avId, dclass.getName(), fields.get('setOwnerId', (0,))[0]))
                self._backoff(avId, petId)
                return
            pet = self._generateWorldPet(avId, petId, zoneId, fields, av)
            self.pets[avId] = pet
            self.retry.pop(avId, None)
            self.nextSave[avId] = time.monotonic() + 4 + petId % 56

        def received(dclass, fields):
            try:
                got(dclass, fields)
            except Exception:
                self._backoff(avId, petId)
                self.notify.warning('could not spawn the pet of %s: %s' % (avId, traceback.format_exc()))

        try:
            context = self.air.dbInterface.queryObject(self.air.dbId, petId, received)
        except Exception:
            self._cancelWorldLoad(avId)
            self._backoff(avId, petId)
            raise
        entry = self.loading.get(avId)
        if entry is not None and entry[0] is request:
            self.loading[avId] = (request, deadline, context)

    def _generateWorldPet(self, avId, petId, zoneId, fields, av=None):
        from toontown.pets import DistributedPetAI

        def f(name, default=0):
            v = fields.get(name)
            return v[0] if v else default
        dna = [f('setHead', -1), f('setEars', -1), f('setNose', -1), f('setTail', -1), f('setBodyTexture'),
               f('setColor'), f('setColorScale'), f('setEyeColor'), f('setGender')]
        pet = DistributedPetAI.DistributedPetAI(self.air)
        # the look has to be on the pet before it is generated: a client builds the doodle's model from the values it is told at that
        # moment, and applying them afterwards (what the dna argument does) leaves every doodle default white
        pet.setHead(dna[0])
        pet.setEars(dna[1])
        pet.setNose(dna[2])
        pet.setTail(dna[3])
        pet.setBodyTexture(dna[4])
        pet.setColor(dna[5])
        pet.setColorScale(dna[6])
        pet.setEyeColor(dna[7])
        pet.setGender(dna[8])
        pet.setOwnerId(avId)
        if av is not None:
            pet.setHolidayDoodleLook(av.holidayDoodleLookFor(petId))
        if av is not None and zoneId == av.zoneId and (av.getX() or av.getY()):
            pet.spawnNear = (av.getX(), av.getY())       # appear beside its owner, not at a fixed spot (the owner's position is known once they have moved)
        pet.setPetName(f('setPetName', 'Doodle'))
        pet.setTraitSeed(f('setTraitSeed'))
        pet.setSafeZone(f('setSafeZone', zoneId))
        pet.setTraits([f(pet.getSetterName(name)) for name in PetTraits.getTraitNames()])
        pet.setLastSeenTimestamp(f('setLastSeenTimestamp', int(time.time())))
        for comp in PetMood.PetMood.Components:
            pet.requiredMoodComponents[comp] = f('set' + comp[0].upper() + comp[1:], 0.0)
        apt = fields.get('setTrickAptitudes')
        if apt:
            pet.trickAptitudes = list(apt[0])
        pet.doNotDeallocateChannel = True
        try:
            pet.generateWithRequiredAndId(petId, self.air.districtId, zoneId)
        except Exception:
            if self.air.doId2do.get(petId) is pet:
                self.air.requestDelete(pet)
                self.retiring[petId] = pet
            raise
        return pet

    def spawnEstatePet(self, estate, avId, petId):
        if (petId in self.air.doId2do or petId in self.estateLoads
                or petId in self.battleLoads or petId in self.retiring):
            return
        reservation = object()
        zoneId = estate.zoneId

        def release():
            entry = self.estateLoads.get(petId)
            if entry is None or entry[0] is not reservation:
                return False
            del self.estateLoads[petId]
            taskMgr.remove(entry[2])
            return True

        def expire(task):
            entry = self.estateLoads.get(petId)
            if release():
                self._cancelQuery(entry[3])
            return task.done

        def got(dclass, fields):
            if not release() or estate.petActivationClosed or estate.isDeleted():
                return
            if (avId in self.air.doId2do or petId in self.air.doId2do or dclass is None
                    or dclass.getName() != 'DistributedPet' or not fields
                    or fields.get('setOwnerId', (0,))[0] != avId):
                return
            try:
                pet = self._generateWorldPet(avId, petId, zoneId, fields)
                estate.activatedPetIds.append(petId)
                estate.activatedPets[petId] = pet
                self.estatePets[petId] = estate, pet
            except Exception:
                self.notify.warning('could not spawn estate doodle %s: %s' % (petId, traceback.format_exc()))

        timeout = taskMgr.doMethodLater(self.QUERY_TIMEOUT, expire, 'petEstateLoad-%s' % petId)
        self.estateLoads[petId] = reservation, estate, timeout, None
        try:
            context = self.air.dbInterface.queryObject(self.air.dbId, petId, got)
        except Exception:
            release()
            self.notify.warning('could not read estate doodle %s: %s' % (petId, traceback.format_exc()))
            return
        if petId in self.estateLoads and self.estateLoads[petId][0] is reservation:
            self.estateLoads[petId] = reservation, estate, timeout, context

    def cancelEstatePets(self, estate):
        for petId, (_, ownerEstate, timeout, context) in list(self.estateLoads.items()):
            if ownerEstate is estate:
                del self.estateLoads[petId]
                taskMgr.remove(timeout)
                self._cancelQuery(context)

    def retireEstatePet(self, estate, pet):
        petId = pet.doId
        if self.estatePets.get(petId) != (estate, pet):
            return
        if self.air.doId2do.get(petId) is pet and not pet.isDeleted():
            pet.requestDelete()
            self.retiring[petId] = pet
        del self.estatePets[petId]
        estate.activatedPets.pop(petId, None)
        estate.activatedPetIds.remove(petId)

    def spawnBattleProxy(self, avId, petId, zoneId, done, valid=lambda: True):
        """Make the doodle's stand-in for a battle (it can be called to attack) in the battle's zone, built from the pet's database record.
        done(proxy) is called with the new DistributedPetProxyAI, or None if it could not be made."""
        from toontown.pets import DistributedPetProxyAI

        if petId in self.battleLoads or petId in self.estateLoads:
            done(None)
            return
        owner = self.air.doId2do.get(avId)
        estatePet = self.estatePets.get(petId)
        worldPet = self.pets.get(avId) or self.retiring.get(petId)
        if worldPet is None and estatePet is not None:
            worldPet = estatePet[1]
        if worldPet is not None and worldPet.getOwnerId() != avId:
            worldPet = None
        snapshot = None
        if (worldPet is not None and worldPet.doId == petId
                and self.air.doId2do.get(petId) is worldPet and not worldPet.isDeleted()):
            snapshot = self._snapshot(worldPet)
        request = object()
        self.battleLoads[petId] = request
        if snapshot is not None:
            self.battleSnapshots[petId] = (avId, snapshot)
        timeout = None
        context = None
        waitTask = None
        receivedReply = False

        def finish(proxy=None):
            if self.battleLoads.get(petId) is not request:
                return
            del self.battleLoads[petId]
            self.battleSnapshots.pop(petId, None)
            if timeout is not None:
                taskMgr.remove(timeout)
            if waitTask is not None:
                taskMgr.remove(waitTask)
            done(proxy)

        def expired(task):
            self._cancelQuery(context)
            finish()
            return task.done

        def current():
            return (self.battleLoads.get(petId) is request and valid() and owner is not None
                    and self.air.doId2do.get(avId) is owner and owner.getPetId() == petId)

        timeout = taskMgr.doMethodLater(self.QUERY_TIMEOUT, expired, 'petBattleLoad-%s' % petId)

        def build(fields):
            if not current() or petId in self.air.doId2do:
                finish()
                return
            proxy = None
            try:
                def f(name, default=0):
                    v = fields.get(name)
                    return v[0] if v else default
                proxy = DistributedPetProxyAI.DistributedPetProxyAI(self.air)
                proxy.setHead(f('setHead', -1))
                proxy.setEars(f('setEars', -1))
                proxy.setNose(f('setNose', -1))
                proxy.setTail(f('setTail', -1))
                proxy.setBodyTexture(f('setBodyTexture'))
                proxy.setColor(f('setColor'))
                proxy.setColorScale(f('setColorScale'))
                proxy.setEyeColor(f('setEyeColor'))
                proxy.setGender(f('setGender'))
                proxy.setOwnerId(avId)
                owner = self.air.doId2do.get(avId)
                if owner and fields.get('setOwnerId', (0,))[0] == avId:
                    proxy.setHolidayDoodleLook(owner.holidayDoodleLookFor(petId))
                proxy.setPetName(f('setPetName', 'Doodle'))
                proxy.setTraitSeed(f('setTraitSeed'))
                proxy.setSafeZone(f('setSafeZone', zoneId))
                proxy.lastSeenTimestamp = f('setLastSeenTimestamp', int(time.time()))
                for traitName in PetTraits.getTraitNames():
                    setter = proxy.getSetterName(traitName)
                    getattr(proxy, setter)(f(setter, 0.0))
                for comp in PetMood.PetMood.Components:
                    proxy.requiredMoodComponents[comp] = f('set' + comp[0].upper() + comp[1:], 0.0)
                apt = fields.get('setTrickAptitudes')
                if apt:
                    proxy.trickAptitudes = list(apt[0])
                proxy.doNotDeallocateChannel = True
                proxy.generateWithRequiredAndId(petId, self.air.districtId, zoneId)
                proxy.broadcastDominantMood()
            except Exception:
                self.notify.warning('could not make the battle doodle %s for %s: %s' % (petId, avId, traceback.format_exc()))
                if proxy is not None and self.air.doId2do.get(petId) is proxy:
                    self.air.requestDelete(proxy)
                    self.retiring[petId] = proxy
                proxy = None
            finish(proxy)

        def got(dclass, fields):
            nonlocal waitTask
            if not current() or not fields or dclass is None or dclass.getName() != 'DistributedPet':
                return finish()
            if fields.get('setOwnerId', (0,))[0] != avId:
                return finish()
            fields = dict(fields)
            latest = self.battleSnapshots.get(petId)
            if latest is not None and latest[0] == avId:
                fields.update(latest[1])
            elif snapshot is not None:
                fields.update(snapshot)
            existing = self.air.doId2do.get(petId)
            if existing is None:
                return build(fields)
            if self.pets.get(avId) is existing:
                fields.update(self._snapshot(existing))
                del self.pets[avId]
                self.nextSave.pop(avId, None)
                existing.requestDelete()
                self.retiring[petId] = existing
            elif estatePet is not None and estatePet[1] is existing and existing.getOwnerId() == avId:
                fields.update(self._snapshot(existing))
                self.retireEstatePet(*estatePet)
            elif self.retiring.get(petId) is not existing or existing.getOwnerId() != avId:
                return finish()
            else:
                fields.update(self._snapshot(existing))

            def wait(task):
                if not current():
                    finish()
                    return task.done
                occupant = self.air.doId2do.get(petId)
                if occupant is None:
                    build(fields)
                    return task.done
                if occupant is not existing:
                    finish()
                    return task.done
                return task.again

            waitTask = taskMgr.doMethodLater(.25, wait, 'petClear-%s' % petId)

        def received(dclass, fields):
            nonlocal receivedReply
            if receivedReply:
                return
            receivedReply = True
            try:
                got(dclass, fields)
            except Exception:
                self.notify.warning('battle doodle %s failed: %s' % (petId, traceback.format_exc()))
                finish()

        try:
            context = self.air.dbInterface.queryObject(self.air.dbId, petId, received)
        except Exception:
            self.notify.warning('could not read the doodle %s: %s' % (petId, traceback.format_exc()))
            finish()

    def getAvailablePets(self, numPets, numClerks=1):
        """Seeds for the pets on offer; the same all day, new ones tomorrow."""
        day = int(time.time() // 86400)
        rng = random.Random(day)
        return sorted(rng.randint(0, 2 ** 20) for _ in range(numPets))

    def createNewPetFromSeed(self, avId, seed, nameIndex, gender, safeZoneId):
        av = self.air.doId2do.get(avId)
        if av is None:
            return
        name, dna, traitSeed = PetUtil.getPetInfoFromSeed(seed, safeZoneId)
        name = PetNameGenerator().getName(nameIndex)
        head, ears, nose, tail, body, color, colorScale, eyes, _ = dna
        traits = PetTraits.PetTraits(traitSeed, safeZoneId)
        fields = {'setOwnerId': (avId,), 'setPetName': (name,), 'setTraitSeed': (traitSeed,), 'setSafeZone': (safeZoneId,),
                  'setHead': (head,), 'setEars': (ears,), 'setNose': (nose,), 'setTail': (tail,), 'setBodyTexture': (body,),
                  'setColor': (color,), 'setColorScale': (colorScale,), 'setEyeColor': (eyes,), 'setGender': (gender,),
                  'setLastSeenTimestamp': (int(time.time()),), 'setTrickAptitudes': ([],)}
        for traitName in PetTraits.getTraitNames():
            fields['set' + traitName[0].upper() + traitName[1:]] = (traits.getTraitValue(traitName),)
        for comp in PetMood.PetMood.Components:
            fields['set' + comp[0].upper() + comp[1:]] = (0.0,)

        def created(petId):
            if not petId:
                self.notify.warning('could not create a pet for %s' % avId)
                return
            owner = self.air.doId2do.get(avId)
            if owner:
                owner.b_setHolidayDoodleSelection(0, 0)
                owner.b_setPetId(petId)

        self.air.dbInterface.createObject(self.air.dbId, self.air.dclassesByName['DistributedPetAI'], fields, created)

    def deleteToonsPet(self, avId):
        av = self.air.doId2do.get(avId)
        if av is not None and av.getPetId() != 0:
            av.b_setHolidayDoodleSelection(0, 0)
            av.b_setPetId(0)
