"""Dev server: make the client's Cog-path loader look in phase 6 for Acorn Acres' street DNA (run on the Zima host)."""
import json
import os
import shutil
import zipfile

P = "/DATA/AppData/ot-test/web/root/_packs/_code.zip"
J = "/DATA/AppData/ot-test/web/root/packs.json"
N = "_code/toontown/battle/BattlePlace.py"
OLD = b"            phase = ToontownGlobals.streetPhaseMap[hoodId]\n            if hoodId == zoneId:\n"
NEW = (b"            phase = ToontownGlobals.streetPhaseMap[hoodId]\n            if 'outdoor_zone' in hood or 'golf_zone' in hood:\n"
       b"                phase = '6'\n            if hoodId == zoneId:\n")
shutil.copy2(P, P + ".before-bpfix")
src = zipfile.ZipFile(P + ".before-bpfix")
done = False
with zipfile.ZipFile(P + ".new", "w") as out:
    for i in src.infolist():
        d = src.read(i.filename)
        if i.filename == N:
            crlf = b"\r\n" in d
            d = d.replace(b"\r\n", b"\n")
            assert d.count(OLD) == 1
            d = d.replace(OLD, NEW)
            if crlf:
                d = d.replace(b"\n", b"\r\n")
            done = True
        out.writestr(i, d, i.compress_type)
src.close()
assert done
os.replace(P + ".new", P)
packs = json.load(open(J))
for e in packs:
    if e[0] == "_code":
        e[1] = os.path.getsize(P)
        print(e)
json.dump(packs, open(J + ".new", "w"))
os.replace(J + ".new", J)
