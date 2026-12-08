from . import TownLoader
from . import OZStreet
from toontown.suit import Suit

class OZTownLoader(TownLoader.TownLoader):
    """Acorn Lane, the street off Acorn Acres: Oak Street's layout re-zoned to 6100, with Garden Grove's models."""

    def __init__(self, hood, parentFSM, doneEvent):
        TownLoader.TownLoader.__init__(self, hood, parentFSM, doneEvent)
        self.streetClass = OZStreet.OZStreet
        self.musicFile = 'phase_6/audio/bgm/OZ_SZ.ogg'
        self.activityMusicFile = 'phase_6/audio/bgm/OZ_SZ.ogg'
        self.townStorageDNAFile = 'phase_6/dna/storage_OZ_town.dna'

    def _say(self, *args):
        import time
        msg = '%.1f ' % (time.time() % 1000) + ' '.join(str(a) for a in args)
        self.notify.warning(msg)
        try:
            import platform
            platform.window.console.error(msg[:500])      # (the web page's log forwards console errors)
        except Exception:
            pass

    def load(self, zoneId):
        self._say('acorn: town loader load zone', zoneId)
        TownLoader.TownLoader.load(self, zoneId)
        Suit.loadSuits(3)
        dnaFile = 'phase_6/dna/outdoor_zone_' + str(self.canonicalBranchZone) + '.dna'
        self._say('acorn: loading', dnaFile)
        try:
            self.createHood(dnaFile)
        except Exception:
            import traceback
            self._say('acorn: createHood failed', traceback.format_exc())
            raise
        try:
            self._say('acorn: street built; geom children', self.geom.getNumChildren(), 'visgroups', len(self.zoneDict), sorted(self.zoneDict)[:4],
                      'street pieces', self.geom.findAllMatches('**/street*').getNumPaths(), 'buildings', self.geom.findAllMatches('**/tb*').getNumPaths())
        except Exception as e:
            self._say('acorn: debug failed', e)

    def unload(self):
        Suit.unloadSuits(3)
        TownLoader.TownLoader.unload(self)
