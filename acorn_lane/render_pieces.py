"""Top-down pictures of street pieces: python render_pieces.py <packs folder> <out folder> name1 name2 ..."""
import os
import sys

from panda3d.core import (loadPrcFileData, VirtualFileSystem, Filename, getModelPath, AmbientLight, Vec4, PNMImage, Point3, OrthographicLens)

PACKS, OUT = sys.argv[1], sys.argv[2]
NAMES = sys.argv[3:]
os.makedirs(OUT, exist_ok=True)
loadPrcFileData('', 'window-type offscreen\nwin-size 400 400\naudio-library-name null\nload-display p3tinydisplay\nnotify-level error')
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
for s in ['phase_4/dna/storage.dna', 'phase_5/dna/storage_town.dna', 'phase_8/dna/storage_DG.dna', 'phase_8/dna/storage_DG_town.dna']:
    loadDNAFile(store, '/pk/' + s)
al = AmbientLight('a'); al.setColor(Vec4(1, 1, 1, 1)); render.setLight(render.attachNewNode(al))
base.setBackgroundColor(1, 1, 1)
base.disableMouse()
lens = OrthographicLens()
lens.setFilmSize(120, 120)
base.cam.node().setLens(lens)
for n in NAMES:
    np = store.findNode(n)
    if np.isEmpty():
        print('missing', n)
        continue
    m = np.copyTo(render)
    base.camera.setPos(20, 20, 300)
    base.camera.setHpr(0, -90, 0)
    base.graphicsEngine.renderFrame()
    base.graphicsEngine.renderFrame()
    img = PNMImage()
    base.win.getScreenshot(img)
    img.write(Filename.fromOsSpecific(os.path.join(OUT, n + '.png')))
    m.removeNode()
    print('wrote', n)
