"""Headless check: load a street's DNA the way the client does (storage files, then the street) and count what it builds.

  python test_street_load.py <folder with the pack zips> [dna folder overriding the packs]"""
import os
import sys

from panda3d.core import loadPrcFileData, VirtualFileSystem, Filename, getModelPath, DSearchPath, ConfigVariableSearchPath

PACKS = sys.argv[1]
loadPrcFileData('', 'window-type none\naudio-library-name null\nload-display p3tinydisplay\nnotify-level warning')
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

def count(node, depth=0, out=None):
    out = {} if out is None else out
    n = node.getName().split(':')[0]
    out[n] = out.get(n, 0) + 1
    for c in node.getChildren():
        count(c, depth + 1, out)
    return out

def run(label, storages, dnafile):
    store = DNAStorage()
    for s in storages:
        loadDNAFile(store, '/pk/' + s)
    node = loadDNAFile(store, '/pk/' + dnafile)
    from panda3d.core import NodePath
    np = NodePath(node) if node is not None else None
    if np is None or np.isEmpty():
        print(label, 'NO GEOMETRY')
        return
    tot = count(np.node() if hasattr(np, 'node') else node)
    streets = np.findAllMatches('**/street*').getNumPaths()
    blds = np.findAllMatches('**/tb*').getNumPaths()
    print(label, 'nodes', sum(tot.values()), 'street*', streets, 'tb*', blds, 'bounds', np.getTightBounds() if False else '')

run('oak 5300 ', ['phase_4/dna/storage.dna', 'phase_5/dna/storage_town.dna', 'phase_8/dna/storage_DG.dna', 'phase_8/dna/storage_DG_town.dna'], 'phase_8/dna/daisys_garden_5300.dna')
run('acorn 6100', ['phase_4/dna/storage.dna', 'phase_6/dna/storage_OZ.dna', 'phase_5/dna/storage_town.dna', 'phase_6/dna/storage_OZ_town.dna'], 'phase_6/dna/outdoor_zone_6100.dna')
