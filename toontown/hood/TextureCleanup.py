from panda3d.core import ConfigVariableDouble, ModelPool, RenderState, TexturePool, TransformState


def releaseUnusedTextures():
    """Let go of the textures of areas that are gone.

    Panda keeps render states for reuse, and each one holds on to its textures. It drops unused states a few at a time,
    a share of them per frame, so the clean-up done while an area unloads leaves most of its textures behind, and they
    would stay in memory next to the new area's. Drop all unused states first."""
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
