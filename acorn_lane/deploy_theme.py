"""Dev server: the shops' new models, signs and names (run on the Zima host): python3 deploy_theme.py <folder with the new files>"""
import json
import os
import shutil
import sys
import zipfile

NEW = sys.argv[1]
ROOT = '/DATA/AppData/ot-test/web/root'
J = ROOT + '/packs.json'
TAG = '.before-acorntheme'
titles = open(os.path.join(NEW, 'titles_block.txt')).read()
DNA = {'phase_6/dna/outdoor_zone_6100.dna': 'outdoor_zone_6100.dna', 'phase_6/dna/storage_OZ_town.dna': 'storage_OZ_town.dna'}


def rewrite(pack, change):
    path = ROOT + '/_packs/' + pack + '.zip'
    shutil.copy2(path, path + TAG)
    src = zipfile.ZipFile(path + TAG)
    seen = set()
    with zipfile.ZipFile(path + '.new', 'w') as out:
        for i in src.infolist():
            out.writestr(i, change(i.filename, src.read(i.filename), seen), i.compress_type)
    src.close()
    assert seen, pack
    assert zipfile.ZipFile(path + '.new').testzip() is None
    os.replace(path + '.new', path)
    return os.path.getsize(path)


def code(name, data, seen):
    if name == '_code/toontown/toonbase/TTLocalizerEnglish.py':
        crlf = b'\r\n' in data
        text = data.decode().replace('\r\n', '\n')
        assert 'ACORN_LANE_SHOPS' not in text
        text = text.rstrip('\n') + '\n' + titles
        seen.add(name)
        return text.replace('\n', '\r\n').encode() if crlf else text.encode()
    return data


def dna(name, data, seen):
    if name in DNA:
        seen.add(name)
        return open(os.path.join(NEW, DNA[name]), 'rb').read()
    return data


sizes = {'_code': rewrite('_code', code), 'phase_6': rewrite('phase_6', dna)}
shutil.copy2(J, J + TAG)
packs = json.load(open(J))
for e in packs:
    if e[0] in sizes:
        e[1] = sizes[e[0]]
json.dump(packs, open(J + '.new', 'w'))
os.replace(J + '.new', J)
print('done', sizes)
