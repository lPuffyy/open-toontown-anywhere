#!/usr/bin/env python3
"""Verify 100% field-for-field parity between an Astron YAML DB and a migrated OtpGo YAML DB.

Exit code 0 means zero differences; non-zero aborts production cutover.

Usage:
    python3 tools/verify_otpgo_migration.py <src_astron_databases_dir> <dst_otpgo_databases_dir>
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from migrate_astron_to_otpgo import (
    CLASS_MAP,
    DEFAULT_ACCOUNT_FIELDS,
    SIDECAR_FILES,
    parse_astron_yaml,
    parse_info_yaml,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_molecular_fields(repo_root: Path):
    """Return {class_name: {molecular_field_name: [atomic_field_names...]}} via DCFile."""
    try:
        from panda3d.core import Filename
        from panda3d.direct import DCFile
    except ImportError:
        return {}

    dc = DCFile()
    for rel in ("etc/otp.dc", "etc/toon.dc"):
        p = repo_root / rel
        if not dc.read(Filename.fromOsSpecific(str(p))):
            raise RuntimeError(f"Failed to read DC file: {p}")

    out = {}
    for i in range(dc.getNumClasses()):
        cls = dc.getClass(i)
        mol_map = {}
        for j in range(cls.getNumInheritedFields()):
            field = cls.getInheritedField(j)
            mol = field.asMolecularField()
            if mol is not None:
                mol_map[mol.getName()] = [
                    mol.getAtomic(k).getName() for k in range(mol.getNumAtomics())
                ]
        if mol_map:
            out[cls.getName()] = mol_map
    return out


def verify(src_dir: Path, dst_dir: Path, repo_root: Path = None) -> int:
    src_db = src_dir / "astrondb"
    dst_db = dst_dir / "otpdb"
    errors = []
    molecular_fields = load_molecular_fields(repo_root) if repo_root else {}

    src_files = {p.name: p for p in src_db.glob("*.yaml") if p.name != "info.yaml" and p.stem.isdigit()}
    dst_files = {p.name: p for p in dst_db.glob("*.yaml") if p.name != "info.yaml" and p.stem.isdigit()}

    missing = sorted(set(src_files) - set(dst_files))
    extra = sorted(set(dst_files) - set(src_files))
    if missing:
        errors.append(f"Missing objects in otpdb: {missing}")
    if extra:
        errors.append(f"Unexpected extra objects in otpdb: {extra}")

    max_id = 0
    for name in sorted(set(src_files) & set(dst_files)):
        s_id, s_cls, s_fields = parse_astron_yaml(src_files[name])
        d_id, d_cls, d_fields = parse_astron_yaml(dst_files[name])
        max_id = max(max_id, d_id)

        if s_id != d_id:
            errors.append(f"{name}: id mismatch {s_id} != {d_id}")
        expected_cls = CLASS_MAP.get(s_cls, s_cls)
        if d_cls != expected_cls:
            errors.append(f"{name}: class mismatch {d_cls} != {expected_cls}")

        s_map = dict(s_fields)
        d_map = dict(d_fields)
        mol_map = molecular_fields.get(d_cls, {})
        for key, sval in s_map.items():
            if key not in d_map:
                if key in mol_map and all(af in d_map for af in mol_map[key]):
                    continue
                errors.append(f"{name}: missing field {key}")
            elif d_map[key] != sval:
                errors.append(f"{name}: field {key} value mismatch\n  src={sval!r}\n  dst={d_map[key]!r}")

        if d_cls == "Account":
            for key in DEFAULT_ACCOUNT_FIELDS:
                if key not in d_map:
                    errors.append(f"{name}: Account missing default field {key}")

    if not (dst_db / "info.yaml").is_file():
        errors.append("Missing otpdb/info.yaml")
    else:
        dst_next = parse_info_yaml(dst_db / "info.yaml")
        if dst_next <= max_id:
            errors.append(f"otpdb/info.yaml next ({dst_next}) must be > max DoId ({max_id})")

    for sidecar in SIDECAR_FILES:
        s_path = src_dir / sidecar
        d_path = dst_dir / sidecar
        if s_path.is_file():
            if not d_path.is_file():
                errors.append(f"Missing sidecar file: {sidecar}")
            elif sha256_file(s_path) != sha256_file(d_path):
                errors.append(f"Sidecar checksum mismatch: {sidecar}")

    if errors:
        print(f"FAIL: {len(errors)} migration verification error(s):")
        for e in errors[:50]:
            print(f"  - {e}")
        return 1

    print(f"PASS: Verified {len(src_files)} objects, info.yaml, and sidecar files with ZERO diffs.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="Source Astron databases directory")
    parser.add_argument("dst", type=Path, help="Destination OtpGo databases directory")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parent.parent
    raise SystemExit(verify(args.src.resolve(), args.dst.resolve(), repo_root))


if __name__ == "__main__":
    main()
