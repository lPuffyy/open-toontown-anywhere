"""Renders every landmark building model of the towns into a contact sheet (offscreen), to choose looks for Acorn Lane.

  python render_landmarks.py <extracted packs folder> <output folder>"""
import os
import sys

from panda3d.core import (loadPrcFileData, VirtualFileSystem, Filename, getModelPath, NodePath, AmbientLight, DirectionalLight, Vec4,
                          Point3, PNMImage, Texture)

PACKS, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
loadPrcFileData('', 'window-type offscreen\nwin-size 320 320\naudio-library-name null\nload-display p3tinydisplay\nnotify-level warning')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from direct.showbase.ShowBase import ShowBase
base = ShowBase()
vfs = VirtualFileSystem.getGlobalPtr()
vfs.mount(Filename.fromOsSpecific(os.path.abspath(PACKS)), Filename('/pk'), VirtualFileSystem.MFReadOnly)
getModelPath().prependDirectory(Filename('/pk'))
loadPrcFileData('', 'dna-path /pk')
from otpy import install
install.install()
from panda3d.toontown import loadDNAFile, DNAStorage

store = DNAStorage()
for s in ['phase_4/dna/storage.dna', 'phase_5/dna/storage_town.dna', 'phase_4/dna/storage_TT.dna', 'phase_5/dna/storage_TT_town.dna',
          'phase_6/dna/storage_DD.dna', 'phase_6/dna/storage_MM.dna', 'phase_8/dna/storage_BR.dna', 'phase_8/dna/storage_DL.dna',
          'phase_8/dna/storage_DG.dna']:
    loadDNAFile(store, '/pk/' + s)

codes = []
for s in ['phase_4/dna/storage_TT.dna', 'phase_5/dna/storage_TT_town.dna', 'phase_6/dna/storage_DD.dna', 'phase_6/dna/storage_MM.dna',
          'phase_8/dna/storage_BR.dna', 'phase_8/dna/storage_DL.dna', 'phase_8/dna/storage_DG.dna']:
    import re
    for c in re.findall(r'"(toon_landmark_[A-Za-z0-9_]*)"', open(os.path.join(PACKS, s)).read()):
        if c not in codes and not any(k in c for k in ('shop', 'bank', 'library', 'mercantile', 'school', 'toonhall', 'raised')):
            codes.append(c)

render.setShaderOff() if False else None
al = AmbientLight('a'); al.setColor(Vec4(0.6, 0.6, 0.6, 1)); render.setLight(render.attachNewNode(al))
dl = DirectionalLight('d'); dl.setColor(Vec4(0.7, 0.7, 0.65, 1)); dn = render.attachNewNode(dl); dn.setHpr(-30, -40, 0); render.setLight(dn)
base.setBackgroundColor(0.55, 0.75, 0.95)
base.disableMouse()
base.camLens.setFov(40)

for code in codes:
    np = store.findNode(code)
    if np.isEmpty():
        print('missing', code)
        continue
    m = np.copyTo(render)
    mn, mx = m.getTightBounds()
    size = mx - mn
    c = (mn + mx) * 0.5
    d = max(size.x, size.y, size.z) * 2.1
    base.camera.setPos(c.x + d * 0.45, c.y - d * 0.9, c.z + size.z * 0.15)
    base.camera.lookAt(c)
    base.graphicsEngine.renderFrame()
    base.graphicsEngine.renderFrame()
    img = PNMImage()
    base.win.getScreenshot(img)
    img.write(Filename.fromOsSpecific(os.path.join(OUT, code.replace('toon_landmark_', '') + '.png')))
    print(code, 'size %.1f x %.1f x %.1f' % (size.x, size.y, size.z))
    m.removeNode()
