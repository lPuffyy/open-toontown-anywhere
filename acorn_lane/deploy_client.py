"""Puts Acorn Lane into the dev server's client packs (run on the Zima host, as the user that owns the files).

  python3 deploy_client.py <web root> <folder with the new DNA files and the new .py files>

The code pack holds web-patched copies of the game's files, so the existing ones are patched with the same small edits as the repo
(not replaced); the two new loader files are added; the three DNA files go into the phase_6 pack."""
import json
import os
import shutil
import sys
import zipfile

ROOT, NEW = sys.argv[1], sys.argv[2]
PACKS = os.path.join(ROOT, '_packs')
LIST = os.path.join(ROOT, 'packs.json')

EDITS = {
    'toontown/toonbase/ToontownGlobals.py': ([
        ("OakStreet = 5300\n", "OakStreet = 5300\nAcornLane = 6100\n"),
        (" GardenGrove: (ElmStreet, MapleStreet, OakStreet),\n", " GardenGrove: (ElmStreet, MapleStreet, OakStreet),\n OutdoorZone: (AcornLane,),\n")], None),
    'toontown/toonbase/TTLocalizerEnglish.py': ([
        (" 5300: ('to', 'on', 'Oak Street'),\n", " 5300: ('to', 'on', 'Oak Street'),\n 6000: ('to the', 'in the', 'Playground'),\n 6100: ('to', 'on', 'Acorn Lane'),\n")],
        "\n# Acorn Lane (6100) borrows Oak Street's shops: the interiors 58xx become 66xx\nfor _zone in [z for z in list(zone2TitleDict) if 5800 <= z < 5900]:\n    zone2TitleDict[_zone + 800] = zone2TitleDict[_zone]\n"),
    'toontown/toon/NPCToons.py': ([("del lnames\n", open(os.path.join(NEW, 'npc_block.txt')).read())], None),
    'toontown/suit/SuitPlannerBase.py': ([
        ("     [9100,\n      1,\n      5,\n", "     [6100,\n      1,\n      5,\n      0,\n      99,\n      100,\n      4,\n      (1,\n       5,\n       10,\n       40,\n       60,\n       80),\n      (25,\n       25,\n       25,\n       25),\n      (3,\n       4,\n       5,\n       6),\n      []],\n     [9100,\n      1,\n      5,\n")], None),
    'toontown/hood/OZHood.py': ([
        ("from toontown.safezone import OZSafeZoneLoader\n", "from toontown.safezone import OZSafeZoneLoader\nfrom toontown.town import OZTownLoader\n"),
        ("        self.safeZoneLoaderClass = OZSafeZoneLoader.OZSafeZoneLoader\n", "        self.safeZoneLoaderClass = OZSafeZoneLoader.OZSafeZoneLoader\n        self.townLoaderClass = OZTownLoader.OZTownLoader\n")], None),
}
ADD = {'toontown/town/OZTownLoader.py': 'OZTownLoader.py', 'toontown/town/OZStreet.py': 'OZStreet.py'}
DNA = {'phase_6/dna/outdoor_zone_6100.dna': 'outdoor_zone_6100.dna', 'phase_6/dna/storage_OZ_town.dna': 'storage_OZ_town.dna',
       'phase_6/dna/outdoor_zone_sz.dna': 'outdoor_zone_sz.dna'}


def rewrite(pack, change):
    path = os.path.join(PACKS, pack + '.zip')
    shutil.copy2(path, path + '.before-acornlane')
    src = zipfile.ZipFile(path + '.before-acornlane')
    seen = set()
    with zipfile.ZipFile(path + '.new', 'w') as out:
        for info in src.infolist():
            data = change(info.filename, src.read(info.filename), seen)
            out.writestr(info, data, info.compress_type)
        change(None, None, seen, out)
    src.close()
    assert zipfile.ZipFile(path + '.new').testzip() is None
    os.replace(path + '.new', path)
    return os.path.getsize(path)


def code_change(name, data, seen, out=None):
    if name is None:                                     # end: add the new files
        for rel, f in ADD.items():
            out.writestr('_code/' + rel, open(os.path.join(NEW, f), 'rb').read())
            seen.add(rel)
        return
    rel = name[len('_code/'):] if name.startswith('_code/') else None
    if rel in EDITS:
        pairs, tail = EDITS[rel]
        crlf = b'\r\n' in data
        text = data.decode().replace('\r\n', '\n')
        for old, new in pairs:
            assert text.count(old) == 1, (rel, old[:50], text.count(old))
            text = text.replace(old, new)
        if tail:
            text = text.rstrip('\n') + '\n' + tail
        if crlf:
            text = text.replace('\n', '\r\n')
        seen.add(rel)
        return text.encode()
    return data


def dna_change(name, data, seen, out=None):
    if name is None:
        for n, f in DNA.items():
            if n not in seen:
                out.writestr(n, open(os.path.join(NEW, f), 'rb').read())
        return
    if name in DNA:
        seen.add(name)
        return open(os.path.join(NEW, DNA[name]), 'rb').read()
    return data


sizes = {'_code': rewrite('_code', code_change), 'phase_6': rewrite('phase_6', dna_change)}
shutil.copy2(LIST, LIST + '.before-acornlane')
packs = json.load(open(LIST))
for entry in packs:
    if entry[0] in sizes:
        entry[1] = sizes[entry[0]]
json.dump(packs, open(LIST + '.new', 'w'))
os.replace(LIST + '.new', LIST)
print('done', sizes)
