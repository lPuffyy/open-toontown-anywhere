from . import Street

class OZStreet(Street.Street):

    def __init__(self, loader, parentFSM, doneEvent):
        Street.Street.__init__(self, loader, parentFSM, doneEvent)

    def _say(self, *args):
        import time
        msg = '%.1f ' % (time.time() % 1000) + ' '.join(str(a) for a in args)
        self.notify.warning(msg)
        try:
            import platform
            platform.window.console.error(msg[:500])      # (the web page's log forwards console errors)
        except Exception:
            pass

    def load(self):
        self._say('acorn: street load starts')
        Street.Street.load(self)
        self._say('acorn: street load done')

    def enter(self, requestStatus, visibilityFlag = 1, arrowsOn = 1):
        self._say('acorn: street enter', requestStatus.get('zoneId'), requestStatus.get('how'))
        try:
            Street.Street.enter(self, requestStatus, visibilityFlag, arrowsOn)
        except Exception:
            import traceback
            self._say('acorn: Street.enter failed', traceback.format_exc())
            raise
        try:
            self._say('acorn: street entered; zone', self.zoneId, 'avatar at', base.localAvatar.getPos(render), 'geom parent', self.loader.geom.getParent(),
                      'visible nodes', len(self.loader.nodeDict.get(self.zoneId, [])))
        except Exception as e:
            self._say('acorn: debug failed', e)

    def unload(self):
        Street.Street.unload(self)
