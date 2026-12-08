"""Dev server: timing notes in the client code pack (run on the Zima host)."""
import json
import os
import shutil
import zipfile

P = "/DATA/AppData/ot-test/web/root/_packs/_code.zip"
J = "/DATA/AppData/ot-test/web/root/packs.json"
SP = "_code/toontown/suit/SuitPlannerBase.py"
A1 = ("        self.dnaStore = DNAStorage()\n        dnaFileName = self.genDNAFileName()\n        try:\n            simbase.air.loadDNAFileAI(self.dnaStore, dnaFileName)\n"
      "        except:\n            loader.loadDNAFileAI(self.dnaStore, dnaFileName)\n\n        self.initDNAInfo()\n        return None\n")
B1 = ("        self.dnaStore = DNAStorage()\n        dnaFileName = self.genDNAFileName()\n        _dbg('suit planner: loading %s' % dnaFileName)\n        try:\n"
      "            simbase.air.loadDNAFileAI(self.dnaStore, dnaFileName)\n        except:\n            loader.loadDNAFileAI(self.dnaStore, dnaFileName)\n\n"
      "        _dbg('suit planner: loaded %s, reading its paths' % dnaFileName)\n        self.initDNAInfo()\n        _dbg('suit planner: ready')\n        return None\n")
HELPER = ("\n\ndef _dbg(msg):\n    try:\n        import platform\n        import time\n        platform.window.console.error('acorn: %.1f %s' % (time.time() % 1000, msg))\n"
          "    except Exception:\n        pass\n\n")
NEW = {"_code/toontown/town/OZTownLoader.py": open("/tmp/acorn/OZTownLoader.py", "rb").read(), "_code/toontown/town/OZStreet.py": open("/tmp/acorn/OZStreet.py", "rb").read()}
shutil.copy2(P, P + ".before-dbg")
src = zipfile.ZipFile(P + ".before-dbg")
done = False
with zipfile.ZipFile(P + ".new", "w") as out:
    for i in src.infolist():
        d = NEW.get(i.filename)
        if d is None:
            d = src.read(i.filename)
        if i.filename == SP:
            crlf = b"\r\n" in d
            t = d.decode().replace("\r\n", "\n")
            assert t.count(A1) == 1 and "_dbg(" not in t
            t = t.replace(A1, B1)
            k = t.index("\nclass SuitPlannerBase")
            t = t[:k] + HELPER + t[k:]
            d = (t.replace("\n", "\r\n") if crlf else t).encode()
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
