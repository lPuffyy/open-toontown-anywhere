from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import *
from direct.interval.IntervalGlobal import *
from direct.task import Task
from toontown.toonbase.ToontownGlobals import *
from toontown.toonbase import TTLocalizer
from toontown.parties import PartyGlobals
from . import Fireworks
from . import FireworkShows
from .FireworkGlobals import skyTransitionDuration, preShowPauseDuration, postShowPauseDuration, preNormalMusicPauseDuration
from toontown.effects.FireworkShow import FireworkShow

class FireworkShowMixin:
    notify = DirectNotifyGlobal.directNotify.newCategory('FireworkShowMixin')

    def __init__(self, restorePlaygroundMusic = True, startDelay = 0.0):
        self.currentShow = None
        self.restorePlaygroundMusic = restorePlaygroundMusic
        self.startDelay = startDelay
        self.timestamp = None
        self.fireworkShow = None
        self.showMusic = None
        self._retryTaskName = None
        self._retryCount = 0
        self.eventId = JULY4_FIREWORKS
        self.accept('MusicEnabled', self.startMusic)
        return

    def __cancelRetry(self):
        if self._retryTaskName:
            taskMgr.remove(self._retryTaskName)
            self._retryTaskName = None

    def __stopPlaygroundMusic(self):
        ldr = self.getLoader()
        music = getattr(ldr, 'music', None) if ldr is not None else None
        if music is not None:
            music.stop()

    def __restorePlaygroundMusic(self):
        ldr = self.getLoader()
        music = getattr(ldr, 'music', None) if ldr is not None else None
        if music is not None:
            base.playMusic(music, 1, 1, 0.8)

    def __startShowMusic(self, offset):
        if self.showMusic is not None:
            base.playMusic(self.showMusic, 0, 1, 0.8, max(0, offset))

    def __stopShowMusic(self):
        if self.showMusic is not None:
            self.showMusic.stop()

    def disable(self):
        self.__cancelRetry()
        if self.currentShow:
            self.currentShow.pause()
            self.currentShow = None
            if base.config.GetBool('want-old-fireworks', 0):
                ivalMgr.finishIntervalsMatching('shootFirework*')
            else:
                self.destroyFireworkShow()
        self.__stopShowMusic()
        from toontown.hood import DDHood
        hood = self.getHood()
        if isinstance(hood, DDHood.DDHood):
            hood.whiteFogColor = Vec4(0.8, 0.8, 0.8, 1)
        self.restoreCameraLens()
        geom = self.getGeom()
        if geom is not None:
            geom.clearColorScale()
        sky = self.getSky()
        if sky is not None:
            sky.show()
            sky.clearColorScale()
        if hasattr(base, 'localAvatar') and base.localAvatar:
            base.localAvatar.clearColorScale()
        base.setBackgroundColor(DefaultBackgroundColor)
        self.ignoreAll()
        return

    def startMusic(self):
        if self.timestamp and self.showMusic is not None:
            self.__stopPlaygroundMusic()
            t = globalClockDelta.localElapsedTime(self.timestamp) - self.startDelay
            self.__startShowMusic(t)

    def shootFirework(self, x, y, z, style, color1, color2):
        amp = 5
        Fireworks.shootFirework(style, x, y, z, color1, color2, amp)

    def startShow(self, eventId, style, timestamp, root = render):
        self.__cancelRetry()
        t = globalClockDelta.localElapsedTime(timestamp) - self.startDelay
        self.timestamp = timestamp
        self.showMusic = None
        self.eventId = eventId
        if base.config.GetBool('want-old-fireworks', 0):
            self.currentShow = self.getFireworkShowIval(eventId, style, t)
            if self.currentShow:
                self.currentShow.start(t)
        else:
            self.createFireworkShow()
            if t > self.fireworkShow.getShowDuration():
                self.destroyFireworkShow()
                return
            if not self.__checkHoodValidity() or self.getSky() is None:
                self.destroyFireworkShow()
                if self._retryCount < 20:
                    self._retryCount += 1
                    self._retryTaskName = 'fireworkShowRetry-%d' % id(self)
                    taskMgr.doMethodLater(0.5, self.__retryStartShow, self._retryTaskName, extraArgs=[eventId, style, timestamp, root], appendTask=True)
                else:
                    self.notify.warning('Giving up on firework show %s: hood/sky never became ready' % eventId)
                return
            self._retryCount = 0
            preShow = self.preShow(eventId, t)
            postShow = self.postShow(eventId)
            if preShow is None or postShow is None:
                self.destroyFireworkShow()
                return
            beginFireworkShow = Func(self.beginFireworkShow, max(0, t), root)
            self.currentShow = Sequence(preShow, beginFireworkShow, Wait(max(0, self.fireworkShow.getShowDuration() - max(0, t))), postShow)
            self.currentShow.start()
        return

    def __retryStartShow(self, eventId, style, timestamp, root, task):
        self._retryTaskName = None
        self.startShow(eventId, style, timestamp, root)
        return Task.done

    def preShow(self, eventId, startT):
        if eventId == JULY4_FIREWORKS:
            instructionMessage = TTLocalizer.FireworksInstructions
            startMessage = TTLocalizer.FireworksJuly4Beginning
            endMessage = TTLocalizer.FireworksJuly4Ending
            musicFile = 'phase_4/audio/bgm/tt_party2.ogg'
        elif eventId == NEWYEARS_FIREWORKS:
            instructionMessage = TTLocalizer.FireworksInstructions
            startMessage = TTLocalizer.FireworksNewYearsEveBeginning
            endMessage = TTLocalizer.FireworksNewYearsEveEnding
            musicFile = 'phase_4/audio/bgm/tt_s_ara_gen_fireworks_auldLangSyne.ogg'
        elif eventId == PartyGlobals.FireworkShows.Summer:
            instructionMessage = TTLocalizer.FireworksActivityInstructions
            startMessage = TTLocalizer.FireworksActivityBeginning
            endMessage = TTLocalizer.FireworksActivityEnding
            musicFile = 'phase_4/audio/bgm/tt_summer.ogg'
        elif eventId == COMBO_FIREWORKS:
            instructionMessage = TTLocalizer.FireworksInstructions
            startMessage = TTLocalizer.FireworksComboBeginning
            endMessage = TTLocalizer.FireworksComboEnding
            musicFile = 'phase_4/audio/bgm/tt_party2.ogg'
        else:
            FireworkShowMixin.notify.warning('Invalid fireworks event ID: %d' % eventId)
            return None
        self.showMusic = loader.loadMusic(musicFile)
        if self.showMusic is not None:
            self.showMusic.setVolume(1)

        def __lightDecorationOn__():
            place = base.cr.playGame.getPlace()
            if place is None:
                return
            if hasattr(place, 'halloweenLights'):
                if not self.__checkStreetValidity():
                    return
                else:
                    place.halloweenLights = list(base.cr.playGame.getPlace().loader.geom.findAllMatches('**/*light*'))
                    place.halloweenLights.extend(list(base.cr.playGame.getPlace().loader.geom.findAllMatches('**/*lamp*')))
                    for light in place.halloweenLights:
                        light.setColorScaleOff(0)

            elif not self.__checkHoodValidity():
                return
            else:
                hood = self.getHood()
                geom = self.getGeom()
                hood.halloweenLights = list(geom.findAllMatches('**/*light*'))
                hood.halloweenLights.extend(list(geom.findAllMatches('**/*lamp*')))
                for light in hood.halloweenLights:
                    light.setColorScaleOff(0)

            if self.fireworkShow and not self.fireworkShow.isEmpty():
                self.fireworkShow.setColorScaleOff(0)
            return

        sky = self.getSky()
        geom = self.getGeom()
        if self.__checkHoodValidity() and sky is not None and geom is not None:
            preShow = Sequence(Func(base.localAvatar.setSystemMessage, 0, startMessage), Parallel(LerpColorScaleInterval(sky, 2.5, Vec4(0.0, 0.0, 0.0, 1.0)), LerpColorScaleInterval(geom, 2.5, Vec4(0.25, 0.25, 0.35, 1)), LerpColorScaleInterval(base.localAvatar, 2.5, Vec4(0.85, 0.85, 0.85, 1)), Func(__lightDecorationOn__)), Func(base.setBackgroundColor, Vec4(0, 0, 0, 1)), Func(self.__checkDDFog), Func(base.camLens.setFar, 1000.0), Func(sky.hide), Func(base.localAvatar.setSystemMessage, 0, instructionMessage), Func(self.__stopPlaygroundMusic), Wait(2.0), Func(self.__startShowMusic, startT))
            return preShow
        return None

    def restoreCameraLens(self):
        hood = self.getHood()
        from toontown.hood import OZHood, GSHood
        if isinstance(hood, OZHood.OZHood):
            base.camLens.setFar(SpeedwayCameraFar)
        elif isinstance(hood, GSHood.GSHood):
            base.camLens.setFar(SpeedwayCameraFar)
        else:
            base.camLens.setFar(DefaultCameraFar)

    def postShow(self, eventId):
        if eventId == JULY4_FIREWORKS:
            endMessage = TTLocalizer.FireworksJuly4Ending
        elif eventId == NEWYEARS_FIREWORKS:
            endMessage = TTLocalizer.FireworksNewYearsEveEnding
        elif eventId == PartyGlobals.FireworkShows.Summer:
            endMessage = TTLocalizer.FireworksActivityEnding
        elif eventId == COMBO_FIREWORKS:
            endMessage = TTLocalizer.FireworksComboEnding
        else:
            FireworkShowMixin.notify.warning('Invalid fireworks event ID: %d' % eventId)
            return None
        postShow = None
        sky = self.getSky()
        geom = self.getGeom()
        if self.__checkHoodValidity() and sky is not None and geom is not None:
            postShow = Sequence(Func(sky.show), Parallel(LerpColorScaleInterval(sky, 2.5, Vec4(1, 1, 1, 1)), LerpColorScaleInterval(geom, 2.5, Vec4(1, 1, 1, 1)), LerpColorScaleInterval(base.localAvatar, 2.5, Vec4(1, 1, 1, 1))), Func(self.__restoreDDFog), Func(self.restoreCameraLens), Func(base.setBackgroundColor, DefaultBackgroundColor), Func(self.__stopShowMusic), Func(base.localAvatar.setSystemMessage, 0, endMessage))
        if postShow is not None and self.restorePlaygroundMusic:
            postShow.append(Wait(2.0))
            postShow.append(Func(self.__restorePlaygroundMusic))
        return postShow

    def createFireworkShow(self):
        if not self.fireworkShow:
            self.fireworkShow = FireworkShow(self.eventId)

    def destroyFireworkShow(self):
        if self.fireworkShow:
            self.fireworkShow.cleanupShow()
            self.fireworkShow = None
        return

    def beginFireworkShow(self, timeStamp, root):
        if self.fireworkShow and not self.fireworkShow.isPlaying():
            self.fireworkShow.begin(timeStamp)
            self.fireworkShow.reparentTo(root)
            hood = self.getHood()
            from toontown.hood import TTHood, BRHood, MMHood, DGHood, DLHood, GSHood, DDHood, OZHood, PartyHood
            if isinstance(hood, TTHood.TTHood):
                self.fireworkShow.setPos(150, 0, 80)
                self.fireworkShow.setHpr(90, 0, 0)
            elif isinstance(hood, BRHood.BRHood):
                self.fireworkShow.setPos(-200, -60, 50)
                self.fireworkShow.setHpr(270, 0, 0)
            elif isinstance(hood, MMHood.MMHood):
                self.fireworkShow.setPos(150, -25, 40)
                self.fireworkShow.setHpr(90, 0, 0)
            elif isinstance(hood, DGHood.DGHood):
                self.fireworkShow.setPos(-80, -50, 60)
                self.fireworkShow.setHpr(0, 0, 0)
            elif isinstance(hood, DLHood.DLHood):
                self.fireworkShow.setPos(-160, 0, 80)
                self.fireworkShow.setHpr(270, 0, 0)
            elif isinstance(hood, GSHood.GSHood):
                self.fireworkShow.setPos(60, -350, 80)
                self.fireworkShow.setHpr(20, 0, 0)
            elif isinstance(hood, DDHood.DDHood):
                self.fireworkShow.setPos(150, 0, 50)
                self.fireworkShow.setHpr(90, 0, 0)
            elif isinstance(hood, OZHood.OZHood):
                self.fireworkShow.setPos(-450, -80, 140)
                self.fireworkShow.setHpr(300, 0, 0)
            elif isinstance(hood, PartyHood.PartyHood):
                self.fireworkShow.setPos(0, -400, 120)
                self.fireworkShow.lookAt(0, 0, 0)
                self.fireworkShow.setScale(1.8)

    def getFireworkShowIval(self, eventId, index, startT):
        show = FireworkShows.getShow(eventId, index)
        if show is None:
            FireworkShowMixin.notify.warning('could not find firework show: index: %s' % index)
            return
        preShow = self.preShow(eventId, startT)
        if preShow is None:
            return None
        mainShow = Sequence()
        currentT = skyTransitionDuration + preShowPauseDuration
        for effect in show:
            waitTime, style, colorIndex1, colorIndex2, amp, x, y, z = effect
            if waitTime > 0:
                currentT += waitTime
                mainShow.append(Wait(waitTime))
            if currentT >= startT:
                mainShow.append(Func(Fireworks.shootFirework, style, x, y, z, colorIndex1, colorIndex2, amp))

        postShow = self.postShow(eventId)
        if postShow is None:
            return None
        return Sequence(preShow, mainShow, postShow)

    def clearMyColorScales(self):
        if self.getGeom() and not self.getGeom().isEmpty():
            self.getGeom().clearColorScale()
        if self.getSky() and not self.getSky().isEmpty():
            self.getSky().clearColorScale()

    def getHood(self):
        if hasattr(base, 'cr') and base.cr and hasattr(base.cr, 'playGame') and base.cr.playGame:
            return base.cr.playGame.hood
        return None

    def getLoader(self):
        hood = self.getHood()
        ldr = getattr(hood, 'loader', None) if hood is not None else None
        if ldr is not None and not isinstance(ldr, str):
            return ldr
        return None

    def getGeom(self):
        ldr = self.getLoader()
        geom = getattr(ldr, 'geom', None) if ldr is not None else None
        if geom is not None and not geom.isEmpty():
            return geom
        return None

    def getSky(self):
        hood = self.getHood()
        sky = getattr(hood, 'sky', None) if hood is not None else None
        if sky is not None and not sky.isEmpty():
            return sky
        return None

    def __checkDDFog(self):
        from toontown.hood import DDHood
        if isinstance(self.getHood(), DDHood.DDHood):
            self.getHood().whiteFogColor = Vec4(0.2, 0.2, 0.2, 1)
            if hasattr(base.cr.playGame.getPlace(), 'cameraSubmerged'):
                if not base.cr.playGame.getPlace().cameraSubmerged:
                    self.getHood().setWhiteFog()

    def __restoreDDFog(self):
        from toontown.hood import DDHood
        if isinstance(self.getHood(), DDHood.DDHood):
            self.getHood().whiteFogColor = Vec4(0.8, 0.8, 0.8, 1)
            if hasattr(base.cr.playGame.getPlace(), 'cameraSubmerged'):
                if not base.cr.playGame.getPlace().cameraSubmerged:
                    self.getHood().setWhiteFog()

    def __checkStreetValidity(self):
        if hasattr(base.cr.playGame, 'getPlace') and base.cr.playGame.getPlace() and hasattr(base.cr.playGame.getPlace(), 'loader') and base.cr.playGame.getPlace().loader and hasattr(base.cr.playGame.getPlace().loader, 'geom') and base.cr.playGame.getPlace().loader.geom:
            return True
        else:
            return False

    def __checkHoodValidity(self):
        return self.getGeom() is not None
