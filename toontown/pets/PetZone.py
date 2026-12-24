"""Shared awareness candidates and social mood changes for one pet zone."""
class PetZone:
    def __init__(self, manager, location, toons):
        self.manager = manager
        self.location = location
        self.ids = list(toons)
        self.indices = {doId: index for index, doId in enumerate(self.ids)}
        self.pets = {}
        self.changes = []
        self.task = None

    def _record(self, arrived):
        if self.pets:
            self.changes.append(arrived)
            if self.task is None:
                self.task = taskMgr.doMethodLater(0, self._flushTask, 'petZoneMood')

    def add(self, doId):
        if doId not in self.indices:
            self.indices[doId] = len(self.ids)
            self.ids.append(doId)
            self._record(True)

    def remove(self, doId):
        index = self.indices.pop(doId, None)
        if index is None:
            return
        last = self.ids.pop()
        if index < len(self.ids):
            self.ids[index] = last
            self.indices[last] = index
        self._record(False)

    def enter(self, brain):
        count = len(self.ids)
        self.add(brain.pet.doId)
        self.pets[brain] = len(self.changes)
        if count:
            brain.pet.lerpMoods({'excitement': 1 - .3 ** count,
                                 'loneliness': .6 ** count - 1})

    def leave(self, brain):
        self.pets.pop(brain, None)
        self.remove(brain.pet.doId)
        if not self.pets:
            self.flush()
            self.manager.releasePetZone(self.location)

    def _flushTask(self, task):
        self.task = None
        self.flush()
        return task.done

    def flush(self):
        if self.task is not None:
            taskMgr.remove(self.task)
            self.task = None
        if not self.changes:
            return

        # Compose the lerps backwards so every join offset can be applied
        # in constant time, including arrivals and departures in the same frame.
        suffixes = [(1., 1., 0.)]
        for arrived in reversed(self.changes):
            excitement, loneliness, offset = suffixes[-1]
            if arrived:
                suffixes.append((excitement * .3, loneliness * .6, offset))
            else:
                suffixes.append((excitement, loneliness * .9, offset + loneliness * .1))
        self.changes.clear()
        for brain, start in list(self.pets.items()):
            excitement, loneliness, offset = suffixes[-1 - start]
            self.pets[brain] = 0
            if brain.pet._closing:
                continue
            mood = brain.pet.mood
            brain.pet.setMoodComponents({
                'excitement': 1 - (1 - mood.getComponent('excitement')) * excitement,
                'loneliness': mood.getComponent('loneliness') * loneliness + offset,
            })
