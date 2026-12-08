"""Prints the footprint of every road/sidewalk piece in the generic and DG town storages (python measure_pieces.py <packs folder>)."""
import os
import re
import sys

from panda3d.core import loadPrcFileData, VirtualFileSystem, Filename, getModelPath

PACKS = sys.argv[1]
loadPrcFileData('', 'window-type none\naudio-library-name null\nnotify-level error')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from direct.showbase.ShowBase import ShowBase
base = ShowBase(windowType='none')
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
names = set()
for s in ['phase_4/dna/storage.dna', 'phase_5/dna/storage_town.dna', 'phase_8/dna/storage_DG_town.dna', 'phase_8/dna/storage_DG.dna']:
    names.update(re.findall(r'store_node \[ "street" "([A-Za-z0-9_]+)"', open(os.path.join(PACKS, s)).read()))
for n in sorted(names):
    np = store.findNode(n)
    if np.isEmpty():
        print(n, 'EMPTY')
        continue
    mn, mx = np.getTightBounds()
    print('%-42s x %7.1f..%7.1f  y %7.1f..%7.1f' % (n, mn.x, mx.x, mn.y, mx.y))
