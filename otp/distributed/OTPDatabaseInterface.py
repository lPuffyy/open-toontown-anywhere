"""OTP-protocol database interface adapter for LittleToonCat/OtpGo.

Drop-in replacement for direct.distributed.AstronDatabaseInterface so existing
AI/UD systems (Estates, Houses, Gardening, Doodles, Delivery, ToonPresenceUD,
ToonGroupsUD, ModToolsAI, DistributedToonAI, DistributedNPCTailorAI) work
unchanged against OtpGo's native DBSERVER_* messages:
  - DBSERVER_CREATE_STORED_OBJECT      = 1003
  - DBSERVER_CREATE_STORED_OBJECT_RESP = 1004
  - DBSERVER_DELETE_STORED_OBJECT      = 1008
  - DBSERVER_GET_STORED_VALUES         = 1012
  - DBSERVER_GET_STORED_VALUES_RESP    = 1013
  - DBSERVER_SET_STORED_VALUES         = 1014
"""
from panda3d.direct import DCPacker
from direct.directnotify import DirectNotifyGlobal
from direct.distributed.PyDatagram import PyDatagram

DBSERVER_CREATE_STORED_OBJECT = 1003
DBSERVER_CREATE_STORED_OBJECT_RESP = 1004
DBSERVER_DELETE_STORED_OBJECT = 1008
DBSERVER_GET_STORED_VALUES = 1012
DBSERVER_GET_STORED_VALUES_RESP = 1013
DBSERVER_SET_STORED_VALUES = 1014

# Matches otpgo/config/otp.yml roles[].objects[]
OBJECT_TYPE_IDS = {
    'Account': 1,
    'DistributedToon': 2,
    'DistributedEstate': 3,
    'DistributedHouse': 4,
    'DistributedPet': 5,
}


def _base_class_name(dclass_name: str) -> str:
    for suffix in ('AI', 'UD', 'OV'):
        if dclass_name.endswith(suffix):
            return dclass_name[:-len(suffix)]
    return dclass_name


def _db_field_names(dclass):
    names = []
    for i in range(dclass.getNumInheritedFields()):
        field = dclass.getInheritedField(i)
        if field.isDb() and field.asMolecularField() is None:
            name = field.getName()
            if name != 'DcObjectType':
                names.append(name)
    return tuple(names)


