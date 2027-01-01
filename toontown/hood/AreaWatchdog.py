"""Gets a player out of a grey (or black) screen between areas, whatever caused it.

It watches for the symptom, not for one cause: the player has left one area and the next one is not on screen. The screen
then stays empty for good, because an error while an area loads or starts leaves nothing running that would carry on.
The first time, the player is taken to the playground of the area they were going to. If that sticks as well, they go back
to sign-in. Each time a line starting with AREA STUCK says which step it was."""
import traceback

from direct.directnotify.DirectNotifyGlobal import directNotify
from direct.task import Task
from direct.task.TaskManagerGlobal import taskMgr

from toontown.hood.QuietZoneState import QuietZoneState

# Steps of a move that wait for an answer keep one of these tasks, and have their own message and time limit.
WAITING_TASKS = ('waitingForDatabase', 'goHomeFailed')
# States in which a Place is not (or no longer) running.
IDLE_PLACE_STATES = ('start', 'final')
# Destinations that run without a Place.
PLACELESS = ('minigame', 'golfcourse', 'racetrack')
# Destinations whose Place stays in its first state until the server has built the level and sent all of its rooms.
LEVELS = ('factoryInterior', 'mintInterior', 'stageInterior', 'countryClubInterior')


def stateName(fsm):
    try:
        return fsm.getCurrentState().getName()
    except Exception:
        return None


def forceState(fsm, name):
    """Put a ClassicFSM in a state without running any exit or enter code. An error during a transition leaves the FSM
    marked as "in transition", and it then refuses every later request."""
    fsm._ClassicFSM__currentState = fsm.getStateNamed(name)
    fsm._ClassicFSM__internalStateInFlux = 0


class AreaWatchdog:
    notify = directNotify.newCategory('AreaWatchdog')
    TaskName = 'areaWatchdog'
    Period = 0.5
    # Seconds with no area and nothing being waited for. A frame counts for at most a second, so a slow phone that is
    # busy loading (one very long frame) does not use the time up.
    StuckTime = 5.0
    # The same, before the move has reached a step with a time limit of its own (asking for a party's zone), and while a
    # Cog facility's Place waits for its level.
    UnknownTime = 60.0

    def __init__(self, playGame):
        self.playGame = playGame
        self.requestStatus = {}
        self.waited = 0.0
        self.retried = False

    def start(self, requestStatus):
        """A move to another area has begun."""
        self.requestStatus = dict(requestStatus or {})
        self.waited = 0.0
        taskMgr.remove(self.TaskName)
        task = taskMgr.doMethodLater(self.Period, self.__check, self.TaskName)
        task.lastCheck = globalClock.getRealTime()

    def stop(self):
        taskMgr.remove(self.TaskName)
        self.retried = False

    def __isPlaying(self):
        return (stateName(base.cr.loginFSM) == 'playingGame'
                and stateName(base.cr.gameFSM) not in ('gameOff', 'closeShard', None))

    def __hasArrived(self):
        if stateName(base.cr.gameFSM) != 'playGame' or QuietZoneState.Queue:
            return False
        if self.requestStatus.get('loader') in PLACELESS or self.requestStatus.get('where') in PLACELESS:
            return not self.playGame.fsm.isInternalStateInFlux()
        fsm = getattr(self.playGame.getPlace(), 'fsm', None)
        if stateName(fsm) in IDLE_PLACE_STATES + (None,):
            return False
        # (an error while the place's first state starts, such as a teleport in, leaves it in transition for good)
        return not fsm.isInternalStateInFlux()

    def __isWaitingForLevel(self):
        if self.requestStatus.get('where') not in LEVELS or QuietZoneState.Queue:
            return False
        fsm = getattr(self.playGame.getPlace(), 'fsm', None)
        return stateName(fsm) == 'start' and not fsm.isInternalStateInFlux()

    def __check(self, task):
        now = globalClock.getRealTime()
        elapsed, task.lastCheck = min(now - task.lastCheck, 1.0), now
        if not self.__isPlaying() or self.__hasArrived():
            self.retried = False
            return Task.done
        if any(taskMgr.hasTaskNamed(name) for name in WAITING_TASKS):
            self.waited = 0.0
            return Task.again
        self.waited += elapsed
        started = QuietZoneState.Queue or stateName(self.playGame.fsm) != 'start' or base.cr.gameFSM.isInternalStateInFlux()
        if self.waited < (self.StuckTime if started and not self.__isWaitingForLevel() else self.UnknownTime):
            return Task.again
        self.__rescue()
        return Task.done

    def describe(self):
        quiet = [stateName(getattr(state, 'fsm', None)) for state, status in QuietZoneState.Queue]
        hood = self.playGame.hood
        place = self.playGame.getPlace()
        status = self.requestStatus
        return 'game=%s area=%s hood=%s quietZone=%s place=%s/%s going to zone=%s where=%s how=%s district=%s' % (
            stateName(base.cr.gameFSM), stateName(self.playGame.fsm), stateName(getattr(hood, 'fsm', None)), quiet or None,
            place.__class__.__name__ if place else None, stateName(getattr(place, 'fsm', None)),
            status.get('zoneId'), status.get('where'), status.get('how'), status.get('shardId'))

    def __rescue(self):
        # Between districts, or with the game's own states broken, there is no area to go back to.
        canRetry = (not self.retried and stateName(base.cr.gameFSM) == 'playGame'
                    and not base.cr.gameFSM.isInternalStateInFlux())
        try:
            step = self.describe()
        except Exception:
            step = 'unknown'
        self.notify.warning('AREA STUCK: %s; %s' % (step, 'trying the playground' if canRetry else 'back to sign-in'))
        if canRetry:
            self.retried = True
            try:
                # (this starts the watchdog again, through QuietZoneState.enter)
                if self.playGame.restartStuckArea(self.requestStatus):
                    return
            except Exception:
                self.notify.warning('AREA STUCK: the retry failed:\n%s' % traceback.format_exc())
        self.stop()
        self.__signIn()

    def __signIn(self):
        try:
            base.cr.returnToTitle()
        except Exception:
            # Leaving the broken area normally can hit the same error; go to the title without it.
            self.notify.warning('AREA STUCK: normal exit failed:\n%s' % traceback.format_exc())
            forceState(base.cr.loginFSM, 'title')
            base.cr.enterTitle()
