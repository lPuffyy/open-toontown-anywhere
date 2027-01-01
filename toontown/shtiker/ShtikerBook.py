from panda3d.core import *
from panda3d.otp import *
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import ScreenAnchors
from direct.showbase import DirectObject
from direct.fsm import StateData
from direct.gui.DirectGui import *
from direct.gui import DirectGuiGlobals as DGG
from panda3d.core import *
from toontown.toonbase import TTLocalizer
from toontown.effects import DistributedFireworkShow
from toontown.parties import DistributedPartyFireworksActivity
from direct.directnotify import DirectNotifyGlobal
from direct.task import Task
from direct.interval.IntervalGlobal import LerpPosInterval, Parallel
import builtins


# [CUSTOM - anywhere] CHG-57: mobile-safe placement for the Settings remote.
# The mobile page (toontown-anywhere/web/tta-ui.js) lays its touch controls out
# in screen-height units using the safe-area insets.  Its chatInsets() bridge
# reports the right/top extent of that overlay in aspect2d units, which is
# enough to recover the touch layout here and keep the remote clear of it.
_HUD_BOOK_RECT = (1.175 - 0.1525, -0.83 - 0.1525, 1.175 + 0.1525, -0.83 + 0.1525)
_HUD_SETTINGS_DEFAULT_PLACEMENT = (1.175, -0.5575, 1.175, -0.4195)
_HUD_SETTINGS_ICON_HALF = 0.1
_HUD_SETTINGS_LABEL_HALF_W = 0.0775
_HUD_SETTINGS_LABEL_HALF_H = 0.028
_HUD_SETTINGS_LABEL_GAP = 0.01


