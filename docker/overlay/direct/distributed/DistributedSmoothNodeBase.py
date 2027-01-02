"""DistributedSmoothNodeBase module: contains the DistributedSmoothNodeBase class"""

from .ClockDelta import globalClockDelta
from direct.task import Task
from direct.task.TaskManagerGlobal import taskMgr
from direct.showbase.PythonUtil import randFloat
from panda3d.core import ConfigVariableBool, Datagram, ClockObject
from panda3d.direct import CDistributedSmoothNodeBase, DCPacker
import math

from enum import IntEnum


class _OTPSmoothNodeBase:
    """Pure-Python smooth node sender emitting OTP msgTypes (24 client / 2004 AI)."""
    F_new_x, F_new_y, F_new_z, F_new_h, F_new_p, F_new_r = 1, 2, 4, 8, 16, 32
    EPS = 0.01
    CLIENT_OBJECT_UPDATE_FIELD = 24
    STATESERVER_OBJECT_UPDATE_FIELD = 2004

    def __init__(self):
        self._repository = None
        self._is_ai = False
        self._ai_id = 0
        self._clock_delta = None
        self._currL = [0, 0]
        self._node_path = None
        self._dclass = None
        self._do_id = 0
        self._store_xyz = [0.0, 0.0, 0.0]
        self._store_hpr = [0.0, 0.0, 0.0]
        self._store_stop = False

    def setRepository(self, repository, isAI, aiId):
        self._repository = repository
        self._is_ai = bool(isAI)
        self._ai_id = aiId

    def setClockDelta(self, clockDelta):
        self._clock_delta = clockDelta

    def initialize(self, nodePath, dclass, doId):
        self._node_path = nodePath
        self._dclass = dclass
        self._do_id = doId
        p = nodePath.getPos()
        h = nodePath.getHpr()
        self._store_xyz = [p[0], p[1], p[2]]
        self._store_hpr = [h[0], h[1], h[2]]
        self._store_stop = False

    def sendEverything(self):
        self._currL[0] = self._currL[1]
        self.d_setSmPosHprL(*self._store_xyz, *self._store_hpr, self._currL[0])

    @staticmethod
    def _only(flags, compare):
        return (flags & compare) != 0 and (flags & ~compare) == 0

    def _scan(self, idxs_xyz, idxs_hpr):
        pos = self._node_path.getPos()
        hpr = self._node_path.getHpr()
        flags = 0
        for i, f in zip(range(3), (self.F_new_x, self.F_new_y, self.F_new_z)):
            if i in idxs_xyz and abs(self._store_xyz[i] - pos[i]) > self.EPS:
                self._store_xyz[i] = pos[i]
                flags |= f
        for i, f in zip(range(3), (self.F_new_h, self.F_new_p, self.F_new_r)):
            if i in idxs_hpr and abs(self._store_hpr[i] - hpr[i]) > self.EPS:
                self._store_hpr[i] = hpr[i]
                flags |= f
        return flags

    def broadcastPosHprFull(self):
        flags = self._scan((0, 1, 2), (0, 1, 2))
        x, y, z = self._store_xyz
        h, p, r = self._store_hpr
        F = self
        if self._currL[0] != self._currL[1]:
            self._currL[0] = self._currL[1]
            self._store_stop = False
            self.d_setSmPosHprL(x, y, z, h, p, r, self._currL[0])
        elif flags == 0:
            if not self._store_stop:
                self._store_stop = True
                self.d_setSmStop()
        else:
            self._store_stop = False
            o = self._only
            if o(flags, F.F_new_h):
                self.d_setSmH(h)
            elif o(flags, F.F_new_z):
                self.d_setSmZ(z)
            elif o(flags, F.F_new_x | F.F_new_y):
                self.d_setSmXY(x, y)
            elif o(flags, F.F_new_x | F.F_new_z):
                self.d_setSmXZ(x, z)
            elif o(flags, F.F_new_x | F.F_new_y | F.F_new_z):
                self.d_setSmPos(x, y, z)
            elif o(flags, F.F_new_h | F.F_new_p | F.F_new_r):
                self.d_setSmHpr(h, p, r)
            elif o(flags, F.F_new_x | F.F_new_y | F.F_new_h):
                self.d_setSmXYH(x, y, h)
            elif o(flags, F.F_new_x | F.F_new_y | F.F_new_z | F.F_new_h):
                self.d_setSmXYZH(x, y, z, h)
            else:
                self.d_setSmPosHpr(x, y, z, h, p, r)

    def broadcastPosHprXyh(self):
        flags = self._scan((0, 1), (0,))
        x, y, _z = self._store_xyz
        h = self._store_hpr[0]
        if flags == 0:
            if not self._store_stop:
                self._store_stop = True
                self.d_setSmStop()
        else:
            self._store_stop = False
            if self._only(flags, self.F_new_h):
                self.d_setSmH(h)
            elif self._only(flags, self.F_new_x | self.F_new_y):
                self.d_setSmXY(x, y)
            else:
                self.d_setSmXYH(x, y, h)

    def broadcastPosHprXy(self):
        flags = self._scan((0, 1), ())
        x, y, _z = self._store_xyz
        if flags == 0:
            if not self._store_stop:
                self._store_stop = True
                self.d_setSmStop()
        else:
            self._store_stop = False
            self.d_setSmXY(x, y)

    def setCurrL(self, l):
        self._currL[1] = l

    def printCurrL(self):
        print("printCurrL: sent l:", self._currL[1], "last set l:", self._currL[0])

    def _begin(self, name):
        packer = DCPacker()
        field = self._dclass.getFieldByName(name)
        if self._is_ai:
            packer.rawPackUint8(1)
            packer.rawPackUint64(self._do_id)
            packer.rawPackUint64(self._ai_id)
            packer.rawPackUint16(self.STATESERVER_OBJECT_UPDATE_FIELD)
        else:
            packer.rawPackUint16(self.CLIENT_OBJECT_UPDATE_FIELD)
        packer.rawPackUint32(self._do_id)
        packer.rawPackUint16(field.getNumber())
        packer.beginPack(field)
        packer.push()
        return packer

    def _finish(self, packer):
        delta = float(self._clock_delta.delta)
        local_time = ClockObject.getGlobalClock().getRealTime()
        net_time = int(math.floor((local_time - delta) * 100.0 + 0.5))
        net_time = ((net_time + 0x8000) & 0xFFFF) - 0x8000
        packer.packInt(net_time)
        packer.pop()
        if packer.endPack():
            self._repository.sendDatagram(Datagram(packer.getBytes()))
        else:
            raise ValueError("Node position out of range for DC file or unexpected pack error")

    def _send(self, name, *values, l=None):
        packer = self._begin(name)
        if l is not None:
            packer.packUint64(l)
        for v in values:
            packer.packDouble(v)
        self._finish(packer)

    def d_setSmStop(self):
        self._send("setSmStop")

    def d_setSmH(self, h):
        self._send("setSmH", h)

    def d_setSmZ(self, z):
        self._send("setSmZ", z)

    def d_setSmXY(self, x, y):
        self._send("setSmXY", x, y)

    def d_setSmXZ(self, x, z):
        self._send("setSmXZ", x, z)

    def d_setSmPos(self, x, y, z):
        self._send("setSmPos", x, y, z)

    def d_setSmHpr(self, h, p, r):
        self._send("setSmHpr", h, p, r)

    def d_setSmXYH(self, x, y, h):
        self._send("setSmXYH", x, y, h)

    def d_setSmXYZH(self, x, y, z, h):
        self._send("setSmXYZH", x, y, z, h)

    def d_setSmPosHpr(self, x, y, z, h, p, r):
        self._send("setSmPosHpr", x, y, z, h, p, r)

    def d_setSmPosHprL(self, x, y, z, h, p, r, l):
        self._send("setSmPosHprL", x, y, z, h, p, r, l=self._currL[0])


