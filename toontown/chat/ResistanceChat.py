from direct.interval.IntervalGlobal import *
from panda3d.core import *
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals
from toontown.battle import BattleParticles
from direct.particles import Particles
import random
TTBG = ToontownBattleGlobals
TTL = TTLocalizer
_beanJarImages = None
_beanGainRoot = None
_beanGainJar = None
_beanGainLabel = None
_beanGainBonusLabel = None
_beanGainSeq = None
_beanGainDisplayed = 0
_beanGainTotal = 0
EFFECT_RADIUS = 30
RESISTANCE_TOONUP = 0
RESISTANCE_RESTOCK = 1
RESISTANCE_MONEY = 2
resistanceMenu = [RESISTANCE_TOONUP, RESISTANCE_RESTOCK, RESISTANCE_MONEY]
resistanceDict = {RESISTANCE_TOONUP: {'menuName': TTL.ResistanceToonupMenu,
                     'itemText': TTL.ResistanceToonupItem,
                     'chatText': TTL.ResistanceToonupChat,
                     'values': [10,
                                20,
                                40,
                                80,
                                -1],
                     'items': [0,
                               1,
                               2,
                               3,
                               4]},
 RESISTANCE_MONEY: {'menuName': TTL.ResistanceMoneyMenu,
                    'itemText': TTL.ResistanceMoneyItem,
                    'chatText': TTL.ResistanceMoneyChat,
                    'values': [100,
                               200,
                               350,
                               600],
                    'items': [0,
                              1,
                              2,
                              3]},
 RESISTANCE_RESTOCK: {'menuName': TTL.ResistanceRestockMenu,
                      'itemText': TTL.ResistanceRestockItem,
                      'chatText': TTL.ResistanceRestockChat,
                      'values': [TTBG.HEAL_TRACK,
                                 TTBG.TRAP_TRACK,
                                 TTBG.LURE_TRACK,
                                 TTBG.SOUND_TRACK,
                                 TTBG.THROW_TRACK,
                                 TTBG.SQUIRT_TRACK,
                                 TTBG.DROP_TRACK,
                                 -1],
                      'extra': [TTL.MovieNPCSOSHeal,
                                TTL.MovieNPCSOSTrap,
                                TTL.MovieNPCSOSLure,
                                TTL.MovieNPCSOSSound,
                                TTL.MovieNPCSOSThrow,
                                TTL.MovieNPCSOSSquirt,
                                TTL.MovieNPCSOSDrop,
                                TTL.MovieNPCSOSAll],
                      'items': [0,
                                1,
                                2,
                                3,
                                4,
                                5,
                                6,
                                7]}}

def encodeId(menuIndex, itemIndex):
    textId = menuIndex * 100
    textId += resistanceDict[menuIndex]['items'][itemIndex]
    return textId


def decodeId(textId):
    menuIndex = int(textId / 100)
    itemIndex = textId % 100
    return (menuIndex, itemIndex)


def validateId(textId):
    if textId < 0:
        return 0
    menuIndex, itemIndex = decodeId(textId)
    if menuIndex not in resistanceDict:
        return 0
    if itemIndex >= len(resistanceDict[menuIndex]['values']):
        return 0
    return 1


def getItems(menuIndex):
    return resistanceDict[menuIndex]['items']


def getMenuName(textId):
    menuIndex, itemIndex = decodeId(textId)
    return resistanceDict[menuIndex]['menuName']


def getItemText(textId):
    menuIndex, itemIndex = decodeId(textId)
    value = resistanceDict[menuIndex]['values'][itemIndex]
    text = resistanceDict[menuIndex]['itemText']
    if menuIndex is RESISTANCE_TOONUP:
        if value == -1:
            value = TTL.ResistanceToonupItemMax
    elif menuIndex is RESISTANCE_RESTOCK:
        value = resistanceDict[menuIndex]['extra'][itemIndex]
    return text % str(value)


def getChatText(textId):
    menuIndex, itemIndex = decodeId(textId)
    return resistanceDict[menuIndex]['chatText']


def getItemValue(textId):
    menuIndex, itemIndex = decodeId(textId)
    return resistanceDict[menuIndex]['values'][itemIndex]


