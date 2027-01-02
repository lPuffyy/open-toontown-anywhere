#!/usr/bin/env python3
"""Build pinned LittleToonCat/OtpGo binaries for Windows, Linux, and macOS (universal2).

Usage:
    python3 tools/build_otp.py /path/to/OtpGo
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

OTPGO_COMMIT = "4e3c702aabb9de496c904d66e3bfba73b1efad69"

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = REPO_ROOT / "otpgo" / "bin"

# Build only the YAML database backend and exclude unused drivers/features.
BUILD_TAGS = ("no_mongodb", "no_mysql", "no_postgres", "no_websocket", "no_redis")

# (GOOS, GOARCH, output filename)
TARGETS = (
    ("windows", "amd64", "otpgo_windows_amd64.exe"),
    ("linux", "amd64", "otpgo_linux_amd64"),
    ("linux", "arm64", "otpgo_linux_arm64"),
    ("darwin", "amd64", "otpgo_darwin_amd64"),
    ("darwin", "arm64", "otpgo_darwin_arm64"),
)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(f"Usage: {sys.argv[0]} <path-to-OtpGo-source>")

    source_dir = Path(sys.argv[1]).resolve()
    if not (source_dir / "go.mod").is_file():
        raise SystemExit(f"Not a Go module (go.mod missing): {source_dir}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"OtpGo source directory: {source_dir}")
    print(f"OtpGo build output directory: {OUTPUT_DIR}")

    try:
        head = subprocess.check_output(
            ["git", "-C", str(source_dir), "rev-parse", "HEAD"], text=True
        ).strip()
        if head != OTPGO_COMMIT:
            print(f"WARNING: OtpGo HEAD is {head}, expected pinned commit {OTPGO_COMMIT}")
    except Exception:
        pass

    env = os.environ.copy()
    env["CGO_ENABLED"] = "0"

    built_darwin = {}
    for build_os, arch, out_exe in TARGETS:
        env["GOOS"] = build_os
        env["GOARCH"] = arch
        out_path = OUTPUT_DIR / out_exe
        print(f"Building {out_exe} (GOOS={build_os}, GOARCH={arch}, CGO_ENABLED=0)...")
        subprocess.run(
            [
                "go", "build",
                "-C", str(source_dir),
                "-trimpath",
                "-ldflags=-s -w -buildid=",
                "-o", str(out_path),
                "-tags", ",".join(BUILD_TAGS),
            ],
            env=env,
            check=True,
        )
        if build_os == "darwin":
            built_darwin[arch] = out_path

    lipo = shutil.which("lipo")
    if lipo and "amd64" in built_darwin and "arm64" in built_darwin:
        universal = OUTPUT_DIR / "otpgo_darwin_universal2"
        print("Combining macOS slices into otpgo_darwin_universal2...")
        subprocess.run(
            [
                lipo, "-create",
                "-output", str(universal),
                str(built_darwin["amd64"]),
                str(built_darwin["arm64"]),
            ],
            check=True,
        )
        os.chmod(universal, 0o755)
        built_darwin["amd64"].unlink()
        built_darwin["arm64"].unlink()
        subprocess.run([lipo, "-info", str(universal)], check=True)
    else:
        print("NOTE: lipo not available; keeping separate darwin_amd64 and darwin_arm64 binaries.")


if __name__ == "__main__":
    main()
