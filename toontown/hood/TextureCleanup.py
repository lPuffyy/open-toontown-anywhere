import gc
import traceback

from direct.directnotify.DirectNotifyGlobal import directNotify
from panda3d.core import ConfigVariableDouble, ModelPool, RenderState, TexturePool, TransformState

notify = directNotify.newCategory('TextureCleanup')


def releaseUnusedTextures():
    """Let go of the textures of areas that are gone.

    Panda keeps render states for reuse, and each one holds on to its textures. It drops unused states a few at a time,
    a share of them per frame, so the clean-up done while an area unloads leaves most of its textures behind, and they
    would stay in memory next to the new area's. Drop all unused states first.

    Before that, have Python collect its own garbage. Objects that point at each other (the trolley and its sounds, for one)
    hold on to the whole area they were in until a full collection, and the web client is tuned to hardly ever run one.
    Then draw a frame: the engine holds on to what it drew last, which was the old area.

    This runs while the next area loads, where an error would leave the screen grey, so a failure is only logged."""
    try:
        gc.collect()
        base.graphicsEngine.renderFrame()
        rate = ConfigVariableDouble('garbage-collect-states-rate', 1.0)
        before = rate.getValue()
        rate.setValue(1.0)
        try:
            for i in range(10):          # a state can be held by another one, which goes first
                if not RenderState.garbageCollect() + TransformState.garbageCollect():
                    break
        finally:
            rate.setValue(before)
        ModelPool.garbageCollect()
        return TexturePool.garbageCollect()
    except Exception:
        notify.warning('releaseUnusedTextures failed:\n%s' % traceback.format_exc())
        return 0
