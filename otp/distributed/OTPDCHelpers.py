"""Wire-protocol helpers bridging Astron-compiled Panda3D C++ DC formatting
to classic Disney OTP (LittleToonCat/OtpGo) message formats.

When running on a Panda3D wheel compiled with Astron constants, C++
DCClass/DCField formatting emits Astron message IDs and generate layouts:
  - clientFormatUpdate: msgType 120 -> OTP 24 (CLIENT_OBJECT_UPDATE_FIELD)
  - aiFormatUpdate:     msgType 2020 -> OTP 2004 (STATESERVER_OBJECT_UPDATE_FIELD)
  - aiFormatGenerate:   msgType 2000/2001 with (doId, parent, zone, dclass)
                        -> OTP 2001/2003 with (parent, zone, dclass, doId)

On an OTP-compiled Panda3D wheel, these helpers are safe no-ops.
"""
import struct

from panda3d.core import Datagram
from panda3d.direct import DCPacker

# OTP client/state-server message IDs
OTP_CLIENT_OBJECT_UPDATE_FIELD = 24
OTP_STATESERVER_OBJECT_GENERATE_WITH_REQUIRED = 2001
OTP_STATESERVER_OBJECT_GENERATE_WITH_REQUIRED_OTHER = 2003
OTP_STATESERVER_OBJECT_UPDATE_FIELD = 2004

# Astron client/state-server message IDs emitted by Astron-compiled C++ Panda3D
ASTRON_CLIENT_OBJECT_SET_FIELD = 120
ASTRON_STATESERVER_CREATE_OBJECT_WITH_REQUIRED = 2000
ASTRON_STATESERVER_CREATE_OBJECT_WITH_REQUIRED_OTHER = 2001
ASTRON_STATESERVER_OBJECT_SET_FIELD = 2020

_is_astron_cpp = None


def _get_pydatagram_cls():
    from direct.distributed.PyDatagram import PyDatagram
    return PyDatagram


def _wrap_datagram(data: bytes):
    dg = _get_pydatagram_cls()(data)
    return dg


def detect_astron_cpp(dc_obj=None) -> bool:
    """Detect once whether Panda3D's C++ DC formatter emits Astron msgTypes."""
    global _is_astron_cpp
    if _is_astron_cpp is not None:
        return _is_astron_cpp

    dclass = None
    if dc_obj is not None:
        if hasattr(dc_obj, 'getClassByName'):
            dclass = dc_obj.getClassByName('DistributedObject')
        elif hasattr(dc_obj, 'getFieldByName'):
            dclass = dc_obj
        elif hasattr(dc_obj, 'getClass'):
            try:
                dclass = dc_obj.getClass()
            except Exception:
                dclass = None

    if dclass is None:
        try:
            b = getattr(__builtins__, 'base', None) if isinstance(__builtins__, dict) else getattr(__builtins__, 'base', None)
            repo = getattr(b, 'cr', None)
            if repo is None:
                sb = getattr(__builtins__, 'simbase', None) if isinstance(__builtins__, dict) else getattr(__builtins__, 'simbase', None)
                repo = getattr(sb, 'air', None)
            if repo is not None:
                dclass = repo.getDcFile().getClassByName('DistributedObject')
        except Exception:
            dclass = None

    if dclass is not None:
        field = dclass.getFieldByName('setBarrierData')
        if field is not None:
            probe = field.clientFormatUpdate(1, [[]])
            raw = bytes(probe.getMessage())
            if len(raw) >= 2:
                msg_type = struct.unpack('<H', raw[:2])[0]
                _is_astron_cpp = (msg_type == ASTRON_CLIENT_OBJECT_SET_FIELD)
                return _is_astron_cpp

    return True


def is_astron_cpp(dc_obj=None) -> bool:
    return detect_astron_cpp(dc_obj)


def otpClientFormatUpdate(target, *args):
    """Call clientFormatUpdate on a DCClass or DCField and emit OTP msgType 24."""
    dg = target.clientFormatUpdate(*args)
    if not detect_astron_cpp(target):
        return dg
    raw = bytes(dg.getMessage())
    if len(raw) >= 2:
        msg_type = struct.unpack('<H', raw[:2])[0]
        if msg_type == ASTRON_CLIENT_OBJECT_SET_FIELD:
            return _wrap_datagram(struct.pack('<H', OTP_CLIENT_OBJECT_UPDATE_FIELD) + raw[2:])
    return dg


def otpAiFormatUpdate(target, *args):
    """Call aiFormatUpdate on a DCClass or DCField and emit OTP msgType 2004."""
    dg = target.aiFormatUpdate(*args)
    if not detect_astron_cpp(target):
        return dg
    raw = bytes(dg.getMessage())
    # Server header layout: [count=1: u8][target: u64][sender: u64][msgType: u16]
    if len(raw) >= 19 and raw[0] == 1:
        msg_type = struct.unpack('<H', raw[17:19])[0]
        if msg_type == ASTRON_STATESERVER_OBJECT_SET_FIELD:
            return _wrap_datagram(
                raw[:17] + struct.pack('<H', OTP_STATESERVER_OBJECT_UPDATE_FIELD) + raw[19:]
            )
    return dg


def otpAiFormatGenerate(dclass, do, doId, parentId, zoneId, targetChannel, senderChannel, optionalFields=()):
    """Call dclass.aiFormatGenerate and translate Astron header/order to OTP."""
    dg = dclass.aiFormatGenerate(do, doId, parentId, zoneId, targetChannel, senderChannel, list(optionalFields))
    if not detect_astron_cpp(dclass):
        return dg
    raw = bytes(dg.getMessage())
    if len(raw) < 33 or raw[0] != 1:
        return dg
    msg_type = struct.unpack('<H', raw[17:19])[0]
    if msg_type == ASTRON_STATESERVER_CREATE_OBJECT_WITH_REQUIRED:
        otp_msg_type = OTP_STATESERVER_OBJECT_GENERATE_WITH_REQUIRED
    elif msg_type == ASTRON_STATESERVER_CREATE_OBJECT_WITH_REQUIRED_OTHER:
        otp_msg_type = OTP_STATESERVER_OBJECT_GENERATE_WITH_REQUIRED_OTHER
    else:
        return dg

    r_doId, r_parent, r_zone, r_dcId = struct.unpack('<IIIH', raw[19:33])
    repacked = (
        raw[:17]
        + struct.pack('<HIIHI', otp_msg_type, r_parent, r_zone, r_dcId, r_doId)
        + raw[33:]
    )
    return _wrap_datagram(repacked)


def packRequiredDefaults(dclass) -> bytes:
    """Pack default values for all non-molecular required fields of dclass."""
    packer = DCPacker()
    out = bytearray()
    for i in range(dclass.getNumInheritedFields()):
        field = dclass.getInheritedField(i)
        if field.asMolecularField() is not None:
            continue
        if field.isRequired():
            packer.clearData()
            packer.beginPack(field)
            packer.packDefaultValue()
            packer.endPack()
            out.extend(bytes(packer.getBytes()))
    return bytes(out)