def getRandomId():
    menuIndex = random.choice(resistanceMenu)
    itemIndex = random.choice(getItems(menuIndex))
    return encodeId(menuIndex, itemIndex)


def getMoneyEffectValue(itemValue, holidayIds = None):
    if itemValue > 0 and ToontownGlobals.isDoubleJellybeanHoliday(holidayIds):
        return itemValue * 2
    return itemValue


def _cleanupJellybeanGainPopup(fromSequence = False):
    global _beanGainRoot, _beanGainJar, _beanGainLabel, _beanGainBonusLabel, _beanGainSeq
    global _beanGainDisplayed, _beanGainTotal
    seq = _beanGainSeq
    _beanGainSeq = None
    if seq is not None and not fromSequence:
        seq.pause()
    if _beanGainBonusLabel is not None:
        _beanGainBonusLabel.destroy()
        _beanGainBonusLabel = None
    if _beanGainLabel is not None:
        _beanGainLabel.destroy()
        _beanGainLabel = None
    if _beanGainJar is not None:
        _beanGainJar.destroy()
        _beanGainJar = None
    if _beanGainRoot is not None:
        _beanGainRoot.destroy()
        _beanGainRoot = None
    _beanGainDisplayed = 0
    _beanGainTotal = 0


def showJellybeanGainPopup(amount, isDoubled = False):
    global _beanJarImages, _beanGainRoot, _beanGainJar, _beanGainLabel, _beanGainBonusLabel
    global _beanGainSeq, _beanGainDisplayed, _beanGainTotal
    if amount <= 0:
        return
    from direct.gui.DirectFrame import DirectFrame
    from direct.gui.DirectLabel import DirectLabel

    isActive = _beanGainRoot is not None and not _beanGainRoot.isEmpty()
    if isActive:
        if _beanGainSeq is not None:
            _beanGainSeq.pause()
            _beanGainSeq = None
        startVal = _beanGainDisplayed
        _beanGainTotal += amount
        _beanGainRoot.setColorScale(VBase4(1, 1, 1, 1))
        if _beanGainBonusLabel is not None:
            if isDoubled:
                _beanGainBonusLabel.show()
    else:
        _cleanupJellybeanGainPopup()
        if _beanJarImages is None:
            _beanJarImages = loader.loadModel('phase_4/models/props/tot_jar')
        jarImage = _beanJarImages.find('**/tot_jar') if _beanJarImages else None
        if jarImage is not None and jarImage.isEmpty():
            jarImage = None
        _beanGainRoot = DirectFrame(
            parent=aspect2d,
            relief=None,
            scale=0.5,
            pos=(0.0, 0.0, 0.62),
        )
        _beanGainRoot.setColorScale(VBase4(1, 1, 1, 0))
        _beanGainJar = DirectFrame(
            parent=_beanGainRoot,
            relief=None,
            image=jarImage,
        )
        _beanGainLabel = DirectLabel(
            parent=_beanGainJar,
            relief=None,
            text='+0',
            text_pos=(0.02, -0.2),
            text_scale=0.22,
            text_fg=(0.95, 0.0, 0.0, 1.0),
            text_shadow=(0.0, 0.0, 0.0, 1.0),
            text_font=ToontownGlobals.getSignFont(),
        )
        _beanGainBonusLabel = DirectLabel(
            parent=_beanGainJar,
            relief=None,
            text='2x',
            text_pos=(0.28, 0.25),
            text_scale=0.2,
            text_fg=(1.0, 0.95, 0.15, 1.0),
            text_shadow=(0.0, 0.0, 0.0, 1.0),
            text_font=ToontownGlobals.getSignFont(),
        )
        if not isDoubled:
            _beanGainBonusLabel.hide()
        startVal = 0
        _beanGainTotal = amount

    def countUp(t, startVal, endVal):
        global _beanGainDisplayed
        _beanGainDisplayed = int(startVal + t * (endVal - startVal) + 0.5)
        if _beanGainLabel is not None:
            _beanGainLabel['text'] = '+%d' % _beanGainDisplayed

    def setCountColor(color):
        if _beanGainLabel is not None:
            _beanGainLabel['text_fg'] = color

    seq = Sequence()
    if not isActive:
        seq.append(LerpColorScaleInterval(_beanGainRoot, 0.3, VBase4(1, 1, 1, 1), startColorScale=VBase4(1, 1, 1, 0)))
    seq.append(Func(setCountColor, VBase4(0.95, 0.0, 0.0, 1.0)))
    seq.append(LerpFunc(countUp, duration=1.0, extraArgs=[startVal, _beanGainTotal]))
    seq.append(Func(setCountColor, VBase4(0.95, 0.95, 0.0, 1.0)))
    seq.append(Wait(2.5))
    seq.append(LerpColorScaleInterval(_beanGainRoot, 0.5, VBase4(1, 1, 1, 0), startColorScale=VBase4(1, 1, 1, 1)))
    seq.append(Func(_cleanupJellybeanGainPopup, True))
    _beanGainSeq = seq
    _beanGainSeq.start()


