import time
import traceback

from direct.directnotify import DirectNotifyGlobal

from otp.distributed.DistributedDirectoryAI import DistributedDirectoryAI
from otp.distributed.OtpDoGlobals import *
from otp.login import NameReview
from toontown.distributed.ToontownInternalRepository import ToontownInternalRepository
from toontown.parties.ToontownTimeManager import ToontownTimeManager


class ToontownUDRepository(ToontownInternalRepository):
    notify = DirectNotifyGlobal.directNotify.newCategory('ToontownUDRepository')

    def __init__(self, baseChannel, serverId):
        ToontownInternalRepository.__init__(self, baseChannel, serverId, dcSuffix='UD')
        self.toontownTimeManager = None
        self.astronLoginManager = None

    def handleConnected(self):
        ToontownInternalRepository.handleConnected(self)

        if __astron__:
            # Create our root object (under OtpGo, otp.yml StateServer creates 4618).
            self.notify.info('Creating root object (%d)...' % self.getGameDoId())
            rootObj = DistributedDirectoryAI(self)
            rootObj.generateWithRequiredAndId(self.getGameDoId(), 0, 0)

        # Create our local objects.
        self.notify.info('Creating local objects...')
        self.createLocals()

        # Create our global objects.
        self.notify.info('Creating global objects...')
        self.createGlobals()

        if not __astron__:
            taskMgr.doMethodLater(NameReview.CHECK_SECONDS, self._reviewNamesTask, 'typed-name-review')

        self.notify.info('UberDOG server is ready.')

    def createLocals(self):
        # Create our Toontown time manager...
        self.toontownTimeManager = ToontownTimeManager(serverTimeUponLogin=int(time.time()),
                                                       globalClockRealTimeUponLogin=globalClock.getRealTime())

    def createGlobals(self):
        if __astron__:
            # Create our Astron login manager...
            self.astronLoginManager = self.generateGlobalObject(OTP_DO_ID_ASTRON_LOGIN_MANAGER, 'AstronLoginManager')
        # ...and the service that knows who is playing, in any district, and carries Go To messages
        self.toonPresence = self.generateGlobalObject(OTP_DO_ID_TOON_PRESENCE, 'ToonPresence')
        # ...and typed chat: every message is filtered here before it reaches another toon
        self.chatAgent = self.generateGlobalObject(OTP_DO_ID_CHAT_AGENT, 'ChatAgent')
        # ...and the Report button on a toon's panel (the reports go to the moderator panel)
        self.centralLogger = self.generateGlobalObject(OTP_DO_ID_CENTRAL_LOGGER, 'CentralLogger')
        # ...and the parties: who is invited where, and when each party may start
        self.partyManager = self.generateGlobalObject(OTP_DO_ID_TOONTOWN_PARTY_MANAGER, 'DistributedPartyManager')

    def _reviewNamesTask(self, task):
        """Apply moderator decisions for typed toon names (files left by /mod/)."""
        try:
            for decision in NameReview.takeDecisions():
                self._applyNameDecision(decision)
        except Exception:
            self.notify.warning('could not apply a name decision: ' + traceback.format_exc())
        return task.again

    def _applyNameDecision(self, decision):
        avId, name, approved = decision['avId'], decision['name'], decision['ok']

        def saved(fields):
            self.notify.info('typed name %r for %s: %s' % (
                name, avId,
                'no longer waiting' if fields is not None else ('approved' if approved else 'rejected')
            ))

        self.dbInterface.updateObject(
            self.dbId, avId, self.dclassesByName['DistributedToonUD'],
            {'WishNameState': ('APPROVED' if approved else 'REJECTED',),
             'WishName': (name if approved else '',)},
            {'WishNameState': ('PENDING',), 'WishName': (name,)},
            saved,
        )