class DummyTaskClass:
    def setDelay(self, blah):
        pass


DummyTask = DummyTaskClass()


class DistributedSmoothNodeBase:
    """common base class for DistributedSmoothNode and DistributedSmoothNodeAI
    """

    class BroadcastTypes(IntEnum):
        FULL = 0
        XYH = 1
        XY = 2

    def __init__(self):
        self.__broadcastPeriod = None

    def generate(self):
        if ConfigVariableBool('astron-support', True):
            self.cnode = CDistributedSmoothNodeBase()
        else:
            self.cnode = _OTPSmoothNodeBase()
        self.cnode.setClockDelta(globalClockDelta)
        self.d_broadcastPosHpr = None

    def disable(self):
        del self.cnode
        # make sure our task is gone
        self.stopPosHprBroadcast()

    def delete(self):
        pass

    def b_clearSmoothing(self):
        self.d_clearSmoothing()
        self.clearSmoothing()

    def d_clearSmoothing(self):
        self.sendUpdate("clearSmoothing", [0])

    ### posHprBroadcast ###

    def getPosHprBroadcastTaskName(self):
        # presumably, we have a doId at this point
        return "sendPosHpr-%s" % self.doId

    def setPosHprBroadcastPeriod(self, period):
        # call this at any time to change the delay between broadcasts
        self.__broadcastPeriod = period

    def getPosHprBroadcastPeriod(self):
        # query the current delay between broadcasts
        return self.__broadcastPeriod

    def stopPosHprBroadcast(self):
        taskMgr.remove(self.getPosHprBroadcastTaskName())
        # Delete this callback because it maintains a reference to self
        self.d_broadcastPosHpr = None

    def posHprBroadcastStarted(self):
        return self.d_broadcastPosHpr is not None

    def wantSmoothPosBroadcastTask(self):
        return True

    def startPosHprBroadcast(self, period=.2, stagger=0, type=None):
        if self.cnode is None:
            self.initializeCnode()

        BT = DistributedSmoothNodeBase.BroadcastTypes
        if type is None:
            type = BT.FULL
        # set the broadcast type
        self.broadcastType = type

        broadcastFuncs = {
            BT.FULL: self.cnode.broadcastPosHprFull,
            BT.XYH:  self.cnode.broadcastPosHprXyh,
            BT.XY:  self.cnode.broadcastPosHprXy,
        }
        # this comment is here so it will show up in a grep for 'def d_broadcastPosHpr'
        self.d_broadcastPosHpr = broadcastFuncs[self.broadcastType]

        # Set stagger to non-zero to randomly delay the initial task execution
        # over 'period' seconds, to spread out task processing over time
        # when a large number of SmoothNodes are created simultaneously.
        taskName = self.getPosHprBroadcastTaskName()

        # Set up telemetry optimization variables
        self.cnode.initialize(self, self.dclass, self.doId)

        self.setPosHprBroadcastPeriod(period)
        # Broadcast our initial position
        self.b_clearSmoothing()
        self.cnode.sendEverything()

        # remove any old tasks
        taskMgr.remove(taskName)
        # spawn the new task
        delay = 0.
        if stagger:
            delay = randFloat(period)
        if self.wantSmoothPosBroadcastTask():
            taskMgr.doMethodLater(self.__broadcastPeriod + delay,
                                  self._posHprBroadcast, taskName)

    def _posHprBroadcast(self, task=DummyTask):
        # TODO: we explicitly stagger the initial task timing in
        # startPosHprBroadcast; we should at least make an effort to keep
        # this task accurately aligned with its period and starting time.
        self.d_broadcastPosHpr()
        task.setDelay(self.__broadcastPeriod)
        return Task.again

    def sendCurrentPosition(self):
        # if we're not currently broadcasting, make sure things are set up
        if self.d_broadcastPosHpr is None:
            self.cnode.initialize(self, self.dclass, self.doId)
        self.cnode.sendEverything()
