"""Internal repository for LittleToonCat/OtpGo (classic Disney OTP wire protocol).

Replaces AstronInternalRepository while preserving the same API surface expected
by ToontownUDRepository, ToontownAIRepository, DistributedObjectAI/UD, and all
existing AI/UD managers.
"""
from panda3d.core import SocketAddress, SocketUDPOutgoing, URLSpec, UniqueIdAllocator
from panda3d.direct import DCPacker

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.AstronNetMessenger import AstronNetMessenger
from direct.distributed.ConnectionRepository import ConnectionRepository
from direct.distributed.PyDatagram import PyDatagram
from direct.showbase.PythonUtil import makeList
from direct.task.TaskManagerGlobal import taskMgr

from otp.distributed.OTPDCHelpers import otpAiFormatUpdate, packRequiredDefaults
from otp.distributed.OTPDatabaseInterface import (
    DBSERVER_CREATE_STORED_OBJECT_RESP,
    DBSERVER_GET_STORED_VALUES_RESP,
    OTPDatabaseInterface,
)

# OtpGo Control messages (util/types.go & util/msgtypes.go)
CONTROL_MESSAGE = 4001
CONTROL_SET_CHANNEL = 2001
CONTROL_REMOVE_CHANNEL = 2002
CONTROL_SET_CON_NAME = 2004
CONTROL_SET_CON_URL = 2005
CONTROL_ADD_RANGE = 2008
CONTROL_REMOVE_RANGE = 2009
CONTROL_ADD_POST_REMOVE = 2010
CONTROL_CLEAR_POST_REMOVES = 2011

# OtpGo StateServer messages
STATESERVER_OBJECT_GENERATE_WITH_REQUIRED = 2001
STATESERVER_OBJECT_GENERATE_WITH_REQUIRED_OTHER = 2003
STATESERVER_OBJECT_UPDATE_FIELD = 2004
STATESERVER_OBJECT_DELETE_RAM = 2007
STATESERVER_OBJECT_SET_ZONE = 2008
STATESERVER_OBJECT_CHANGE_ZONE = 2009
STATESERVER_OBJECT_LOCATE = 2022
STATESERVER_OBJECT_LOCATE_RESP = 2023
STATESERVER_OBJECT_LEAVING_AI_INTEREST = 2033
STATESERVER_ADD_AI_RECV = 2045
STATESERVER_OBJECT_CREATE_WITH_REQUIRED_CONTEXT = 2050
STATESERVER_SHARD_REST = 2061
STATESERVER_OBJECT_ENTER_AI_RECV = 2067
STATESERVER_OBJECT_SET_OWNER_RECV = 2070

# OtpGo DBSS messages
DBSS_OBJECT_GET_ACTIVATED = 2207
DBSS_OBJECT_GET_ACTIVATED_RESP = 2208

# OtpGo ClientAgent messages
CLIENT_AGENT_EJECT = 3004
CLIENT_AGENT_GET_NETWORK_ADDRESS = 3006
CLIENT_AGENT_GET_NETWORK_ADDRESS_RESP = 3007
CLIENT_AGENT_ADD_SESSION_OBJECT = 3012
CLIENT_AGENT_SET_STATE = 3000
CLIENT_AGENT_SET_INTEREST = 3106
CLIENT_SET_FIELD_SENDABLE = 120

_MSG_NAMES = {v: k for k, v in dict(globals()).items() if isinstance(v, int) and k.isupper()}


