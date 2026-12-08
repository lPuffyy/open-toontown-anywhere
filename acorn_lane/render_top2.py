"""Renders pictures of the generated street offscreen: python render_street.py <packs folder> <out folder> [dna folder with new files]"""
import os
import sys

from panda3d.core import (loadPrcFileData, VirtualFileSystem, Filename, getModelPath, AmbientLight, DirectionalLight, Vec4, PNMImage, Point3)

PACKS, OUT = sys.argv[1], sys.argv[2]
OVER = sys.argv[3] if len(sys.argv) > 3 else None
os.makedirs(OUT, exist_ok=True)
loadPrcFileData('', 'window-type offscreen\nwin-size 960 540\naudio-library-name null\nload-display p3tinydisplay\nnotify-level warning')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from direct.showbase.ShowBase import ShowBase
base = ShowBase()
vfs = VirtualFileSystem.getGlobalPtr()
vfs.mount(Filename.fromOsSpecific(os.path.abspath(PACKS)), Filename('/pk'), VirtualFileSystem.MFReadOnly)
if OVER:
    vfs.mount(Filename.fromOsSpecific(os.path.abspath(OVER)), Filename('/pk'), VirtualFileSystem.MFReadOnly)   # (earlier mounts win: the override is mounted second, so copy over instead)
getModelPath().prependDirectory(Filename('/pk'))
loadPrcFileData('', 'dna-path /pk')
from otpy import install
install.install()
from panda3d.toontown import loadDNAFile, DNAStorage

store = DNAStorage()
for s in ['phase_4/dna/storage.dna', 'phase_6/dna/storage_OZ.dna', 'phase_5/dna/storage_town.dna', 'phase_6/dna/storage_OZ_town.dna']:
    loadDNAFile(store, '/pk/' + s)
node = loadDNAFile(store, '/pk/phase_6/dna/outdoor_zone_6100.dna')
from panda3d.core import NodePath
geom = render.attachNewNode(node)
al = AmbientLight('a'); al.setColor(Vec4(0.65, 0.65, 0.65, 1)); render.setLight(render.attachNewNode(al))
dl = DirectionalLight('d'); dl.setColor(Vec4(0.7, 0.7, 0.65, 1)); dn = render.attachNewNode(dl); dn.setHpr(-30, -45, 0); render.setLight(dn)
base.setBackgroundColor(0.55, 0.75, 0.95)
base.disableMouse()
base.camLens.setFov(60)
base.camLens.setNearFar(1, 5000)


def shot(name, pos, look):
    base.camera.setPos(*pos)
    base.camera.lookAt(Point3(*look))
    base.graphicsEngine.renderFrame()
    base.graphicsEngine.renderFrame()
    img = PNMImage()
    base.win.getScreenshot(img)
    img.write(Filename.fromOsSpecific(os.path.join(OUT, name + '.png')))
    print('wrote', name)


from panda3d.core import OrthographicLens
lens = OrthographicLens()
base.cam.node().setLens(lens)


def top(name, cx, cy, size):
    lens.setFilmSize(size * 16 / 9.0, size)
    base.camera.setPos(cx, cy, 400)
    base.camera.setHpr(0, -90, 0)
    base.graphicsEngine.renderFrame()
    base.graphicsEngine.renderFrame()
    img = PNMImage()
    base.win.getScreenshot(img)
    img.write(Filename.fromOsSpecific(os.path.join(OUT, name + '.png')))
    print('wrote', name)


top('new_overview', 0, 0, 560)
top('new_west', -130, 0, 240)
top('new_cross', 40, 20, 240)
