from panda3d.core import *
from toontown.toonbase.ToontownGlobals import *
from direct.gui.DirectGui import *
from panda3d.core import *
from direct.showbase import DirectObject
from direct.directnotify import DirectNotifyGlobal
from toontown.toonbase import TTLocalizer
from toontown.pets import PetTricks
from otp.otpbase import OTPLocalizer
from direct.showbase.PythonUtil import lerp
FUDGE_FACTOR = 0.01

class PetDetailPanel(DirectFrame):
    notify = DirectNotifyGlobal.directNotify.newCategory('PetDetailPanel')
    BarFrameColor = (0.4, 0.6, 0.4, 1)
    BarHoverFrameColor = (0.52, 0.78, 0.52, 1)
    SpeakTrickCooldown = 1.0

    def __init__(self, pet, closeCallback, parent = aspect2d, **kw):
        buttons = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        gui = loader.loadModel('phase_3.5/models/gui/avatar_panel_gui')
        chatGui = loader.loadModel('phase_3.5/models/gui/chat_input_gui')
        self._scButtonImages = (
            chatGui.find('**/ChtBx_ChtBtn_UP'),
            chatGui.find('**/ChtBx_ChtBtn_DN'),
            chatGui.find('**/ChtBx_ChtBtn_RLVR'),
            chatGui.find('**/ChtBx_ChtBtn_UP'),
        )
        detailPanel = gui.find('**/PetBattlePannel2')
        optiondefs = (('pos', (-4.52, 0.0, 3.05), None),
         ('scale', 3.58, None),
         ('relief', None, None),
         ('image', detailPanel, None),
         ('image_color', GlobalDialogColor, None),
         ('text', TTLocalizer.PetDetailPanelTitle, None),
         ('text_wordwrap', 10.4, None),
         ('text_scale', 0.132, None),
         ('text_pos', (-0.2, 0.6125), None))
        self.defineoptions(kw, optiondefs)
        DirectFrame.__init__(self, parent)
        self.dataText = DirectLabel(self, text='', text_scale=0.09, text_align=TextNode.ALeft, text_wordwrap=15, relief=None, pos=(-0.7, 0.0, 0.55))
        self.bCancel = DirectButton(self, image=(buttons.find('**/CloseBtn_UP'), buttons.find('**/CloseBtn_DN'), buttons.find('**/CloseBtn_Rllvr')), relief=None, text=TTLocalizer.AvatarDetailPanelCancel, text_scale=0.05, text_pos=(0.12, -0.01), pos=(-0.88, 0.0, -0.68), scale=2.0, command=closeCallback)
        self.initialiseoptions(PetDetailPanel)
        self._pet = pet
        self.labels = {}
        self.bars = {}
        self.trickButtons = {}
        self.trickScButtons = {}
        self._lastSpeakTrickTime = -self.SpeakTrickCooldown
        self._speakCooldownTaskName = 'PetDetailPanel-speakCooldown-%d' % id(self)
        self._inSpeakCooldown = False
        self.update(pet)
        self.accept('petTrickPhrasesChanged', self.__refreshTrickButtons)
        buttons.removeNode()
        gui.removeNode()
        chatGui.removeNode()
        return

    def cleanup(self):
        taskMgr.remove(self._speakCooldownTaskName)
        self.ignore('petTrickPhrasesChanged')
        del self.trickScButtons
        del self.trickButtons
        del self.labels
        del self.bars
        self._scButtonImages = None
        self._pet = None
        self.destroy()

    def __refreshTrickButtons(self, zoneId = 0):
        owned = getattr(base.localAvatar, 'petTrickPhrases', ())
        for trickId, button in self.trickButtons.items():
            isOwned = trickId in owned
            state = DGG.NORMAL if (isOwned and not self._inSpeakCooldown) else DGG.DISABLED
            button['state'] = state
            scBtn = self.trickScButtons.get(trickId)
            if scBtn is not None:
                scBtn['state'] = state
            if (not isOwned or self._inSpeakCooldown) and trickId in self.bars:
                self.bars[trickId]['frameColor'] = self.BarFrameColor

    def __endSpeakCooldown(self, task = None):
        self._inSpeakCooldown = False
        self.__refreshTrickButtons()
        return task.done if task is not None else None

    def __onTrickEnter(self, trickId, event = None):
        button = self.trickButtons.get(trickId)
        bar = self.bars.get(trickId)
        if button is not None and bar is not None and button['state'] == DGG.NORMAL:
            bar['frameColor'] = self.BarHoverFrameColor

    def __onTrickExit(self, trickId, event = None):
        bar = self.bars.get(trickId)
        if bar is not None:
            bar['frameColor'] = self.BarFrameColor

    def __speakTrick(self, trickId):
        if self._inSpeakCooldown:
            return
        if trickId not in PetTricks.TrickId2scIds:
            return
        owned = getattr(base.localAvatar, 'petTrickPhrases', ())
        if trickId not in owned:
            return
        isLockedDown = getattr(base.localAvatar, 'isLockedDown', None)
        if isLockedDown and isLockedDown():
            return
        now = globalClock.getRealTime()
        if now - self._lastSpeakTrickTime < self.SpeakTrickCooldown:
            return
        self._lastSpeakTrickTime = now
        self._inSpeakCooldown = True
        self.__refreshTrickButtons()
        taskMgr.remove(self._speakCooldownTaskName)
        taskMgr.doMethodLater(self.SpeakTrickCooldown, self.__endSpeakCooldown, self._speakCooldownTaskName)
        scId = PetTricks.TrickId2scIds[trickId][0]
        base.talkAssistant.sendOpenSpeedChat(1, scId)

    def update(self, pet):
        if not pet:
            return
        self._pet = pet
        owned = getattr(base.localAvatar, 'petTrickPhrases', ())
        for trickId in list(PetTricks.TrickId2scIds.keys()):
            trickText = TTLocalizer.PetTrickStrings[trickId]
            if trickId < len(pet.trickAptitudes):
                aptitude = pet.trickAptitudes[trickId]
                bar = self.bars.get(trickId)
                label = self.labels.get(trickId)
                if aptitude != 0:
                    healRange = PetTricks.TrickHeals[trickId]
                    hp = lerp(healRange[0], healRange[1], aptitude)
                    if hp == healRange[1]:
                        hp = healRange[1]
                        length = 1
                        barColor = (0.7, 0.8, 0.5, 1)
                    else:
                        hp, length = divmod(hp, 1)
                        barColor = (0.9, 1, 0.7, 1)
                    if not label:
                        self.labels[trickId] = DirectLabel(parent=self, relief=None, pos=(0, 0, 0.43 - trickId * 0.155), scale=0.7, text=trickText, text_scale=TTLocalizer.PDPtrickText, text_fg=(0.05, 0.14, 0.4, 1), text_align=TextNode.ALeft, text_pos=(-1.22, -0.05))
                    else:
                        label['text'] = trickText
                    if not bar:
                        bar = DirectWaitBar(parent=self, pos=(0, 0, 0.43 - trickId * 0.155), relief=DGG.SUNKEN, frameSize=(-0.5,
                         0.9,
                         -0.1,
                         0.1), borderWidth=(0.025, 0.025), scale=0.7, frameColor=self.BarFrameColor, barColor=barColor, range=1.0 + FUDGE_FACTOR, value=length + FUDGE_FACTOR, text=str(int(hp)) + ' ' + TTLocalizer.Laff, text_scale=TTLocalizer.PDPlaff, text_fg=(0.05, 0.14, 0.4, 1), text_align=TextNode.ALeft, text_pos=TTLocalizer.PDPlaffPos)
                        self.bars[trickId] = bar
                        button = DirectButton(parent=bar, relief=None, frameSize=(-1.55, 0.9, -0.1, 0.1), pressEffect=0, state=DGG.NORMAL if trickId in owned else DGG.DISABLED, command=self.__speakTrick, extraArgs=[trickId])
                        button.bind(DGG.ENTER, self.__onTrickEnter, extraArgs=[trickId])
                        button.bind(DGG.EXIT, self.__onTrickExit, extraArgs=[trickId])
                        self.trickButtons[trickId] = button
                        scBtn = DirectButton(
                            parent=bar,
                            relief=None,
                            image=self._scButtonImages,
                            image_color=Vec4(0.75, 1.0, 0.6, 1.0),
                            image3_color=Vec4(0.6, 0.6, 0.6, 0.45),
                            image_scale=1.9,
                            pos=(-1.37, 0, 0),
                            state=DGG.NORMAL if trickId in owned else DGG.DISABLED,
                            command=self.__speakTrick,
                            extraArgs=[trickId],
                        )
                        scBtn.bind(DGG.ENTER, self.__onTrickEnter, extraArgs=[trickId])
                        scBtn.bind(DGG.EXIT, self.__onTrickExit, extraArgs=[trickId])
                        self.trickScButtons[trickId] = scBtn
                    else:
                        bar['value'] = length + FUDGE_FACTOR
                        bar['text'] = str(int(hp)) + ' ' + TTLocalizer.Laff
                        state = DGG.NORMAL if trickId in owned else DGG.DISABLED
                        if trickId in self.trickButtons:
                            self.trickButtons[trickId]['state'] = state
                        if trickId in self.trickScButtons:
                            self.trickScButtons[trickId]['state'] = state

        return