def doEffect(textId, speakingToon, nearbyToons):
    menuIndex, itemIndex = decodeId(textId)
    itemValue = getItemValue(textId)
    if menuIndex == RESISTANCE_TOONUP:
        effect = BattleParticles.loadParticleFile('resistanceEffectSparkle.ptf')
        fadeColor = VBase4(1, 0.5, 1, 1)
    elif menuIndex == RESISTANCE_MONEY:
        if hasattr(base, 'localAvatar') and base.localAvatar and base.localAvatar.doId in nearbyToons:
            newsMgr = getattr(getattr(base, 'cr', None), 'newsManager', None)
            holidayIds = newsMgr.getHolidayIdList() if newsMgr else ()
            isDoubled = itemValue > 0 and ToontownGlobals.isDoubleJellybeanHoliday(holidayIds)
            gained = getMoneyEffectValue(itemValue, holidayIds)
            if gained > 0:
                try:
                    showJellybeanGainPopup(gained, isDoubled=isDoubled)
                except Exception:
                    pass
        effect = BattleParticles.loadParticleFile('resistanceEffectBean.ptf')
        bean = loader.loadModel('phase_4/models/props/jellybean4.bam')
        bean = bean.find('**/jellybean')
        colors = {'particles-1': (1, 1, 0, 1),
         'particles-2': (1, 0, 0, 1),
         'particles-3': (0, 1, 0, 1),
         'particles-4': (0, 0, 1, 1),
         'particles-5': (1, 0, 1, 1)}
        for name, color in list(colors.items()):
            node = bean.copyTo(NodePath())
            node.setColorScale(*color)
            p = effect.getParticlesNamed(name)
            p.renderer.setGeomNode(node.node())

        fadeColor = VBase4(0, 1, 0, 1)
    elif menuIndex == RESISTANCE_RESTOCK:
        effect = BattleParticles.loadParticleFile('resistanceEffectSprite.ptf')
        invModel = loader.loadModel('phase_3.5/models/gui/inventory_icons')
        invModel.setScale(4)
        invModel.flattenLight()
        icons = []
        if itemValue != -1:
            for item in range(6):
                iconName = ToontownBattleGlobals.AvPropsNew[itemValue][item]
                icons.append(invModel.find('**/%s' % iconName))

        else:
            tracks = list(range(7))
            random.shuffle(tracks)
            for i in range(6):
                track = tracks[i]
                item = random.randint(0, 5)
                iconName = ToontownBattleGlobals.AvPropsNew[track][item]
                icons.append(invModel.find('**/%s' % iconName))

        iconDict = {'particles-1': icons[0],
         'particles-2': icons[1],
         'particles-3': icons[2],
         'particles-4': icons[3],
         'particles-5': icons[4],
         'particles-6': icons[5]}
        for name, icon in list(iconDict.items()):
            p = effect.getParticlesNamed(name)
            p.renderer.setFromNode(icon)

        fadeColor = VBase4(0, 0, 1, 1)
    else:
        return
    recolorToons = Parallel()
    for toonId in nearbyToons:
        toon = base.cr.doId2do.get(toonId)
        if toon and not toon.ghostMode:
            i = Sequence(toon.doToonColorScale(fadeColor, 0.3), toon.doToonColorScale(toon.defaultColorScale, 0.3), Func(toon.restoreDefaultColorScale))
            recolorToons.append(i)

    i = Parallel(ParticleInterval(effect, speakingToon, worldRelative=0, duration=3, cleanup=True), Sequence(Wait(0.2), recolorToons), autoFinish=1)
    i.start()
