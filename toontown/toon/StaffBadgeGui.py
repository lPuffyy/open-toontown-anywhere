from panda3d.core import Point3, TextNode
from direct.gui.DirectGui import DGG, DirectFrame, DirectLabel
from direct.interval.IntervalGlobal import LerpHprInterval

from toontown.toonbase import ToontownGlobals


def createStaffBadge(parent, gmType, pos=(0, 0, 0), scale=1.0, showIcon=True):
    """Build a compact staff role badge using existing Toontown GUI assets.

    Uses Toontown's built-in rounded panel (``DGG.getDefaultDialogGeom()``,
    ``phase_3/models/gui/dialog_box_gui``) with ``GlobalDialogColor``, the
    existing Disney GM icon model, and dark Toontown ink text. Returns the
    DirectFrame node (with a ``_spinInterval`` attribute when animated) or
    ``None`` if ``gmType`` is not a valid 0-based GM index.
    """
    info = ToontownGlobals.getGMProfileInfo(gmType)
    if info is None:
        return None
    modelName, searchString, label, textColor = info

    panelGeom = DGG.getDefaultDialogGeom()
    if panelGeom is None:
        panelGeom = loader.loadModel('phase_3/models/gui/dialog_box_gui', okMissing=True)

    badge = DirectFrame(
        parent=parent,
        relief=None,
        image=panelGeom,
        image_color=ToontownGlobals.GlobalDialogColor,
        image_scale=(0.40, 1.0, 0.085),
        pos=pos,
        scale=scale,
    )
    badge._spinInterval = None
    badge._iconRoot = None

    labelX = 0.0
    labelAlign = TextNode.ACenter
    if showIcon:
        icons = loader.loadModel(modelName, okMissing=True)
        if icons:
            found = icons.find(searchString)
            if not found.isEmpty():
                holder = badge.attachNewNode('staffBadgeIcon')
                holder.setPos(-0.145, 0, 0.0)
                found.reparentTo(holder)
                found.setTransparency(1)
                found.setDepthTest(True)
                found.setDepthWrite(True)
                bounds = found.getTightBounds()
                if bounds is not None:
                    minPt, maxPt = bounds
                    size = maxPt - minPt
                    maxDim = max(size.getX(), size.getY(), size.getZ(), 1e-4)
                    fitScale = 0.058 / maxDim
                    center = (minPt + maxPt) * 0.5
                    found.setScale(fitScale)
                    found.setPos(-center.getX() * fitScale, -center.getY() * fitScale, -center.getZ() * fitScale)
                badge._iconRoot = holder
                badge._spinInterval = LerpHprInterval(holder, 4.0, Point3(0, 0, 0), Point3(-360, 0, 0))
                badge._spinInterval.loop()
                labelX = 0.025
                labelAlign = TextNode.ACenter
            icons.removeNode()

    DirectLabel(
        parent=badge,
        relief=None,
        text=label,
        text_font=ToontownGlobals.getInterfaceFont(),
        text_fg=textColor,
        text_scale=0.033,
        text_pos=(labelX, -0.010),
        text_align=labelAlign,
        textMayChange=0,
    )
    return badge


def destroyStaffBadge(badge):
    """Stop any running spin interval and destroy a badge created by createStaffBadge."""
    if badge is None:
        return
    interval = getattr(badge, '_spinInterval', None)
    if interval is not None:
        interval.finish()
        badge._spinInterval = None
    iconRoot = getattr(badge, '_iconRoot', None)
    if iconRoot is not None:
        if not iconRoot.isEmpty():
            iconRoot.removeNode()
        badge._iconRoot = None
    badge.destroy()