def _hudRectOverlap(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _solveHudTouchMetrics(top, right, safeRight, safeBottom):
    """Recover (actionAvailable, sc/H, 1/H) from the page's chatInsets().
    Returns (action, s, y) or None.  The ratios match tta-ui.js's touch layout."""
    if top <= 1e-9 or right <= 1e-9:
        return None
    candidates = []
    for action in (True, False):
        rightCoeff = 468.0 if action else 244.0
        # Neither the 16px nor the 24px minimum inset is active.
        s = top / 592.0
        if abs(right - rightCoeff * s) < 1e-4:
            for sc in (1.0, 1.45):
                y = s / sc
                if 16.0 * y <= safeBottom + 1e-9 and 24.0 * y <= safeRight + 1e-9 and 100.0 < 1.0 / y < 5000.0:
                    candidates.append((action, s, y))
        # Only the 24px minimum right inset is active.
        y = (right - rightCoeff * s + 2.0 * safeRight) / 48.0
        sc = s / y if y > 0 else 0.0
        if y > 0 and 16.0 * y <= safeBottom + 1e-9 and 24.0 * y > safeRight - 1e-9 and (abs(sc - 1.0) < 0.05 or abs(sc - 1.45) < 0.05):
            candidates.append((action, s, y))
        # Only the 16px minimum bottom inset is active.
        s = right / rightCoeff
        y = (top - 592.0 * s + 2.0 * safeBottom) / 32.0
        sc = s / y if y > 0 else 0.0
        if y > 0 and 16.0 * y > safeBottom - 1e-9 and 24.0 * y <= safeRight + 1e-9 and (abs(sc - 1.0) < 0.05 or abs(sc - 1.45) < 0.05):
            candidates.append((action, s, y))
        # Both minimum insets are active.
        denom = 888.0 - rightCoeff
        s = (1.5 * top + 3.0 * safeBottom - 2.0 * safeRight - right) / denom
        y = (top - 592.0 * s + 2.0 * safeBottom) / 32.0
        sc = s / y if y > 0 else 0.0
        if s > 0 and y > 0 and 16.0 * y > safeBottom - 1e-9 and 24.0 * y > safeRight - 1e-9 and (abs(sc - 1.0) < 0.05 or abs(sc - 1.45) < 0.05):
            candidates.append((action, s, y))
    if not candidates:
        return None
    def _key(item):
        action, s, y = item
        sc = s / y if y > 0 else 99.0
        error = min(abs(sc - 1.0), abs(sc - 1.45))
        return (0 if error < 0.01 else 1, error, 0 if action else 1)
    candidates.sort(key=_key)
    return candidates[0]


def _hudTouchControls(aspect, safeLeft, safeRight, safeTop, safeBottom, top, right):
    """Rectangles of the mobile touch HUD in bottomRight-anchor local units,
    matching toontown-anywhere/web/tta-ui.js.  None when it cannot be recovered."""
    solution = _solveHudTouchMetrics(top, right, safeRight, safeBottom)
    if solution is None:
        return None
    action, s, y = solution
    cL = max(safeLeft, 24.0 * y)
    cR = max(safeRight, 24.0 * y)
    cT = max(safeTop, 6.0 * y)
    cB = max(safeBottom, 16.0 * y)
    js, jb, cb, sb, pb = 150.0 * s, 92.0 * s, 58.0 * s, 62.0 * s, 112.0 * s
    rects = {}
    def add(name, x, yy, w, h):
        cx = x + w / 2.0
        cy = yy + h / 2.0
        u = 4.0 / 3.0 + 2.0 * safeRight + 2.0 * (cx - aspect)
        ww = 1.0 - 2.0 * safeBottom - 2.0 * cy
        rects[name] = (u - w, ww - h, u + w, ww + h)
    add('joy', cL + 20.0 * s, 1.0 - js - cB - 24.0 * s, js, js)
    jx = aspect - jb - cR - 30.0 * s
    jy = 1.0 - jb - cB - 130.0 * s
    gap = 10.0 * s
    pairX = jx + jb / 2.0 - cb - gap / 2.0
    add('cam', pairX, jy - cb - 16.0 * s, cb, cb)
    add('gags', pairX + cb + gap, jy - cb - 16.0 * s, cb, cb)
    add('sprint', jx + (jb - sb) / 2.0, jy + jb + 14.0 * s, sb, sb)
    add('act', jx - jb - 20.0 * s, min(jy + 70.0 * s, 1.0 - jb - cB - 8.0 * s), jb, jb)
    add('fps', aspect / 2.0 - 40.0 * s, cT + 4.0 * s, 80.0 * s, 20.0 * s)
    exitSize = max(44.0 * y, 38.0 * s)
    exitRight = max(120.0 * s, 0.30)
    exitTop = max(safeTop + 4.0 * y, safeTop + 0.0675 - exitSize / 2.0)
    add('exit', aspect - safeRight - exitRight - exitSize, exitTop, exitSize, exitSize)
    tb = 62.0 * s
    ty = 1.0 - js - cB - 24.0 * s - tb - 24.0 * s
    add('tasks', cL + 20.0 * s + (js - tb) / 2.0, ty, tb, tb)
    py = 1.0 - pb - cB - 20.0 * s
    add('padl', aspect / 2.0 - pb - 14.0 * s, py, pb, pb)
    add('padr', aspect / 2.0 + 14.0 * s, py, pb, pb)
    return rects


def _findHudSettingsPlacement(aspect, safeLeft, safeRight, safeTop, safeBottom, controls):
    """Pick the Settings icon/label position nearest the Shticker Book that
    clears the touch controls, the book and the safe screen edges."""
    book = _HUD_BOOK_RECT
    obstacles = list(controls.values()) + [book]
    uMin = 4.0 / 3.0 - 2.0 * aspect + 2.0 * safeLeft + 2.0 * safeRight
    uMax = 4.0 / 3.0
    wMin = -1.0
    wMax = 1.0 - 2.0 * safeTop - 2.0 * safeBottom
    pad = 0.006
    preferred = (1.175, -0.5575)
    iconHalf = _HUD_SETTINGS_ICON_HALF
    lh = _HUD_SETTINGS_LABEL_HALF_H
    lw = _HUD_SETTINGS_LABEL_HALF_W
    gap = _HUD_SETTINGS_LABEL_GAP
    variants = (
        ('left', -(iconHalf + gap + 2.0 * lw), iconHalf, -iconHalf, iconHalf, -(iconHalf + gap + lw), 0.0),
        ('above', -iconHalf, iconHalf, -iconHalf, iconHalf + gap + 2.0 * lh, 0.0, iconHalf + gap + lh),
        ('below', -iconHalf, iconHalf, -(iconHalf + gap + 2.0 * lh), iconHalf, 0.0, -(iconHalf + gap + lh)),
        ('right', -iconHalf, iconHalf + gap + 2.0 * lw, -iconHalf, iconHalf, iconHalf + gap + lw, 0.0),
    )
    best = None
    for name, minDx, maxDx, minDw, maxDw, labelDx, labelDw in variants:
        boundedUMin = uMin + pad - minDx
        boundedUMax = uMax - pad - maxDx
        # Keep the icon itself above the Shticker Book, not just its label.
        boundedWMin = max(wMin + pad - minDw, book[3] + pad + iconHalf)
        boundedWMax = wMax - pad - maxDw
        if boundedUMin > boundedUMax or boundedWMin > boundedWMax:
            continue
        us = {preferred[0], boundedUMin, boundedUMax}
        ws = {preferred[1], boundedWMin, boundedWMax}
        for o in obstacles:
            ol, ob, oright, ot = o[0] - pad, o[1] - pad, o[2] + pad, o[3] + pad
            us.add(ol - maxDx)
            us.add(oright - minDx)
            ws.add(ob - maxDw)
            ws.add(ot - minDw)
        uvals = [v for v in us if boundedUMin - 1e-9 <= v <= boundedUMax + 1e-9]
        wvals = [v for v in ws if boundedWMin - 1e-9 <= v <= boundedWMax + 1e-9]
        for u in uvals:
            for w in wvals:
                combined = (u + minDx, w + minDw, u + maxDx, w + maxDw)
                hit = False
                for o in obstacles:
                    if _hudRectOverlap(combined, (o[0] - pad, o[1] - pad, o[2] + pad, o[3] + pad)):
                        hit = True
                        break
                if hit:
                    continue
                score = (u - preferred[0]) ** 2 + (w - preferred[1]) ** 2
                if name != 'above':
                    score += 0.0005
                if best is None or score < best[0]:
                    best = (score, u, w, u + labelDx, w + labelDw)
    if best is None:
        return None
    return (best[1], best[2], best[3], best[4])


class ShtikerBook(DirectFrame, StateData.StateData):
    notify = DirectNotifyGlobal.directNotify.newCategory('ShtikerBook')
    # Defaults keep lightweight __new__-built test doubles safe.
    __settingsRevealed = 0
    __settingsHovered = 0
    __settingsGuard = 0
    __settingsHideTask = None
    __settingsGuardTask = None
    __settingsAutoHideTask = None
    __settingsAnim = None
    __settingsPlacement = None
    __settingsIgnoreHover = 0

    def __init__(self, doneEvent):
        DirectFrame.__init__(self, relief=None, sortOrder=DGG.BACKGROUND_SORT_INDEX)
        self.initialiseoptions(ShtikerBook)
        StateData.StateData.__init__(self, doneEvent)
        self.pages = []
        self.pageTabs = []
        self.currPageTabIndex = None
        self.pageTabFrame = DirectFrame(parent=self, relief=None, pos=(0.93, 1, 0), scale=1.25)
        self.pageTabFrame.hide()
        self.currPageIndex = None
        self.pageBeforeNews = None
        self.entered = 0
        self.safeMode = 0
        self.__obscured = 0
        self.__shown = 0
        self.__isOpen = 0
        # [CUSTOM - anywhere] CHG-57: standalone Options overlay, independent of the book/place FSM.
        self.__hudSettingsOpen = 0
        # [CUSTOM - anywhere] CHG-57: TTR-style hide-until-hovered/tapped remote.
        self.__settingsRevealed = 0
        self.__settingsHovered = 0
        self.__settingsGuard = 0
        self.__settingsHideTask = None
        self.__settingsGuardTask = None
        self.__settingsAutoHideTask = None
        self.__settingsAnim = None
        self.__settingsPlacement = None
        self.__settingsIgnoreHover = 0
        self.hide()
        self.setPos(0, 0, 0.1)
        self.pageOrder = [TTLocalizer.OptionsPageTitle,
         TTLocalizer.ShardPageTitle,
         TTLocalizer.GroupsPageTitle,
         TTLocalizer.MapPageTitle,
         TTLocalizer.InventoryPageTitle,
         TTLocalizer.QuestPageToonTasks,
         TTLocalizer.TrackPageShortTitle,
         TTLocalizer.SuitPageTitle,
         TTLocalizer.FishPageTitle,
         TTLocalizer.KartPageTitle,
         TTLocalizer.DisguisePageTitle,
         TTLocalizer.NPCFriendPageTitle,
         TTLocalizer.GardenPageTitle,
         TTLocalizer.GolfPageTitle,
         TTLocalizer.EventsPageName,
         TTLocalizer.DoodlePageTitle,
         TTLocalizer.NewsPageName]
        return

    def setSafeMode(self, setting):
        self.safeMode = setting

    def enter(self):
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: SHTICKERBOOK: Open')
        if self.entered:
            return
        if self.__hudSettingsOpen:
            self.__closeHudSettings()
        self.entered = 1
        messenger.send('releaseDirector')
        messenger.send('stickerBookEntered')
        base.playSfx(self.openSound)
        base.disableMouse()
        base.render.hide()
        base.setBackgroundColor(0.05, 0.15, 0.4)
        base.setCellsAvailable([base.rightCells[0]], 0)
        self.oldMin2dAlpha = NametagGlobals.getMin2dAlpha()
        self.oldMax2dAlpha = NametagGlobals.getMax2dAlpha()
        NametagGlobals.setMin2dAlpha(0.8)
        NametagGlobals.setMax2dAlpha(1.0)
        self.__isOpen = 1
        self.__setButtonVisibility()
        self.show()
        self.showPageArrows()
        if not self.safeMode:
            self.accept('shtiker-page-done', self.__pageDone)
            self.accept(ToontownGlobals.StickerBookHotkey, self.__close)
            self.accept(ToontownGlobals.OptionsPageHotkey, self.__close)
            self.pageTabFrame.show()
        self.pages[self.currPageIndex].enter()
        if hasattr(localAvatar, 'newsButtonMgr') and localAvatar.newsButtonMgr:
            localAvatar.newsButtonMgr.hideNewIssueButton()

    def exit(self):
        if not self.entered:
            return
        self.entered = 0
        messenger.send('stickerBookExited')
        base.playSfx(self.closeSound)
        self.pages[self.currPageIndex].exit()
        base.render.show()
        setBlackBackground = 0
        for obj in list(base.cr.doId2do.values()):
            if isinstance(obj, DistributedFireworkShow.DistributedFireworkShow) or isinstance(obj, DistributedPartyFireworksActivity.DistributedPartyFireworksActivity):
                setBlackBackground = 1

        if setBlackBackground:
            base.setBackgroundColor(Vec4(0, 0, 0, 1))
        else:
            base.setBackgroundColor(ToontownGlobals.DefaultBackgroundColor)
        gsg = base.win.getGsg()
        if gsg:
            base.render.prepareScene(gsg)
        NametagGlobals.setMin2dAlpha(self.oldMin2dAlpha)
        NametagGlobals.setMax2dAlpha(self.oldMax2dAlpha)
        base.setCellsAvailable([base.rightCells[0]], 1)
        self.__isOpen = 0
        self.hide()
        self.hideButton()
        cleanupDialog('globalDialog')
        self.pageTabFrame.hide()
        self.ignore('shtiker-page-done')
        self.ignore(ToontownGlobals.StickerBookHotkey)
        self.ignore(ToontownGlobals.OptionsPageHotkey)
        self.ignore('arrow_right')
        self.ignore('arrow_left')
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: SHTICKERBOOK: Close')

    def load(self):
        self.checkGardenStarted = localAvatar.getGardenStarted()
        bookModel = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        paper = bookModel.find('**/big_book')
        self['image'] = paper
        self['image_scale'] = (2, 1, 1.5)
        self.resetFrameSize()
        low, high = paper.getTightBounds()
        paperScale = self['image_scale'][2]
        self.sidebarMidpoint = .5 * (low.z + high.z) * paperScale
        self.sidebarTop = high.z * paperScale - .04
        self.bookOpenButton = DirectButton(image=(bookModel.find('**/BookIcon_CLSD'), bookModel.find('**/BookIcon_OPEN'), bookModel.find('**/BookIcon_RLVR')), relief=None, parent=ScreenAnchors.bottomRight(), pos=(1.175, 0, -0.83), scale=0.305, command=self.__open)
        self.bookCloseButton = DirectButton(image=(bookModel.find('**/BookIcon_OPEN'), bookModel.find('**/BookIcon_CLSD'), bookModel.find('**/BookIcon_RLVR2')), relief=None, parent=ScreenAnchors.bottomRight(), pos=(1.175, 0, -0.83), scale=0.305, command=self.__close)
        # [CUSTOM - anywhere] CHG-57: shortcut straight to Options without opening the Shticker Book first.
        # Reuse the existing Options tab icon from the Shticker Book palette (no new asset).
        optionsIconModel = loader.loadModel('phase_3.5/models/gui/sos_textures')
        optionsIcon = optionsIconModel.find('**/switch')
        self.settingsButton = DirectButton(relief=None, image=(optionsIcon, optionsIcon, optionsIcon), image_scale=(0.9, 1, 0.9), parent=ScreenAnchors.bottomRight(), pos=(1.175, 0, -0.5575), scale=0.2, sortOrder=1, command=self.__openOptions)
        self.settingsLabel = DirectLabel(parent=ScreenAnchors.bottomRight(), relief=None, state=DGG.NORMAL, text=TTLocalizer.HudSettingsButton, text_scale=0.045, text_fg=(1, 1, 1, 1), text_shadow=(0, 0, 0, 1), text_font=ToontownGlobals.getInterfaceFont(), pos=(1.175, 0, -0.4195), sortOrder=1)
        # Invisible hit area over the remote and the Shticker Book while the
        # remote is tucked away.  Hover reveals it; a tap only pulls it up so a
        # touch never opens the book by surprise.
        self.settingsHotspot = DirectButton(relief=None, image=None, frameSize=(0, 0, 0, 0), state=DGG.NORMAL, sortOrder=2, parent=ScreenAnchors.bottomRight(), pos=(1.175, 0, -0.5575), command=None, rolloverSound=None, clickSound=None, pressEffect=0)
        self.settingsButton.bind(DGG.WITHIN, self.__settingsPointerEnter, extraArgs=['settings'])
        self.settingsButton.bind(DGG.WITHOUT, self.__settingsPointerLeave, extraArgs=['settings'])
        self.settingsLabel.bind(DGG.WITHIN, self.__settingsPointerEnter, extraArgs=['label'])
        self.settingsLabel.bind(DGG.WITHOUT, self.__settingsPointerLeave, extraArgs=['label'])
        self.settingsHotspot.bind(DGG.WITHIN, self.__settingsPointerEnter, extraArgs=['hotspot'])
        self.settingsHotspot.bind(DGG.WITHOUT, self.__settingsPointerLeave, extraArgs=['hotspot'])
        self.settingsHotspot.bind(DGG.B1PRESS, self.__settingsHotspotPress)
        self.bookOpenButton.bind(DGG.WITHIN, self.__settingsPointerEnter, extraArgs=['book'])
        self.bookOpenButton.bind(DGG.WITHOUT, self.__settingsPointerLeave, extraArgs=['book'])
        self.settingsButton.hide()
        self.settingsLabel.hide()
        self.settingsHotspot.hide()
        optionsIconModel.removeNode()
        # Standalone Options frame: same existing paper background as the book page, but no book UI/animation.
        settingsModel = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        self.settingsFrame = DirectFrame(relief=None, sortOrder=DGG.BACKGROUND_SORT_INDEX, parent=aspect2d)
        self.settingsFrame['image'] = settingsModel.find('**/big_book')
        self.settingsFrame['image_scale'] = (2, 1, 1.5)
        self.settingsFrame.resetFrameSize()
        self.settingsFrame.setPos(0, 0, 0.1)
        settingsModel.removeNode()
        settingsButtonGui = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        self.settingsCloseButton = DirectButton(parent=self.settingsFrame, relief=None, image=(settingsButtonGui.find('**/CloseBtn_UP'), settingsButtonGui.find('**/CloseBtn_DN'), settingsButtonGui.find('**/CloseBtn_Rllvr')), scale=1.6, pos=(0.86, 0, 0.63), command=self.__closeHudSettings)
        settingsButtonGui.removeNode()
        self.settingsFrame.hide()
        self.bookOpenButton.hide()
        self.bookCloseButton.hide()
        self.__updateSettingsGeometry()
        self.__setButtonVisibility()
        self.nextArrow = DirectButton(parent=self, relief=None, image=(bookModel.find('**/arrow_button'), bookModel.find('**/arrow_down'), bookModel.find('**/arrow_rollover')), scale=(0.1, 0.1, 0.1), pos=(0.838, 0, -0.661), command=self.__pageChange, extraArgs=[1])
        self.prevArrow = DirectButton(parent=self, relief=None, image=(bookModel.find('**/arrow_button'), bookModel.find('**/arrow_down'), bookModel.find('**/arrow_rollover')), scale=(-0.1, 0.1, 0.1), pos=(-0.838, 0, -0.661), command=self.__pageChange, extraArgs=[-1])
        arrowTop = self.nextArrow.guiItem.getFrame()[3]
        self.sidebarBottom = self.getRelativePoint(self.nextArrow, Point3(0, 0, arrowTop)).z + .04
        bookModel.removeNode()
        self.openSound = base.loader.loadSfx('phase_3.5/audio/sfx/GUI_stickerbook_open.ogg')
        self.closeSound = base.loader.loadSfx('phase_3.5/audio/sfx/GUI_stickerbook_delete.ogg')
        self.pageSound = base.loader.loadSfx('phase_3.5/audio/sfx/GUI_stickerbook_turn.ogg')
        return

    def unload(self):
        loader.unloadModel('phase_3.5/models/gui/stickerbook_gui')
        self.__cancelSettingsTimers()
        if self.__settingsAnim is not None:
            try:
                self.__settingsAnim.pause()
            except Exception:
                pass
            self.__settingsAnim = None
        if self.__hudSettingsOpen:
            self.__closeHudSettings(restoreAvatar=False)
        self.settingsCloseButton.destroy()
        del self.settingsCloseButton
        self.settingsFrame.destroy()
        del self.settingsFrame
        self.destroy()
        self.bookOpenButton.destroy()
        del self.bookOpenButton
        self.bookCloseButton.destroy()
        del self.bookCloseButton
        self.settingsButton.destroy()
        del self.settingsButton
        self.settingsLabel.destroy()
        del self.settingsLabel
        self.settingsHotspot.destroy()
        del self.settingsHotspot
        self.nextArrow.destroy()
        del self.nextArrow
        self.prevArrow.destroy()
        del self.prevArrow
        for page in self.pages:
            page.unload()

        del self.pages
        for pageTab in self.pageTabs:
            pageTab.destroy()

        del self.pageTabs
        del self.currPageTabIndex
        del self.openSound
        del self.closeSound
        del self.pageSound

    def addPage(self, page, pageName = 'Page'):
        if pageName not in self.pageOrder:
            self.notify.error('Trying to add page %s in the ShtickerBook. Page not listed in the order.' % pageName)
            return
        # Progression pages can arrive late. Keep Events, Doodle and News at
        # the end in that order, without reordering the other existing pages.
        trailing = (TTLocalizer.EventsPageName, TTLocalizer.DoodlePageTitle, TTLocalizer.NewsPageName)
        after = trailing[trailing.index(pageName) + 1:] if pageName in trailing else trailing
        pageIndex = next((i for i, existing in enumerate(self.pages) if existing.pageName in after),
                         len(self.pages))
        self.pages.insert(pageIndex, page)
        if self.currPageIndex is not None and pageIndex <= self.currPageIndex:
            self.currPageIndex += 1
        if self.currPageTabIndex is not None and pageIndex <= self.currPageTabIndex:
            self.currPageTabIndex += 1
        page.setBook(self)
        page.setPageName(pageName)
        page.reparentTo(self)
        self.addPageTab(page, pageIndex, pageName)
        from toontown.shtiker import MapPage
        if isinstance(page, MapPage.MapPage):
            self.pageBeforeNews = page

    def addPageTab(self, page, pageIndex, pageName = 'Page'):
        def goToPage():
            messenger.send('wakeup')
            base.playSfx(self.pageSound)
            self.setPage(page)
            if base.config.GetBool('want-qa-regression', 0):
                self.notify.info('QA-REGRESSION: SHTICKERBOOK: Browse tabs %s' % page.pageName)
            localAvatar.newsButtonMgr.setGoingToNewsPageFromStickerBook(False)
            localAvatar.newsButtonMgr.showAppropriateButton()

        iconGeom = None
        iconImage = None
        iconScale = 1
        iconColor = Vec4(1)
        buttonPressedCommand = goToPage
        extraArgs = []
        if pageName == TTLocalizer.OptionsPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/switch')
            iconModels.detachNode()
        elif pageName == TTLocalizer.ShardPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/district')
            iconModels.detachNode()
        elif pageName == TTLocalizer.GroupsPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/friendslist_gui')
            iconGeom = iconModels.find('**/FriendsBox_Closed')
            iconScale = 3.2
            iconModels.detachNode()
        elif pageName == TTLocalizer.MapPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/teleportIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.InventoryPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/inventory_icons')
            iconGeom = iconModels.find('**/inventory_tart')
            iconScale = 7
            iconModels.detachNode()
        elif pageName == TTLocalizer.QuestPageToonTasks:
            iconModels = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
            iconGeom = iconModels.find('**/questCard')
            iconScale = 0.9
            iconModels.detachNode()
        elif pageName == TTLocalizer.TrackPageShortTitle:
            iconGeom = iconModels = loader.loadModel('phase_3.5/models/gui/filmstrip')
            iconScale = 1.1
            iconColor = Vec4(0.7, 0.7, 0.7, 1)
            iconModels.detachNode()
        elif pageName == TTLocalizer.SuitPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/gui_gear')
            iconModels.detachNode()
        elif pageName == TTLocalizer.FishPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/fish')
            iconModels.detachNode()
        elif pageName == TTLocalizer.GardenPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/gardenIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.DisguisePageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/disguise2')
            iconColor = Vec4(0.7, 0.7, 0.7, 1)
            iconModels.detachNode()
        elif pageName == TTLocalizer.NPCFriendPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/playingCard')
            iconImage = iconModels.find('**/card_back')
            iconGeom = iconModels.find('**/logo')
            iconScale = 0.22
            iconModels.detachNode()
        elif pageName == TTLocalizer.KartPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/kartIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.GolfPageTitle:
            iconModels = loader.loadModel('phase_6/models/golf/golf_gui')
            iconGeom = iconModels.find('**/score_card_icon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.EventsPageName:
            iconModels = loader.loadModel('phase_4/models/parties/partyStickerbook')
            iconGeom = iconModels.find('**/Stickerbook_PartyIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.DoodlePageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/PetControlPannel')
            icon = iconModels.find('**/PetBattleIcon')
            low, high = icon.getTightBounds()
            iconGeom = NodePath('doodle-tab-icon')
            centered = icon.copyTo(iconGeom)
            centered.setPos(centered.getPos() - (low + high) * 0.5)
            iconScale = 0.86 / max(high.x - low.x, high.z - low.z)
            iconModels.removeNode()
        elif pageName == TTLocalizer.NewsPageName:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/tt_t_gui_sbk_newsPageTab')
            iconModels.detachNode()
            buttonPressedCommand = self.goToNewsPage
            extraArgs = [page]
        if pageName == TTLocalizer.OptionsPageTitle:
            pageName = TTLocalizer.OptionsTabTitle
        tabWidth, tabHeight, tabScale = .575, .53, .06
        pageTab = DirectButton(parent=self.pageTabFrame, relief=DGG.RAISED,
         frameSize=(-tabWidth, tabWidth, -tabHeight, tabHeight), borderWidth=(0.05, 0.05), text=('',
         '',
         pageName,
           ''), text_align=TextNode.ALeft, text_pos=(1, -0.2), text_scale=TTLocalizer.SBpageTab, text_fg=(1, 1, 1, 1), text_shadow=(0, 0, 0, 1), image=iconImage, image_scale=iconScale, geom=iconGeom, geom_scale=iconScale, geom_color=iconColor, scale=tabScale, command=buttonPressedCommand, extraArgs=extraArgs)
        self.pageTabs.insert(pageIndex, pageTab)
        # At the stock X position the frames can overlap horizontally with
        # the arrow. Keep the whole stack above it and leave paper above it.
        scale = self.pageTabFrame.getSz()
        count = len(self.pageTabs)
        gaps = count - 1
        height = self.sidebarTop - self.sidebarBottom
        # A full stack needs slightly shorter targets. Widen them by the
        # inverse amount to retain the clickable area and stock icon size.
        hitHeight = min(tabHeight, (height - gaps * .002) / (2 * count * scale * tabScale))
        hitWidth = tabWidth * tabHeight / hitHeight
        halfTab = hitHeight * scale * tabScale
        pitch = .066
        if gaps:
            pitch = min(pitch, (height - 2 * halfTab) / (gaps * scale))
        halfSpan = gaps * pitch * scale / 2
        midpoint = max(self.sidebarMidpoint + .035, self.sidebarBottom + halfTab + halfSpan)
        self.pageTabFrame.setZ(min(midpoint + halfSpan, self.sidebarTop - halfTab))
        for i, tab in enumerate(self.pageTabs):
            tab['frameSize'] = (-hitWidth, hitWidth, -hitHeight, hitHeight)
            tab.setZ(-pitch * i)
        return

    def getPageTab(self, page):
        return self.pageTabs[self.pages.index(page)] if page in self.pages else None

    def setPage(self, page, enterPage = True):
        if self.currPageIndex is not None:
            self.pages[self.currPageIndex].exit()
        self.currPageIndex = self.pages.index(page)
        self.setPageTabIndex(self.currPageIndex)
        if enterPage:
            self.showPageArrows()
            page.enter()
        from toontown.shtiker import NewsPage
        if not isinstance(page, NewsPage.NewsPage):
            self.pageBeforeNews = page
        return

    def setPageBeforeNews(self, enterPage = True):
        self.setPage(self.pageBeforeNews, enterPage)
        self.accept(ToontownGlobals.StickerBookHotkey, self.__close)
        self.accept(ToontownGlobals.OptionsPageHotkey, self.__close)

    def setPageTabIndex(self, pageTabIndex):
        if self.currPageTabIndex is not None and pageTabIndex != self.currPageTabIndex:
            self.pageTabs[self.currPageTabIndex]['relief'] = DGG.RAISED
        self.currPageTabIndex = pageTabIndex
        self.pageTabs[self.currPageTabIndex]['relief'] = DGG.SUNKEN
        return

    def isOnPage(self, page):
        result = False
        if self.currPageIndex is not None:
            curPage = self.pages[self.currPageIndex]
            if curPage == page:
                result = True
        return result

    def obscureButton(self, obscured):
        self.__obscured = obscured
        self.__setButtonVisibility()

    def isObscured(self):
        return self.__obscured

    def isHudSettingsOpen(self):
        return self.__hudSettingsOpen

    def showButton(self):
        self.__shown = 1
        self.__setButtonVisibility()
        localAvatar.newsButtonMgr.showAppropriateButton()

    def hideButton(self):
        self.__shown = 0
        self.__setButtonVisibility()
        localAvatar.newsButtonMgr.request('Hidden')

    def __setButtonVisibility(self):
        if self.__hudSettingsOpen:
            self.bookOpenButton.hide()
            self.bookCloseButton.hide()
        elif self.__isOpen:
            self.bookOpenButton.hide()
            self.bookCloseButton.show()
        elif self.__shown and not self.__obscured:
            self.bookOpenButton.show()
            self.bookCloseButton.hide()
        else:
            self.bookOpenButton.hide()
            self.bookCloseButton.hide()

        hotspot = getattr(self, 'settingsHotspot', None)
        if self.__hudSettingsOpen or self.__isOpen:
            self.__settingsRevealed = 0
            self.__settingsHovered = 0
            self.__settingsGuard = 0
            self.__cancelSettingsTimers()
            if self.__settingsAnim is not None:
                try:
                    self.__settingsAnim.pause()
                except Exception:
                    pass
                self.__settingsAnim = None
            self.settingsButton.hide()
            self.settingsLabel.hide()
            self.__refreshHotspot()
        elif self.__shown and not self.__obscured:
            # [CUSTOM - anywhere] CHG-57: like TTR, hide the Options remote
            # while the Shticker Book is available; hovering/tapping reveals it.
            self.__updateSettingsGeometry(applyPositions=True)
            if getattr(self, '_ShtikerBook__settingsRevealed', 0):
                self.settingsButton.show()
                self.settingsLabel.show()
            else:
                self.settingsButton.hide()
                self.settingsLabel.hide()
            self.__refreshHotspot()
        else:
            # Book unavailable (battle, elevator, minigame, ...): like TTR's
            # fallback the remote stays available without needing a hover.
            self.__settingsRevealed = 0
            self.__settingsHovered = 0
            self.__settingsGuard = 0
            self.__cancelSettingsTimers()
            self.__updateSettingsGeometry(applyPositions=True)
            self.settingsButton.show()
            self.settingsLabel.show()
            if hotspot is not None:
                hotspot.hide()

    def __getScreenLayout(self):
        try:
            aspect = float(base.getAspectRatio())
        except Exception:
            try:
                aspect = float(base.win.getXSize()) / float(base.win.getYSize())
            except Exception:
                return None
        try:
            bl = getattr(base, 'a2dBottomLeft', None)
            br = getattr(base, 'a2dBottomRight', None)
            tr = getattr(base, 'a2dTopRight', None)
            if bl is None or br is None or tr is None:
                return None
            safeLeft = max(0.0, (bl.getX() + aspect) / 2.0)
            safeRight = max(0.0, (aspect - br.getX()) / 2.0)
            safeBottom = max(0.0, (br.getZ() + 1.0) / 2.0)
            safeTop = max(0.0, (1.0 - tr.getZ()) / 2.0)
            return aspect, safeLeft, safeRight, safeTop, safeBottom
        except Exception:
            return None

    def __getTouchOverlayInsets(self):
        device = getattr(builtins, 'ttaDevice', None)
        measure = getattr(device, 'chatInsets', None)
        if not callable(measure):
            return None
        try:
            values = measure()
            if isinstance(values, str):
                values = tuple(float(v) for v in values.split(','))
            else:
                values = tuple(float(v) for v in values)
        except Exception:
            return None
        if len(values) < 3:
            return None
        right = values[1]
        top = values[2]
        if top <= 1e-9 or right <= 1e-9:
            return None
        return top, right

    def __computeSettingsPlacement(self):
        layout = self.__getScreenLayout()
        overlay = self.__getTouchOverlayInsets()
        if layout is not None and overlay is not None:
            aspect, safeLeft, safeRight, safeTop, safeBottom = layout
            controls = _hudTouchControls(aspect, safeLeft, safeRight, safeTop, safeBottom, overlay[0], overlay[1])
            if controls is not None:
                placement = _findHudSettingsPlacement(aspect, safeLeft, safeRight, safeTop, safeBottom, controls)
                if placement is not None:
                    return placement
        return _HUD_SETTINGS_DEFAULT_PLACEMENT

    def __updateSettingsGeometry(self, applyPositions=True):
        placement = self.__computeSettingsPlacement()
        self.__settingsPlacement = placement
        iconU, iconW, labelU, labelW = placement
        if applyPositions:
            button = getattr(self, 'settingsButton', None)
            label = getattr(self, 'settingsLabel', None)
            if button is not None:
                button.setPos(iconU, 0, iconW)
            if label is not None:
                label.setPos(labelU, 0, labelW)
        self.__updateHotspotGeometry(placement)

    def __updateHotspotGeometry(self, placement=None):
        hotspot = getattr(self, 'settingsHotspot', None)
        if hotspot is None:
            return
        if placement is None:
            placement = getattr(self, '_ShtikerBook__settingsPlacement', None) or _HUD_SETTINGS_DEFAULT_PLACEMENT
        iconU, iconW, labelU, labelW = placement
        icon = (iconU - _HUD_SETTINGS_ICON_HALF, iconW - _HUD_SETTINGS_ICON_HALF,
                iconU + _HUD_SETTINGS_ICON_HALF, iconW + _HUD_SETTINGS_ICON_HALF)
        label = (labelU - _HUD_SETTINGS_LABEL_HALF_W, labelW - _HUD_SETTINGS_LABEL_HALF_H,
                 labelU + _HUD_SETTINGS_LABEL_HALF_W, labelW + _HUD_SETTINGS_LABEL_HALF_H)
        book = _HUD_BOOK_RECT
        pad = 0.02
        # Cover only the hidden remote, never the Shticker Book, so the book
        # stays hoverable/clickable and its click is never swallowed.
        minU = min(icon[0], label[0]) - pad
        maxU = max(icon[2], label[2]) + pad
        minW = max(min(icon[1], label[1]) - pad, book[3])
        maxW = max(icon[3], label[3]) + pad
        centerU = 0.5 * (minU + maxU)
        centerW = 0.5 * (minW + maxW)
        try:
            hotspot['frameSize'] = (minU - centerU, maxU - centerU, minW - centerW, maxW - centerW)
            hotspot.setPos(centerU, 0, centerW)
        except Exception:
            pass

    def __cancelTask(self, attrName):
        task = getattr(self, attrName, None)
        if task is not None:
            tm = getattr(base, 'taskMgr', None)
            if tm is not None:
                try:
                    tm.remove(task)
                except Exception:
                    pass
            setattr(self, attrName, None)

    def __cancelSettingsTimers(self):
        self.__cancelTask('_ShtikerBook__settingsHideTask')
        self.__cancelTask('_ShtikerBook__settingsGuardTask')
        self.__cancelTask('_ShtikerBook__settingsAutoHideTask')

    def __scheduleSettingsHide(self, delay=0.4):
        self.__cancelTask('_ShtikerBook__settingsHideTask')
        tm = getattr(base, 'taskMgr', None)
        if tm is None:
            if not self.__settingsHovered:
                self.__tuckSettingsRemote()
            return
        try:
            self.__settingsHideTask = tm.doMethodLater(delay, self.__settingsHideDone, 'hud-settings-hide')
        except Exception:
            if not self.__settingsHovered:
                self.__tuckSettingsRemote()

    def __settingsHideDone(self, task=None):
        self.__settingsHideTask = None
        if not self.__settingsHovered:
            self.__tuckSettingsRemote()
        return Task.done

    def __scheduleSettingsGuard(self, delay=0.25):
        self.__cancelTask('_ShtikerBook__settingsGuardTask')
        tm = getattr(base, 'taskMgr', None)
        if tm is None:
            self.__settingsGuard = 0
            self.__refreshHotspot()
            return
        try:
            self.__settingsGuardTask = tm.doMethodLater(delay, self.__settingsGuardDone, 'hud-settings-guard')
        except Exception:
            self.__settingsGuard = 0
            self.__refreshHotspot()

    def __settingsGuardDone(self, task=None):
        self.__settingsGuardTask = None
        self.__settingsGuard = 0
        self.__refreshHotspot()
        return Task.done

    def __scheduleSettingsAutoHide(self, delay=3.0):
        self.__cancelTask('_ShtikerBook__settingsAutoHideTask')
        tm = getattr(base, 'taskMgr', None)
        if tm is None:
            return
        try:
            self.__settingsAutoHideTask = tm.doMethodLater(delay, self.__settingsAutoHideDone, 'hud-settings-autohide')
        except Exception:
            pass

    def __settingsAutoHideDone(self, task=None):
        self.__settingsAutoHideTask = None
        if not self.__hudSettingsOpen and not self.__isOpen:
            # The synthetic touch pointer can still be over the hotspot, so do
            # not immediately re-reveal from its stale hover event.
            self.__tuckSettingsRemote(ignoreHover=True)
        return Task.done

    def __refreshHotspot(self):
        hotspot = getattr(self, 'settingsHotspot', None)
        if hotspot is None:
            return
        bookAvailable = bool(self.__shown and not self.__obscured)
        showHotspot = (bookAvailable and not self.__isOpen and not self.__hudSettingsOpen and
                       (self.__settingsGuard or not self.__settingsRevealed))
        if showHotspot:
            self.__updateHotspotGeometry()
            hotspot.show()
        else:
            hotspot.hide()

    def __showSettingsRemote(self, animate=True):
        self.__settingsRevealed = 1
        self.__settingsHovered = 1
        if animate:
            self.__updateSettingsGeometry(applyPositions=False)
            iconU, iconW, labelU, labelW = self.__settingsPlacement or _HUD_SETTINGS_DEFAULT_PLACEMENT
            tm = getattr(base, 'taskMgr', None)
            started = False
            if tm is not None and isinstance(self.settingsButton, NodePath) and isinstance(self.settingsLabel, NodePath):
                try:
                    offset = 0.06
                    self.settingsButton.setPos(iconU, 0, iconW - offset)
                    self.settingsLabel.setPos(labelU, 0, labelW - offset)
                    self.settingsButton.show()
                    self.settingsLabel.show()
                    if self.__settingsAnim is not None:
                        try:
                            self.__settingsAnim.pause()
                        except Exception:
                            pass
                    self.__settingsAnim = Parallel(
                        LerpPosInterval(self.settingsButton, 0.12, Point3(iconU, 0, iconW),
                                        startPos=Point3(iconU, 0, iconW - offset)),
                        LerpPosInterval(self.settingsLabel, 0.12, Point3(labelU, 0, labelW),
                                        startPos=Point3(labelU, 0, labelW - offset)))
                    self.__settingsAnim.start()
                    started = True
                except Exception:
                    started = False
            if not started:
                self.settingsButton.setPos(iconU, 0, iconW)
                self.settingsLabel.setPos(labelU, 0, labelW)
                self.settingsButton.show()
                self.settingsLabel.show()
        else:
            self.__updateSettingsGeometry(applyPositions=True)
            self.settingsButton.show()
            self.settingsLabel.show()
        self.__refreshHotspot()

    def __tuckSettingsRemote(self, ignoreHover=False):
        self.__settingsRevealed = 0
        self.__settingsHovered = 0
        self.__settingsGuard = 0
        self.__settingsIgnoreHover = 1 if ignoreHover else 0
        self.__cancelSettingsTimers()
        if self.__settingsAnim is not None:
            try:
                self.__settingsAnim.pause()
            except Exception:
                pass
            self.__settingsAnim = None
        button = getattr(self, 'settingsButton', None)
        label = getattr(self, 'settingsLabel', None)
        if button is not None:
            button.hide()
        if label is not None:
            label.hide()
        self.__refreshHotspot()

    def __revealSettings(self):
        if not (self.__shown and not self.__obscured) or self.__isOpen or self.__hudSettingsOpen:
            return
        self.__settingsGuard = 1
        self.__showSettingsRemote(animate=True)
        self.__scheduleSettingsGuard(0.25)

    def __settingsPointerEnter(self, who=None, event=None):
        if not (self.__shown and not self.__obscured) or self.__isOpen or self.__hudSettingsOpen:
            return
        if who == 'hotspot' and getattr(self, '_ShtikerBook__settingsIgnoreHover', 0):
            return
        self.__settingsIgnoreHover = 0
        self.__settingsHovered = 1
        self.__cancelTask('_ShtikerBook__settingsHideTask')
        if not self.__settingsRevealed:
            self.__revealSettings()
        self.__refreshHotspot()

    def __settingsPointerLeave(self, who=None, event=None):
        self.__settingsIgnoreHover = 0
        if not (self.__shown and not self.__obscured) or self.__isOpen or self.__hudSettingsOpen:
            return
        if not self.__settingsRevealed:
            return
        self.__settingsHovered = 0
        self.__scheduleSettingsHide(0.4)

    def __settingsHotspotPress(self, event=None):
        if not (self.__shown and not self.__obscured) or self.__isOpen or self.__hudSettingsOpen:
            return
        self.__settingsIgnoreHover = 0
        if not self.__settingsRevealed:
            self.__revealSettings()
        # Touch has no hover-out, so a tap-revealed remote tucks itself away.
        self.__scheduleSettingsAutoHide(3.0)

    def shouldBookButtonBeHidden(self):
        result = False
        if self.__isOpen:
            pass
        elif self.__shown and not self.__obscured:
            pass
        else:
            result = True
        return result

    def openHudSettings(self):
        # [CUSTOM - anywhere] CHG-57: show the Options page as a standalone modal HUD frame
        # directly from any place/state. Do not open the Shticker Book or change the place FSM.
        if self.__hudSettingsOpen:
            return
        optionsPage = getattr(localAvatar, 'optionsPage', None)
        if optionsPage is None:
            return
        self.__hudSettingsOpen = 1
        self.__oldAvatarControlsEnabled = bool(getattr(localAvatar, 'avatarControlsEnabled', False))
        if self.__oldAvatarControlsEnabled:
            localAvatar.disableAvatarControls()
        self.__oldGuiConflict = getattr(localAvatar, 'guiConflict', 0)
        localAvatar.setGuiConflict(1)
        self.__setButtonVisibility()
        optionsPage.reparentTo(self.settingsFrame)
        optionsPage.enter()
        self.settingsFrame.show()
        self.accept('shtiker-page-done', self.__hudSettingsPageDone)
        self.accept(ToontownGlobals.OptionsPageHotkey, self.__closeHudSettings)

    def closeHudSettings(self):
        self.__closeHudSettings()

    def __closeHudSettings(self, restoreAvatar=True):
        if not self.__hudSettingsOpen:
            return
        self.__hudSettingsOpen = 0
        self.ignore('shtiker-page-done')
        self.ignore(ToontownGlobals.OptionsPageHotkey)
        optionsPage = getattr(localAvatar, 'optionsPage', None)
        if optionsPage is not None:
            optionsPage.exit()
            optionsPage.reparentTo(self)
        self.settingsFrame.hide()
        localAvatar.setGuiConflict(self.__oldGuiConflict)
        if restoreAvatar and self.__oldAvatarControlsEnabled and not getattr(localAvatar, 'avatarControlsEnabled', False):
            localAvatar.enableAvatarControls()
        self.__setButtonVisibility()

    def __hudSettingsPageDone(self):
        optionsPage = getattr(localAvatar, 'optionsPage', None)
        status = optionsPage.getDoneStatus() if optionsPage is not None else None
        self.__closeHudSettings()
        if status and status.get('mode') == 'exit':
            self.__exitToontownFromHudSettings()

    def __exitToontownFromHudSettings(self):
        base.cr._userLoggingOut = True
        if getattr(base.cr, 'timeManager', None):
            base.cr.timeManager.setDisconnectReason(ToontownGlobals.DisconnectBookExit)
        base.transitions.fadeScreen(1.0)
        base.cr.gameFSM.request('closeShard')

    def __openOptions(self):
        self.openHudSettings()

    def __open(self):
        if self.__hudSettingsOpen:
            return
        messenger.send('enterStickerBook')
        if not localAvatar.getGardenStarted():
            for tab in self.pageTabs:
                if tab['text'][2] == TTLocalizer.GardenPageTitle:
                    tab.hide()

    def __close(self):
        base.playSfx(self.closeSound)
        self.doneStatus = {'mode': 'close'}
        messenger.send('exitStickerBook')
        messenger.send(self.doneEvent)

    def closeBook(self):
        self.__close()

    def __pageDone(self):
        page = self.pages[self.currPageIndex]
        pageDoneStatus = page.getDoneStatus()
        if pageDoneStatus:
            if pageDoneStatus['mode'] == 'close':
                self.__close()
            else:
                self.doneStatus = pageDoneStatus
                messenger.send(self.doneEvent)

    def __pageChange(self, offset):
        messenger.send('wakeup')
        base.playSfx(self.pageSound)
        self.pages[self.currPageIndex].exit()
        self.currPageIndex = self.currPageIndex + offset
        legacyIndex = self.currPageIndex
        legacyIndex -= sum(page.pageName in (TTLocalizer.GroupsPageTitle, TTLocalizer.DoodlePageTitle)
                           for page in self.pages[:max(0, self.currPageIndex)])

        messenger.send('stickerBookPageChange-' + str(legacyIndex))
        self.currPageIndex = max(self.currPageIndex, 0)
        self.currPageIndex = min(self.currPageIndex, len(self.pages) - 1)
        self.setPageTabIndex(self.currPageIndex)
        self.showPageArrows()
        page = self.pages[self.currPageIndex]
        from toontown.shtiker import NewsPage
        if isinstance(page, NewsPage.NewsPage):
            self.goToNewsPage(page)
        else:
            page.enter()
            self.pageBeforeNews = page

    def showPageArrows(self):
        if self.currPageIndex == len(self.pages) - 1:
            self.prevArrow.show()
            self.nextArrow.hide()
        else:
            self.prevArrow.show()
            self.nextArrow.show()
        self.__checkForNewsPage()
        if self.currPageIndex == 0:
            self.prevArrow.hide()
            self.nextArrow.show()

    def __checkForNewsPage(self):
        from toontown.shtiker import NewsPage
        self.ignore('arrow_left')
        self.ignore('arrow_right')
        if isinstance(self.pages[self.currPageIndex], NewsPage.NewsPage):
            self.ignore('arrow_left')
            self.ignore('arrow_right')
        else:
            self.accept('arrow_right', self.__pageChange, [1])
            self.accept('arrow_left', self.__pageChange, [-1])

    def goToNewsPage(self, page):
        messenger.send('wakeup')
        base.playSfx(self.pageSound)
        localAvatar.newsButtonMgr.setGoingToNewsPageFromStickerBook(True)
        localAvatar.newsButtonMgr.showAppropriateButton()
        self.setPage(page)
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: SHTICKERBOOK: Browse tabs %s' % page.pageName)
        self.ignore(ToontownGlobals.StickerBookHotkey)
        self.ignore(ToontownGlobals.OptionsPageHotkey)
        localAvatar.newsButtonMgr.acceptEscapeKeyPress()

    def disableBookCloseButton(self):
        if self.bookCloseButton:
            self.bookCloseButton['command'] = None
        return

    def enableBookCloseButton(self):
        if self.bookCloseButton:
            self.bookCloseButton['command'] = self.__close

    def disableAllPageTabs(self):
        for button in self.pageTabs:
            button['state'] = DGG.DISABLED

    def enableAllPageTabs(self):
        for button in self.pageTabs:
            button['state'] = DGG.NORMAL
