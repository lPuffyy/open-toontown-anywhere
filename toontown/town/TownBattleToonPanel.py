from panda3d.core import *
from toontown.toonbase import ToontownGlobals
from toontown.toonbase.ToontownBattleGlobals import *
from direct.directnotify import DirectNotifyGlobal
import string
from toontown.toon import LaffMeter
from toontown.battle import BattleBase
from direct.gui.DirectGui import *
from panda3d.core import *
from toontown.toonbase import TTLocalizer

class TownBattleToonPanel(DirectFrame):
    notify = DirectNotifyGlobal.directNotify.newCategory('TownBattleToonPanel')

    def __init__(self, id):
        gui = loader.loadModel('phase_3.5/models/gui/battle_gui')
        DirectFrame.__init__(self, relief=None, image=gui.find('**/ToonBtl_Status_BG'), image_color=Vec4(0.5, 0.9, 0.5, 0.7))
        self.setScale(0.8)
        self.initialiseoptions(TownBattleToonPanel)
        self.avatar = None
        self.sosText = DirectLabel(parent=self, relief=None, pos=(0.1, 0, 0.015), text=TTLocalizer.TownBattleToonSOS, text_scale=0.06)
        self.sosText.hide()
        self.sosHead = None
        self.sosNpcId = None
        self.sosHitFrame = DirectFrame(
            parent=self,
            relief=None,
            state=DGG.NORMAL,
            frameSize=(-0.09, 0.09, -0.09, 0.09),
            pos=(0.1, 0, 0.03),
        )
        self.sosHitFrame.bind(DGG.ENTER, self.__showSosTooltip)
        self.sosHitFrame.bind(DGG.EXIT, self.__hideSosTooltip)
        self.sosHitFrame.hide()
        self.sosTooltip = DirectLabel(
            parent=aspect2d,
            relief=None,
            geom=DGG.getDefaultDialogGeom(),
            geom_color=ToontownGlobals.GlobalDialogColor,
            text='',
            text_fg=(0.05, 0.14, 0.4, 1),
            text_scale=0.042,
            text_wordwrap=16,
            text_align=TextNode.ACenter,
            textMayChange=1,
        )
        self.sosTooltip.setBin('gui-popup', 50)
        self.sosTooltip.hide()
        self.fireText = DirectLabel(parent=self, relief=None, pos=(0.1, 0, 0.015), text=TTLocalizer.TownBattleToonFire, text_scale=0.06)
        self.fireText.hide()
        self.undecidedText = DirectLabel(parent=self, relief=None, pos=(0.1, 0, 0.015), text=TTLocalizer.TownBattleUndecided, text_scale=0.1)
        self.healthText = DirectLabel(parent=self, text='', pos=(-0.06, 0, -0.075), text_scale=0.055)
        self.hpChangeEvent = None
        self.gagNode = self.attachNewNode('gag')
        self.gagNode.setPos(0.1, 0, 0.03)
        self.hasGag = 0
        from toontown.toon.InventoryNew import createOrganicStarModel
        organicStarModel = createOrganicStarModel()
        self.organicStar = organicStarModel.copyTo(self.gagNode)
        organicStarModel.removeNode()
        self.organicStar.setPos(-0.065, 0, 0.065)
        self.organicStar.setScale(0.05)
        self.organicStar.hide()
        passGui = gui.find('**/tt_t_gui_bat_pass')
        passGui.detachNode()
        self.passNode = self.attachNewNode('pass')
        self.passNode.setPos(0.1, 0, 0.05)
        passGui.setScale(0.2)
        passGui.reparentTo(self.passNode)
        self.passNode.hide()
        self.laffMeter = None
        self.whichText = DirectLabel(parent=self, text='', pos=(0.1, 0, -0.08), text_scale=0.05)
        self.hide()
        gui.removeNode()
        return

    def setLaffMeter(self, avatar):
        self.notify.debug('setLaffMeter: new avatar %s' % avatar.doId)
        if self.avatar == avatar:
            messenger.send(self.avatar.uniqueName('hpChange'), [avatar.hp, avatar.maxHp, 1])
            return None
        else:
            if self.avatar:
                self.cleanupLaffMeter()
            self.avatar = avatar
            self.laffMeter = LaffMeter.LaffMeter(avatar.style, avatar.hp, avatar.maxHp)
            self.laffMeter.setAvatar(self.avatar)
            self.laffMeter.reparentTo(self)
            self.laffMeter.setPos(-0.06, 0, 0.05)
            self.laffMeter.setScale(0.045)
            self.laffMeter.start()
            self.setHealthText(avatar.hp, avatar.maxHp)
            self.hpChangeEvent = self.avatar.uniqueName('hpChange')
            self.accept(self.hpChangeEvent, self.setHealthText)
        return None

    def setHealthText(self, hp, maxHp, quietly = 0):
        self.healthText['text'] = TTLocalizer.TownBattleHealthText % {'hitPoints': hp,
         'maxHit': maxHp}

    def show(self):
        DirectFrame.show(self)
        if self.laffMeter:
            self.laffMeter.start()

    def hide(self):
        self.__hideSosTooltip()
        DirectFrame.hide(self)
        if self.laffMeter:
            self.laffMeter.stop()

    def updateLaffMeter(self, hp):
        if self.laffMeter:
            self.laffMeter.adjustFace(hp, self.avatar.maxHp)
        self.setHealthText(hp, maxHp)

    def setValues(self, index, track, level = None, numTargets = None, targetIndex = None, localNum = None):
        self.notify.debug('Toon Panel setValues: index=%s track=%s level=%s numTargets=%s targetIndex=%s localNum=%s' % (index,
         track,
         level,
         numTargets,
         targetIndex,
         localNum))
        self.undecidedText.hide()
        self.sosText.hide()
        self.__hideSosTooltip()
        self.__clearSosHead()
        self.fireText.hide()
        self.gagNode.hide()
        self.organicStar.hide()
        self.whichText.hide()
        self.passNode.hide()
        if self.hasGag:
            self.gag.removeNode()
            self.hasGag = 0
        if track == BattleBase.NO_ATTACK or track == BattleBase.UN_ATTACK:
            self.undecidedText.show()
        elif track == BattleBase.PASS_ATTACK:
            self.passNode.show()
        elif track == BattleBase.FIRE:
            self.fireText.show()
            self.whichText.show()
            self.whichText['text'] = self.determineWhichText(numTargets, targetIndex, localNum, index)
        elif track == BattleBase.NPCSOS and self.__showSosHead(targetIndex):
            pass
        elif track == BattleBase.SOS or track == BattleBase.NPCSOS or track == BattleBase.PETSOS:
            self.sosText.show()
        elif track >= MIN_TRACK_INDEX and track <= MAX_TRACK_INDEX:
            self.undecidedText.hide()
            self.passNode.hide()
            self.gagNode.show()
            invButton = base.localAvatar.inventory.buttonLookup(track, level)
            self.gag = invButton.instanceUnderNode(self.gagNode, 'gag')
            self.gag.setScale(0.8)
            self.gag.setPos(0, 0, 0.02)
            self.hasGag = 1
            checkBonus = getattr(self.avatar, 'checkGagBonus', None)
            if checkBonus and checkBonus(track, level):
                self.organicStar.show()
            else:
                self.organicStar.hide()
            if numTargets is not None and targetIndex is not None and localNum is not None:
                self.whichText.show()
                self.whichText['text'] = self.determineWhichText(numTargets, targetIndex, localNum, index)
        else:
            self.notify.error('Bad track value: %s' % track)
        return

    def determineWhichText(self, numTargets, targetIndex, localNum, index):
        returnStr = ''
        targetList = list(range(numTargets))
        targetList.reverse()
        for i in targetList:
            if targetIndex == -1:
                returnStr += 'X'
            elif targetIndex == -2:
                if i == index:
                    returnStr += '-'
                else:
                    returnStr += 'X'
            elif targetIndex >= 0 and targetIndex <= 3:
                if i == targetIndex:
                    returnStr += 'X'
                else:
                    returnStr += '-'
            else:
                self.notify.error('Bad target index: %s' % targetIndex)

        return returnStr

    def __clearSosHead(self):
        self.sosNpcId = None
        if getattr(self, 'sosHitFrame', None) is not None:
            self.sosHitFrame.hide()
        if getattr(self, 'sosHead', None) is not None:
            self.sosHead.detachNode()
            self.sosHead.delete()
            self.sosHead = None

    def __showSosHead(self, npcId):
        from toontown.toon import NPCToons, ToonDNA, ToonHead
        if not npcId or npcId not in NPCToons.NPCToonDict:
            return False
        npcInfo = NPCToons.NPCToonDict[npcId]
        dnaList = npcInfo[2]
        gender = npcInfo[3]
        if dnaList == 'r':
            dnaList = NPCToons.getRandomDNA(npcId, gender)
        dna = ToonDNA.ToonDNA()
        dna.newToonFromProperties(*dnaList)
        head = ToonHead.ToonHead()
        head.setupHead(dna, forGui=1)
        p1 = Point3()
        p2 = Point3()
        head.calcTightBounds(p1, p2)
        t = p1[0]
        p1.setX(-p2[0])
        p2.setX(-t)
        d = p2 - p1
        biggest = max(d[0], d[2], 0.001)
        s = 0.14 / biggest
        mid = (p1 + d / 2.0) * s
        geomXform = hidden.attachNewNode('geomXform')
        for child in head.getChildren():
            child.reparentTo(geomXform)
        geomXform.setPosHprScale(-mid[0], -mid[1] + 1, -mid[2], 180, 0, 0, s, s, s)
        geomXform.reparentTo(head)
        head.reparentTo(self)
        head.setPos(0.1, 0, 0.03)
        self.sosHead = head
        self.sosNpcId = npcId
        self.sosHitFrame.show()
        return True

    def __showSosTooltip(self, event = None):
        if getattr(self, 'sosTooltip', None) is None or not self.sosNpcId:
            return
        from toontown.toon.NPCFriendPanel import getSOSEffectDescription
        name = TTLocalizer.NPCToonNames.get(self.sosNpcId, '')
        desc = getSOSEffectDescription(self.sosNpcId)
        text = '\n'.join(part for part in (name, desc) if part)
        if not text:
            return
        self.sosTooltip['text'] = text
        self.sosTooltip.resetFrameSize()
        width = 0.4
        height = 0.1
        centerZ = 0.0
        try:
            text0 = self.sosTooltip.component('text0')
            p1, p2 = text0.getTightBounds()
            width = max(0.1, p2.getX() - p1.getX())
            height = max(0.05, p2.getZ() - p1.getZ())
            centerZ = (p1.getZ() + p2.getZ()) / 2.0
        except Exception:
            pass
        padW = 0.08
        padH = 0.05
        self.sosTooltip['geom_scale'] = (width + padW, 1.0, height + padH)
        self.sosTooltip['geom_pos'] = (0, 0, centerZ)
        pos = self.getPos(aspect2d)
        targetZ = pos.getZ() - 0.16 - height * 0.5
        halfW = (width + padW) * 0.5
        targetX = max(-0.95 + halfW, min(0.95 - halfW, pos.getX() + 0.08))
        self.sosTooltip.setPos(targetX, 0, targetZ)
        self.sosTooltip.show()

    def __hideSosTooltip(self, event = None):
        if getattr(self, 'sosTooltip', None) is not None:
            self.sosTooltip.hide()

    def cleanup(self):
        self.ignoreAll()
        self.__hideSosTooltip()
        self.__clearSosHead()
        if getattr(self, 'sosHitFrame', None) is not None:
            self.sosHitFrame.destroy()
            self.sosHitFrame = None
        if getattr(self, 'sosTooltip', None) is not None:
            self.sosTooltip.destroy()
            self.sosTooltip = None
        self.cleanupLaffMeter()
        if self.hasGag:
            self.gag.removeNode()
            del self.gag
        if hasattr(self, 'organicStar'):
            self.organicStar.removeNode()
            del self.organicStar
        self.gagNode.removeNode()
        del self.gagNode
        DirectFrame.destroy(self)

    def cleanupLaffMeter(self):
        self.notify.debug('Cleaning up laffmeter!')
        self.ignore(self.hpChangeEvent)
        if self.laffMeter:
            self.laffMeter.destroy()
            self.laffMeter = None
        return