class OTPInternalRepository(ConnectionRepository):
    notify = DirectNotifyGlobal.directNotify.newCategory('OTPInternalRepository')
    dbId = 4003

    def __init__(self, baseChannel, serverId=None, dcFileNames=None,
                 dcSuffix='AI', connectMethod=None, threadedNet=None):
        if connectMethod is None:
            connectMethod = self.CM_NATIVE
        ConnectionRepository.__init__(self, connectMethod, config, hasOwnerView=False, threadedNet=threadedNet)
        self.setClientDatagram(False)
        self.dcSuffix = dcSuffix
        if hasattr(self, 'setVerbose') and self.config.GetBool('verbose-internalrepository'):
            self.setVerbose(1)

        self.serverId = self.config.GetInt('air-stateserver', 0) or None
        if serverId is not None:
            self.serverId = serverId

        maxChannels = self.config.GetInt('air-channel-allocation', 1000000)
        self.minChannel = baseChannel
        self.maxChannel = baseChannel + maxChannels - 1
        self.channelAllocator = UniqueIdAllocator(self.minChannel, self.maxChannel)
        self._registeredChannels = set()

        self.__contextCounter = 0
        self.__callbacks = {}

        self.netMessenger = AstronNetMessenger(self)
        self.dbInterface = OTPDatabaseInterface(self)

        self.ourChannel = self.allocateChannel()

        self.eventLogId = self.config.GetString('eventlog-id', 'AIR:%d' % self.ourChannel)
        self.eventSocket = None
        eventLogHost = self.config.GetString('eventlog-host', '')
        if eventLogHost:
            if ':' in eventLogHost:
                host, port = eventLogHost.split(':', 1)
                self.setEventLogHost(host, int(port))
            else:
                self.setEventLogHost(eventLogHost)

        self.readDCFile(dcFileNames)

    # ---- Compatibility stubs for DistributedObjectAI ----
    def startTrackRequestDeletedDO(self, do):
        pass

    def stopTrackRequestDeletedDO(self, do):
        pass

    # ---- Channels & control headers ----
    def getContext(self):
        self.__contextCounter = (self.__contextCounter + 1) & 0xFFFFFFFF
        return self.__contextCounter

    def allocateChannel(self):
        return self.channelAllocator.allocate()

    def deallocateChannel(self, channel):
        self.channelAllocator.free(channel)

    def _addControlHeader(self, dg, code):
        dg.addUint8(1)
        dg.addUint64(CONTROL_MESSAGE)
        dg.addUint16(code)

    def registerForChannel(self, channel):
        if channel in self._registeredChannels:
            return
        self._registeredChannels.add(channel)
        dg = PyDatagram()
        self._addControlHeader(dg, CONTROL_SET_CHANNEL)
        dg.addUint64(channel)
        self.send(dg)

    def unregisterForChannel(self, channel):
        if channel not in self._registeredChannels:
            return
        self._registeredChannels.remove(channel)
        dg = PyDatagram()
        self._addControlHeader(dg, CONTROL_REMOVE_CHANNEL)
        dg.addUint64(channel)
        self.send(dg)

    def addPostRemove(self, dg):
        """OtpGo CONTROL_ADD_POST_REMOVE takes only the datagram blob (no ourChannel prefix)."""
        dg2 = PyDatagram()
        self._addControlHeader(dg2, CONTROL_ADD_POST_REMOVE)
        dg2.addBlob(dg.getMessage())
        self.send(dg2)

    def clearPostRemove(self):
        """OtpGo CONTROL_CLEAR_POST_REMOVES takes no payload (no ourChannel prefix)."""
        dg = PyDatagram()
        self._addControlHeader(dg, CONTROL_CLEAR_POST_REMOVES)
        self.send(dg)

    def getAccountIdFromSender(self):
        return (self.getMsgSender() >> 32) & 0xFFFFFFFF

    def getAvatarIdFromSender(self):
        return self.getMsgSender() & 0xFFFFFFFF

    def _getMsgName(self, msgId):
        return makeList(_MSG_NAMES.get(msgId, f'UNKNOWN MESSAGE: {msgId}'))[0]

    # ---- Incoming message dispatch ----
    def handleDatagram(self, di):
        msgType = self.getMsgType()

        if msgType == STATESERVER_OBJECT_UPDATE_FIELD:
            self.handleUpdateField(di)
        elif msgType == STATESERVER_OBJECT_ENTER_AI_RECV:
            self.handleObjEntry(di)
        elif msgType in (STATESERVER_OBJECT_LEAVING_AI_INTEREST, STATESERVER_OBJECT_DELETE_RAM):
            self.handleObjExit(di)
        elif msgType == STATESERVER_OBJECT_CHANGE_ZONE:
            self.handleObjLocation(di)
        elif msgType in (DBSERVER_CREATE_STORED_OBJECT_RESP, DBSERVER_GET_STORED_VALUES_RESP):
            self.dbInterface.handleDatagram(msgType, di)
        elif msgType == DBSS_OBJECT_GET_ACTIVATED_RESP:
            self.handleGetActivatedResp(di)
        elif msgType == STATESERVER_OBJECT_LOCATE_RESP:
            self.handleGetLocationResp(di)
        elif msgType == CLIENT_AGENT_GET_NETWORK_ADDRESS_RESP:
            self.handleGetNetworkAddressResp(di)
        elif msgType >= 20000:
            self.netMessenger.handle(msgType, di)
        else:
            self.notify.warning('Received message with unknown MsgType=%d' % msgType)

    def handleUpdateField(self, di):
        doId = di.getUint32()
        do = self.doId2do.get(doId)
        if do is not None:
            do.dclass.receiveUpdate(do, di)

    def handleObjLocation(self, di):
        doId = di.getUint32()
        parentId = di.getUint32()
        zoneId = di.getUint32()
        do = self.doId2do.get(doId)
        if not do:
            self.notify.warning('Received location for unknown doId=%d!' % doId)
            return
        do.setLocation(parentId, zoneId)

    def handleObjEntry(self, di):
        # OtpGo STATESERVER_OBJECT_ENTER_AI_RECV:
        # context:u32, parent:u32, zone:u32, dclassId:u16, doId:u32, requiredFields..., otherCount:u16, otherFields...
        _context = di.getUint32()
        parentId = di.getUint32()
        zoneId = di.getUint32()
        classId = di.getUint16()
        doId = di.getUint32()

        if classId not in self.dclassesByNumber:
            self.notify.warning('Received entry for unknown dclass=%d! (Object %d)' % (classId, doId))
            return

        if doId in self.doId2do:
            return

        dclass = self.dclassesByNumber[classId]
        do = dclass.getClassDef()(self)
        do.dclass = dclass
        do.doId = doId
        do.doNotDeallocateChannel = True
        self.addDOToTables(do, location=(parentId, zoneId))

        do.generate()
        do.updateAllRequiredOtherFields(dclass, di)

    def handleObjExit(self, di):
        doId = di.getUint32()
        if doId not in self.doId2do:
            self.notify.warning('Received AI exit for unknown object %d' % doId)
            return
        do = self.doId2do[doId]
        self.removeDOFromTables(do)
        do.delete()
        do.sendDeleteEvent()

    def handleGetActivatedResp(self, di):
        ctx = di.getUint32()
        doId = di.getUint32()
        activated = di.getUint8()
        cb = self.__callbacks.pop(ctx, None)
        if cb is None:
            self.notify.warning('Received unexpected DBSS_OBJECT_GET_ACTIVATED_RESP (ctx: %d)' % ctx)
            return
        cb(doId, activated)

    def getActivated(self, doId, callback):
        ctx = self.getContext()
        self.__callbacks[ctx] = callback
        dg = PyDatagram()
        dg.addServerHeader(doId, self.ourChannel, DBSS_OBJECT_GET_ACTIVATED)
        dg.addUint32(ctx)
        dg.addUint32(doId)
        self.send(dg)

    def getLocation(self, doId, callback):
        ctx = self.getContext()
        self.__callbacks[ctx] = callback
        dg = PyDatagram()
        dg.addServerHeader(doId, self.ourChannel, STATESERVER_OBJECT_LOCATE)
        dg.addUint32(ctx)
        self.send(dg)

    def handleGetLocationResp(self, di):
        ctx = di.getUint32()
        doId = di.getUint32()
        parentId = di.getUint32()
        zoneId = di.getUint32()
        cb = self.__callbacks.pop(ctx, None)
        if cb is None:
            self.notify.warning('Received unexpected STATESERVER_OBJECT_LOCATE_RESP (ctx: %d)' % ctx)
            return
        cb(doId, parentId, zoneId)

    def getNetworkAddress(self, clientId, callback):
        ctx = self.getContext()
        self.__callbacks[ctx] = callback
        dg = PyDatagram()
        dg.addServerHeader(clientId, self.ourChannel, CLIENT_AGENT_GET_NETWORK_ADDRESS)
        dg.addUint32(ctx)
        self.send(dg)

    def handleGetNetworkAddressResp(self, di):
        ctx = di.getUint32()
        remoteIp = di.getString()
        remotePort = di.getUint16()
        localIp = di.getString()
        localPort = di.getUint16()
        cb = self.__callbacks.pop(ctx, None)
        if cb is None:
            self.notify.warning('Received unexpected CLIENT_AGENT_GET_NETWORK_ADDRESS_RESP (ctx: %d)' % ctx)
            return
        cb(remoteIp, remotePort, localIp, localPort)

    # ---- Outgoing helpers ----
    def sendUpdate(self, do, fieldName, args):
        self.sendUpdateToChannel(do, do.doId, fieldName, args)

    def sendUpdateToChannel(self, do, channelId, fieldName, args):
        dclass = do.dclass
        field = dclass.getFieldByName(fieldName)
        dg = otpAiFormatUpdate(field, do.doId, channelId, self.ourChannel, args)
        self.send(dg)

    def sendActivate(self, doId, parentId, zoneId, dclass=None, fields=None):
        """Activate a DBSS-backed object on OtpGo via STATESERVER_OBJECT_CREATE_WITH_REQUIRED_CONTEXT (2050)."""
        if dclass is None:
            def _on_dclass(resolved_dc, _fields):
                if resolved_dc is None:
                    self.notify.warning('sendActivate: could not resolve dclass for doId %d' % doId)
                    return
                self._sendActivateWithDClass(doId, parentId, zoneId, resolved_dc, fields)

            self.dbInterface.queryObject(self.dbId, doId, _on_dclass)
            return

        self._sendActivateWithDClass(doId, parentId, zoneId, dclass, fields)

    def _sendActivateWithDClass(self, doId, parentId, zoneId, dclass, fields=None):
        dg = PyDatagram()
        dg.addServerHeader(doId, self.ourChannel, STATESERVER_OBJECT_CREATE_WITH_REQUIRED_CONTEXT)
        dg.addUint32(parentId)
        dg.addUint32(zoneId)
        dg.addUint64(0)  # owner channel
        dg.addUint16(dclass.getNumber())
        dg.addUint32(0)  # context
        dg.appendData(packRequiredDefaults(dclass))

        if fields:
            packer = DCPacker()
            other_count = 0
            other_bytes = bytearray()
            for k, v in fields.items():
                field = dclass.getFieldByName(k)
                if not field:
                    self.notify.error('Activation request for %s contains invalid field %s' % (dclass.getName(), k))
                packer.clearData()
                packer.beginPack(field)
                field.packArgs(packer, v)
                packer.endPack()
                other_bytes.extend(field.getNumber().to_bytes(2, 'little'))
                other_bytes.extend(bytes(packer.getBytes()))
                other_count += 1
            dg.addUint16(other_count)
            dg.appendData(bytes(other_bytes))
        else:
            dg.addUint16(0)

        self.send(dg)

    def sendSetZone(self, distObj, zoneId):
        distObj.setLocation(distObj.parentId, zoneId)
        self.sendSetLocation(distObj, distObj.parentId, zoneId)

    def sendSetLocation(self, do, parentId, zoneId):
        dg = PyDatagram()
        dg.addServerHeader(do.doId, self.ourChannel, STATESERVER_OBJECT_SET_ZONE)
        dg.addUint32(parentId)
        dg.addUint32(zoneId)
        self.send(dg)

    def generateWithRequired(self, do, parentId, zoneId, optionalFields=[]):
        doId = self.allocateChannel()
        self.generateWithRequiredAndId(do, doId, parentId, zoneId, optionalFields)

    def generateWithRequiredAndId(self, do, doId, parentId, zoneId, optionalFields=[]):
        do.doId = doId
        self.addDOToTables(do, location=(parentId, zoneId))
        do.sendGenerateWithRequired(self, parentId, zoneId, optionalFields)

    def requestDelete(self, do):
        dg = PyDatagram()
        dg.addServerHeader(do.doId, self.ourChannel, STATESERVER_OBJECT_DELETE_RAM)
        dg.addUint32(do.doId)
        self.send(dg)

    def setAI(self, doId, aiChannel):
        dg = PyDatagram()
        dg.addServerHeader(doId, aiChannel, STATESERVER_ADD_AI_RECV)
        dg.addUint64(aiChannel)
        self.send(dg)

    def setOwner(self, doId, newOwner):
        dg = PyDatagram()
        dg.addServerHeader(doId, self.ourChannel, STATESERVER_OBJECT_SET_OWNER_RECV)
        dg.addUint64(newOwner)
        self.send(dg)

    def setAllowClientSend(self, avId, distObj, fieldNameList=[]):
        """OtpGo CLIENT_SET_FIELD_SENDABLE (120) has NO uint16 count prefix."""
        dg = PyDatagram()
        dg.addServerHeader(distObj.GetPuppetConnectionChannel(avId), self.ourChannel, CLIENT_SET_FIELD_SENDABLE)
        dg.addUint32(distObj.getDoId())
        for fieldName in fieldNameList:
            field = distObj.dclass.getFieldByName(fieldName)
            if field:
                dg.addUint16(field.getNumber())
        self.send(dg)

    def eject(self, clientChannel, reasonCode, reason):
        dg = PyDatagram()
        dg.addServerHeader(clientChannel, self.ourChannel, CLIENT_AGENT_EJECT)
        dg.addUint16(reasonCode)
        dg.addString(reason)
        self.send(dg)

    def setClientState(self, clientChannel, state):
        dg = PyDatagram()
        dg.addServerHeader(clientChannel, self.ourChannel, CLIENT_AGENT_SET_STATE)
        dg.addUint16(state)
        self.send(dg)

    def clientAddSessionObject(self, clientChannel, doId):
        dg = PyDatagram()
        dg.addServerHeader(clientChannel, self.ourChannel, CLIENT_AGENT_ADD_SESSION_OBJECT)
        dg.addUint32(doId)
        self.send(dg)

    def clientAddInterest(self, clientChannel, interestId, parentId, zoneId):
        dg = PyDatagram()
        dg.addServerHeader(clientChannel, self.ourChannel, CLIENT_AGENT_SET_INTEREST)
        dg.addUint16(interestId)
        dg.addUint32(parentId)
        dg.addUint32(zoneId)
        self.send(dg)

    # ---- Connection lifecycle ----
    def connect(self, host, port=7199):
        url = URLSpec()
        url.setServer(host)
        url.setPort(port)
        self.notify.info('Now connecting to %s:%s...' % (host, port))
        ConnectionRepository.connect(
            self, [url],
            successCallback=self.__connected,
            failureCallback=self.__connectFailed,
            failureArgs=[host, port],
        )

    def __connected(self):
        self.notify.info('Connected successfully.')
        self.registerForChannel(self.ourChannel)

        if self.serverId:
            dg = PyDatagram()
            dg.addServerHeader(self.serverId, self.ourChannel, STATESERVER_SHARD_REST)
            dg.addUint64(self.ourChannel)
            self.addPostRemove(dg)

        messenger.send('airConnected')
        self.handleConnected()

    def __connectFailed(self, code, explanation, host, port):
        self.notify.warning('Failed to connect! (code=%s; %r)' % (code, explanation))
        retryInterval = config.GetFloat('air-reconnect-delay', 5.0)
        taskMgr.doMethodLater(retryInterval, self.connect, 'Reconnect delay', extraArgs=[host, port])

    def handleConnected(self):
        pass

    def lostConnection(self):
        self.notify.error('Lost connection to gameserver!')

    def setEventLogHost(self, host, port=7197):
        if not host:
            self.eventSocket = None
            return
        address = SocketAddress()
        if not address.setHost(host, port):
            self.notify.warning('Invalid Event Log host specified: %s:%s' % (host, port))
            self.eventSocket = None
        else:
            self.eventSocket = SocketUDPOutgoing()
            self.eventSocket.InitToAddress(address)

    def writeServerEvent(self, logtype, *args, **kwargs):
        # Match OtpGo eventlogger/eventlogger.go processPacket:
        # [bodyLen:u16][msgType=1:u16][serverType=6:u16][fromChannel:u32][eventType:str][who:str][description:str]
        if self.eventSocket is None:
            return
        try:
            body = PyDatagram()
            body.addUint16(1)                         # messageType = 1 (standard logged event)
            body.addUint16(6)                         # serverType = 6 (AIEvent:<fromChannel>)
            body.addUint32(self.ourChannel & 0xFFFFFFFF)
            body.addString(str(logtype))              # eventType
            body.addString(str(self.eventLogId))      # who
            desc_parts = [str(v) for v in args] + [f'{k}={v}' for k, v in kwargs.items()]
            body.addString('|'.join(desc_parts))      # description
            raw_body = bytes(body.getMessage())
            packet = PyDatagram()
            packet.addUint16(len(raw_body))
            packet.appendData(raw_body)
            self.eventSocket.Send(packet.getMessage())
        except Exception:
            pass
