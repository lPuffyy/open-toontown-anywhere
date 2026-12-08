"""Dev server: swap in the street DNA (run on the Zima host): python3 deploy_street.py <street dna file>"""
import json
import os
import shutil
import sys
import zipfile

NEW = sys.argv[1]
ROOT = '/DATA/AppData/ot-test/web/root'
P = ROOT + '/_packs/phase_6.zip'
J = ROOT + '/packs.json'
N = 'phase_6/dna/outdoor_zone_6100.dna'
shutil.copy2(P, P + '.before-boxes')
shutil.copy2(J, J + '.before-boxes')
src = zipfile.ZipFile(P + '.before-boxes')
with zipfile.ZipFile(P + '.new', 'w') as out:
    for i in src.infolist():
        out.writestr(i, open(NEW, 'rb').read() if i.filename == N else src.read(i.filename), i.compress_type)
src.close()
assert zipfile.ZipFile(P + '.new').testzip() is None
os.replace(P + '.new', P)
packs = json.load(open(J))
for e in packs:
    if e[0] == 'phase_6':
        e[1] = os.path.getsize(P)
        print(e)
json.dump(packs, open(J + '.new', 'w'))
os.replace(J + '.new', J)
