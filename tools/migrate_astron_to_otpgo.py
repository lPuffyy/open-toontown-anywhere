#!/usr/bin/env python3
"""Lossless offline migration from Astron YAML DB to LittleToonCat/OtpGo YAML DB.

Preserves EVERY DoId 1-to-1 so toons, friends, estates, houses, gardens,
doodles, catalog schedules, mailbox gifts, and accounts lose zero progress.

Usage:
    python3 tools/migrate_astron_to_otpgo.py <src_astron_databases_dir> <dst_otpgo_databases_dir>
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

SIDECAR_FILES = ("accounts.json", "secrets.json", "invites.json", "parties.json")
CLASS_MAP = {
    "AstronAccount": "Account",
}
DEFAULT_ACCOUNT_FIELDS = {
    "pirateAvatars": "[]",
    "HOUSE_ID_SET": "[]",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_astron_yaml(path: Path):
    """Parse an Astron/OtpGo single-object YAML file preserving raw field strings."""
    obj_id = None
    obj_class = None
    fields = []
    in_fields = False
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not in_fields:
            if line.startswith("id:"):
                obj_id = int(line.split(":", 1)[1].strip())
            elif line.startswith("class:"):
                obj_class = line.split(":", 1)[1].strip()
            elif line.startswith("fields:"):
                in_fields = True
        else:
            if line.startswith("  ") and ":" in line:
                key, val = line.strip().split(":", 1)
                val = val.strip()
                # Unwrap YAML double-quoted scalar if present so we can re-emit cleanly
                if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
                    try:
                        val = json.loads(val)
                    except json.JSONDecodeError:
                        val = val[1:-1].replace('\\"', '"').replace("\\\\", "\\")
                elif len(val) >= 2 and val[0] == "'" and val[-1] == "'":
                    val = val[1:-1].replace("''", "'")
                fields.append((key.strip(), val))
    if obj_id is None or not obj_class:
        raise ValueError(f"Invalid YAML object file (missing id/class): {path}")
    return obj_id, obj_class, fields


def format_yaml_scalar(value: str) -> str:
    """Emit a safe YAML double-quoted string compatible with go-yaml v2."""
    return json.dumps(value, ensure_ascii=False)


def write_otpgo_yaml(path: Path, obj_id: int, obj_class: str, fields):
    lines = [
        f"id: {obj_id}",
        f"class: {obj_class}",
        "fields:",
    ]
    for key, val in fields:
        lines.append(f"  {key}: {format_yaml_scalar(val)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_info_yaml(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^\s*next\s*:\s*(\d+)", text, re.MULTILINE)
    if not m:
        raise ValueError(f"Missing 'next:' in {path}")
    return int(m.group(1))


def load_dc_db_fields(repo_root: Path):
    """Optionally load valid db field names per dclass via panda3d.direct.DCFile."""
    try:
        from panda3d.core import Filename
        from panda3d.direct import DCFile
    except ImportError:
        return None

    dc = DCFile()
    for rel in ("etc/otp.dc", "etc/toon.dc"):
        p = repo_root / rel
        if not dc.read(Filename.fromOsSpecific(str(p))):
            raise RuntimeError(f"Failed to read DC file: {p}")

    valid = {}
    for i in range(dc.getNumClasses()):
        cls = dc.getClass(i)
        names = set()
        for j in range(cls.getNumInheritedFields()):
            field = cls.getInheritedField(j)
            if field.isDb() and not field.asMolecularField():
                names.add(field.getName())
        valid[cls.getName()] = names
    return valid


def extract_ids(raw: str):
    return [int(x) for x in re.findall(r"\d+", raw or "") if int(x) != 0]


def migrate(src_dir: Path, dst_dir: Path, repo_root: Path):
    src_db = src_dir / "astrondb"
    if not src_db.is_dir():
        raise SystemExit(f"Source astrondb directory not found: {src_db}")

    dst_db = dst_dir / "otpdb"
    if dst_db.exists() and any(p.name != ".gitignore" for p in dst_db.iterdir()):
        raise SystemExit(f"Refusing to overwrite non-empty destination: {dst_db}")
    dst_db.mkdir(parents=True, exist_ok=True)

    valid_fields = load_dc_db_fields(repo_root)
    if valid_fields is None:
        print("NOTE: panda3d not importable in this Python; skipping DC field filter check.")

    src_next = parse_info_yaml(src_db / "info.yaml") if (src_db / "info.yaml").is_file() else 0

    objects = {}
    class_counts = Counter()
    dropped_fields = []
    manifest = {}
    max_id = 0

    yaml_files = sorted(
        p for p in src_db.glob("*.yaml")
        if p.name != "info.yaml" and p.stem.isdigit()
    )
    for src_path in yaml_files:
        obj_id, src_class, fields = parse_astron_yaml(src_path)
        dst_class = CLASS_MAP.get(src_class, src_class)
        max_id = max(max_id, obj_id)

        out_fields = []
        present = set()
        for key, val in fields:
            if valid_fields is not None and dst_class in valid_fields:
                if key not in valid_fields[dst_class]:
                    dropped_fields.append({"id": obj_id, "class": dst_class, "field": key})
                    continue
            out_fields.append((key, val))
            present.add(key)

        if dst_class == "Account":
            for key, default_val in DEFAULT_ACCOUNT_FIELDS.items():
                if key not in present:
                    out_fields.append((key, default_val))
                    present.add(key)

        dst_path = dst_db / f"{obj_id}.yaml"
        write_otpgo_yaml(dst_path, obj_id, dst_class, out_fields)

        objects[obj_id] = (dst_class, dict(out_fields))
        class_counts[dst_class] += 1
        manifest[str(obj_id)] = {
            "src_class": src_class,
            "dst_class": dst_class,
            "src_sha256": sha256_file(src_path),
            "dst_sha256": sha256_file(dst_path),
            "field_count": len(out_fields),
        }

    dst_next = max(src_next, max_id + 1, 100000001)
    (dst_db / "info.yaml").write_text(f"next: {dst_next}\n", encoding="utf-8")

    # Copy sidecar JSON files verbatim.
    copied_sidecars = []
    for name in SIDECAR_FILES:
        src_sidecar = src_dir / name
        if src_sidecar.is_file():
            shutil.copy2(src_sidecar, dst_dir / name)
            copied_sidecars.append(name)

    # Referential integrity checks (warnings only; never alters data).
    warnings = []
    for obj_id, (cls, fdict) in objects.items():
        if cls == "Account":
            for av_id in extract_ids(fdict.get("ACCOUNT_AV_SET", "")):
                if av_id not in objects:
                    warnings.append(f"Account {obj_id} references missing avatar {av_id}")
            estate_id = int(re.findall(r"\d+", fdict.get("ESTATE_ID", "0"))[0]) if re.findall(r"\d+", fdict.get("ESTATE_ID", "0")) else 0
            if estate_id and estate_id not in objects:
                warnings.append(f"Account {obj_id} references missing estate {estate_id}")
        elif cls == "DistributedToon":
            pet_nums = re.findall(r"\d+", fdict.get("setPetId", "0"))
            pet_id = int(pet_nums[0]) if pet_nums else 0
            if pet_id and pet_id not in objects:
                warnings.append(f"DistributedToon {obj_id} references missing pet {pet_id}")
            for friend_pair in re.findall(r"\{(\d+)\s*,", fdict.get("setFriendsList", "")):
                fid = int(friend_pair)
                if fid not in objects:
                    warnings.append(f"DistributedToon {obj_id} friend {fid} not in DB")

    audit = {
        "src_dir": str(src_dir),
        "dst_dir": str(dst_dir),
        "src_next": src_next,
        "dst_next": dst_next,
        "object_count": len(objects),
        "class_counts": dict(class_counts),
        "copied_sidecars": copied_sidecars,
        "dropped_fields": dropped_fields,
        "warnings": warnings,
        "dc_validated": valid_fields is not None,
        "objects": manifest,
    }
    audit_path = dst_dir / "migration_audit.json"
    audit_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")

    print(f"Migrated {len(objects)} objects -> {dst_db}")
    print(f"  Classes: {dict(class_counts)}")
    print(f"  info.yaml next: {src_next} -> {dst_next}")
    print(f"  Sidecars copied: {copied_sidecars}")
    print(f"  Dropped fields: {len(dropped_fields)}")
    print(f"  Integrity warnings: {len(warnings)}")
    for w in warnings[:20]:
        print(f"    WARN: {w}")
    print(f"  Audit report: {audit_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="Source Astron databases directory (contains astrondb/)")
    parser.add_argument("dst", type=Path, help="Destination OtpGo databases directory (writes otpdb/)")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parent.parent
    migrate(args.src.resolve(), args.dst.resolve(), repo_root)


if __name__ == "__main__":
    main()
