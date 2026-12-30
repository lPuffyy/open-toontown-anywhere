"""Make `from panda3d.otp import ...` and `from panda3d.toontown import ...` resolve to the pure-Python replacements."""
import sys
import types

_installed = False


def install():
    """Install once, before game modules bind any compiled extension classes."""
    global _installed
    if _installed:
        return

    from . import dna, movement, nametag, suit
    otp = types.ModuleType("panda3d.otp")
    tt = types.ModuleType("panda3d.toontown")
    for m, names in ((nametag, ["CF_speech", "CF_thought", "CF_quicktalker", "CF_timeout", "CF_page_button", "CF_quit_button", "CF_reversed", "CF_snd_openchat",
                                "CF_no_quit_button", "CFSpeech", "CFThought", "CFQuicktalker", "CFTimeout", "CFPageButton", "CFQuitButton", "CFReversed",
                                "CFSndOpenchat", "CFNoQuitButton", "ChatBalloon", "ClickablePopup", "MarginManager", "MarginPopup", "Nametag", "Nametag2d",
                                "Nametag3d", "NametagFloat2d", "NametagFloat3d", "NametagGlobals", "NametagGroup", "WhisperPopup"]),
                     (movement, ["CImpulse", "CMover", "CMoverGroup"])):
        for n in names:
            setattr(otp, n, getattr(m, n))
    for n in ("PosHpr", "DNAAnimBuilding", "DNAAnimProp", "DNABattleCell", "DNACornice", "DNAData", "DNADoor", "DNAFlatBuilding", "DNAFlatDoor", "DNAGroup",
              "DNAInteractiveProp", "DNALandmarkBuilding", "DNALoader", "DNANode", "DNAProp", "DNASign", "DNASignBaseline", "DNASignGraphic", "DNASignText",
              "DNAStorage", "DNAStreet", "DNASuitEdge", "DNASuitPath", "DNASuitPoint", "DNAVisGroup", "DNAWall", "DNAWindows", "getDnaPath", "get_dna_path",
              "loadDNAFile", "loadDNAFileAI", "load_DNA_file", "load_DNA_file_AI"):
        setattr(tt, n, getattr(dna, n))
    for n in ("SuitLeg", "SuitLegList"):
        setattr(tt, n, getattr(suit, n))
    for n in ("CPetBrain", "CPetChase", "CPetFlee"):
        setattr(tt, n, getattr(movement, n))
    sys.modules["panda3d.otp"] = otp
    sys.modules["panda3d.toontown"] = tt
    import panda3d
    panda3d.otp = otp
    panda3d.toontown = tt

    # Every animated model (toons, Cogs, doodles, NPCs, and props such as doors, fish and boats) blends between an animation's frames: most
    # of the game's animations are made at 24 frames a second, which looks stepped on a 60 Hz screen without it. The 'interpolate-frames'
    # setting alone does not switch this on for actors, so do it for every actor as each of its parts loads.
    try:
        from direct.actor.Actor import Actor
        if not getattr(Actor, "_ot_frame_blend", False):
            orig_load = Actor.loadModel

            def loadModel(self, *args, **kw):
                ret = orig_load(self, *args, **kw)
                try:
                    self.setBlend(frameBlend=True)
                except Exception:
                    pass
                return ret
            Actor.loadModel = loadModel
            Actor._ot_frame_blend = True
    except Exception:
        pass

    # Stock Panda3D's SfxPlayer calls node.getNetAudioVolume() whenever node is not None,
    # which aborts with AssertionError: _error_type == ET_ok on removed/notFound NodePaths.
    try:
        from direct.showbase import SfxPlayer as _SfxPlayer
        _cls = _SfxPlayer.SfxPlayer
        if not getattr(_cls, "_ot_sfx_safe", False):
            def _getLocalizedVolume(self, node, listenerNode=None, cutoff=None):
                d = None
                if node is not None and not node.isEmpty():
                    if listenerNode is not None and not listenerNode.isEmpty():
                        d = node.getDistance(listenerNode)
                    else:
                        cam = getattr(base, "cam", None)
                        if cam is not None and not cam.isEmpty():
                            d = node.getDistance(cam)
                if not cutoff:
                    cutoff = self.cutoffDistance
                if d is None or d > cutoff:
                    volume = 0
                elif _cls.UseInverseSquare:
                    sd = d * self.distanceScale
                    volume = min(1, 1 / (sd * sd or 1))
                else:
                    volume = 1 - (d / (cutoff or 1))
                return volume

            def _setFinalVolume(self, sfx, node, volume, listenerNode, cutoff=None):
                if node or (volume is not None):
                    if node and not node.isEmpty():
                        finalVolume = self.getLocalizedVolume(node, listenerNode, cutoff)
                    else:
                        finalVolume = 1
                    if volume is not None:
                        finalVolume *= volume
                    if node is not None and not node.isEmpty():
                        finalVolume *= node.getNetAudioVolume()
                    sfx.setVolume(finalVolume)

            _cls.getLocalizedVolume = _getLocalizedVolume
            _cls.setFinalVolume = _setFinalVolume
            _cls._ot_sfx_safe = True
    except Exception:
        pass

    _installed = True