class OTPDatabaseInterface:
    notify = DirectNotifyGlobal.directNotify.newCategory('OTPDatabaseInterface')

    def __init__(self, air):
        self.air = air
        self._callbacks = {}
        self._dclasses = {}
        self._step = {}  # ctx -> 'dclass' | 'fields'
        self._cancelled = set()

    def _pack_field(self, dclass, field_name, value) -> bytes:
        field = dclass.getFieldByName(field_name)
        if field is None:
            self.notify.error('Invalid field %s on dclass %s' % (field_name, dclass.getName()))
        packer = DCPacker()
        packer.beginPack(field)
        field.packArgs(packer, value)
        if not packer.endPack():
            self.notify.warning('Failed to pack field %s.%s value=%r' % (dclass.getName(), field_name, value))
        return bytes(packer.getBytes())

    def _unpack_field(self, field, raw_bytes):
        unpacker = DCPacker()
        unpacker.setUnpackData(raw_bytes)
        unpacker.beginUnpack(field)
        val = field.unpackArgs(unpacker)
        unpacker.endUnpack()
        return val

    def createObject(self, databaseId, dclass, fields={}, callback=None):
        """Create a stored object in OtpGo's database.

        callback(doId) is invoked with the assigned doId on success, or 0 on failure.
        """
        base_name = _base_class_name(dclass.getName())
        object_type = OBJECT_TYPE_IDS.get(base_name)
        if object_type is None:
            self.notify.error('createObject: no object type ID mapped for %s' % dclass.getName())
            if callback:
                callback(0)
            return

        ctx = self.air.getContext()
        self._callbacks[ctx] = callback

        dg = PyDatagram()
        dg.addServerHeader(databaseId, self.air.ourChannel, DBSERVER_CREATE_STORED_OBJECT)
        dg.addUint32(ctx)
        dg.addString('')  # unused/unknown in OTP
        dg.addUint16(object_type)
        dg.addUint16(len(fields))
        for k, v in fields.items():
            packed = self._pack_field(dclass, k, v)
            dg.addString(k)
            dg.addBlob(packed)
        self.air.send(dg)

    def handleCreateObjectResp(self, di):
        ctx = di.getUint32()
        ret_code = di.getUint8()
        do_id = di.getUint32()

        callback = self._callbacks.pop(ctx, None)
        if callback is None:
            self.notify.warning('Unexpected DBSERVER_CREATE_STORED_OBJECT_RESP (ctx %d, doId %d)' % (ctx, do_id))
            return
        callback(do_id if ret_code == 0 else 0)

    def queryObject(self, databaseId, doId, callback, dclass=None, fieldNames=()):
        """Query object `doId` out of OtpGo's database.

        On success: callback(dclass, fields) where fields maps fieldName -> unpacked tuple.
        On failure: callback(None, None).
        Returns ctx (can be passed to cancelQueryObject).
        """
        ctx = self.air.getContext()
        self._callbacks[ctx] = callback
        self._dclasses[ctx] = dclass

        if dclass is None and not fieldNames:
            # Step 1: discover class name via DcObjectType, then fetch all DB fields.
            self._step[ctx] = ('dclass', databaseId, doId)
            self._send_get_stored_values(databaseId, ctx, doId, ('DcObjectType',))
            return ctx

        if dclass is None:
            self.notify.error('queryObject with explicit fieldNames requires dclass for doId %d' % doId)
            self._callbacks.pop(ctx, None)
            self._dclasses.pop(ctx, None)
            return ctx

        names = tuple(fieldNames) if fieldNames else _db_field_names(dclass)
        self._step[ctx] = ('fields', databaseId, doId)
        try:
            self._send_get_stored_values(databaseId, ctx, doId, names)
        except Exception:
            self.cancelQueryObject(ctx)
            raise
        return ctx

    def _send_get_stored_values(self, databaseId, ctx, doId, names):
        dg = PyDatagram()
        dg.addServerHeader(databaseId, self.air.ourChannel, DBSERVER_GET_STORED_VALUES)
        dg.addUint32(ctx)
        dg.addUint32(doId)
        dg.addUint16(len(names))
        for name in names:
            dg.addString(name)
        self.air.send(dg)

    def cancelQueryObject(self, context):
        self._cancelled.add(context)
        self._callbacks.pop(context, None)
        self._dclasses.pop(context, None)
        self._step.pop(context, None)

    def _resolve_dclass(self, class_name: str):
        for candidate in (class_name + self.air.dcSuffix, class_name + 'AI', class_name + 'UD', class_name):
            dc = self.air.dclassesByName.get(candidate)
            if dc is not None:
                return dc
        return None

    def handleQueryObjectResp(self, di):
        ctx = di.getUint32()
        do_id = di.getUint32()
        count = di.getUint16()
        names = [di.getString() for _ in range(count)]
        ret_code = di.getUint8()

        if ctx in self._cancelled:
            self._cancelled.discard(ctx)
            return

        step_info = self._step.pop(ctx, None)
        if ctx not in self._callbacks or step_info is None:
            self.notify.warning('Unexpected DBSERVER_GET_STORED_VALUES_RESP (ctx %d, doId %d)' % (ctx, do_id))
            return

        step_kind, database_id, _ = step_info
        callback = self._callbacks[ctx]

        if ret_code != 0:
            self._callbacks.pop(ctx, None)
            self._dclasses.pop(ctx, None)
            if callback:
                callback(None, None)
            return

        raw_values = []
        for _ in range(count):
            blob = bytes(di.getBlob())
            found = bool(di.getUint8())
            raw_values.append((blob, found))

        if step_kind == 'dclass':
            cls_name = None
            for name, (blob, found) in zip(names, raw_values):
                if name == 'DcObjectType' and found and blob:
                    unpacker = DCPacker()
                    unpacker.setUnpackData(blob)
                    cls_name = unpacker.rawUnpackString()
                    break
            dclass = self._resolve_dclass(cls_name) if cls_name else None
            if dclass is None:
                self.notify.warning('Could not resolve dclass %r for doId %d' % (cls_name, do_id))
                self._callbacks.pop(ctx, None)
                self._dclasses.pop(ctx, None)
                if callback:
                    callback(None, None)
                return

            # Step 2: fetch all DB fields for the resolved dclass.
            self._dclasses[ctx] = dclass
            self._step[ctx] = ('fields', database_id, do_id)
            field_names = _db_field_names(dclass)
            self._send_get_stored_values(database_id, ctx, do_id, field_names)
            return

        # step_kind == 'fields'
        dclass = self._dclasses.pop(ctx, None)
        self._callbacks.pop(ctx, None)
        fields = {}
        for name, (blob, found) in zip(names, raw_values):
            if not found or not blob:
                continue
            field = dclass.getFieldByName(name)
            if field is None:
                self.notify.warning('Bad field %s in query for %s(%d)' % (name, dclass.getName(), do_id))
                continue
            fields[name] = self._unpack_field(field, blob)

        if callback:
            callback(dclass, fields)

    def updateObject(self, databaseId, doId, dclass, newFields, oldFields=None, callback=None):
        """Update field(s) on a stored object.

        If oldFields is given, performs a read-compare-write check in Python before
        issuing DBSERVER_SET_STORED_VALUES. Calls callback(None) on success or
        callback(currentFields) on mismatch.
        """
        if oldFields is not None:
            if set(newFields.keys()) != set(oldFields.keys()):
                self.notify.error('newFields and oldFields must contain the same keys!')
                return

            def _on_queried(queried_dclass, current):
                if queried_dclass is None or current is None:
                    if callback:
                        callback({})
                    return
                for k, expected in oldFields.items():
                    if k not in current or current[k] != expected:
                        if callback:
                            callback(current)
                        return
                self._send_set_stored_values(databaseId, doId, dclass, newFields)
                if callback:
                    callback(None)

            self.queryObject(databaseId, doId, _on_queried, dclass=dclass, fieldNames=tuple(oldFields.keys()))
            return

        self._send_set_stored_values(databaseId, doId, dclass, newFields)
        if callback is not None:
            callback(None)

    def _send_set_stored_values(self, databaseId, doId, dclass, newFields):
        dg = PyDatagram()
        dg.addServerHeader(databaseId, self.air.ourChannel, DBSERVER_SET_STORED_VALUES)
        dg.addUint32(doId)
        dg.addUint16(len(newFields))
        for k, v in newFields.items():
            packed = self._pack_field(dclass, k, v)
            dg.addString(k)
            dg.addBlob(packed)
        self.air.send(dg)

    def deleteObject(self, databaseId, doId):
        dg = PyDatagram()
        dg.addServerHeader(databaseId, self.air.ourChannel, DBSERVER_DELETE_STORED_OBJECT)
        dg.addUint32(doId)
        self.air.send(dg)

    def handleDatagram(self, msgType, di):
        if msgType == DBSERVER_CREATE_STORED_OBJECT_RESP:
            self.handleCreateObjectResp(di)
        elif msgType == DBSERVER_GET_STORED_VALUES_RESP:
            self.handleQueryObjectResp(di)
        else:
            self.notify.warning('Unknown DB response msgType=%d' % msgType)
