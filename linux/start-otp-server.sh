#!/bin/sh
cd "$(dirname "$0")/../otpgo" || exit 1
ARCH=$(uname -m)
case "$ARCH" in
    aarch64|arm64) BIN=./bin/otpgo_linux_arm64 ;;
    x86_64|amd64)  BIN=./bin/otpgo_linux_amd64 ;;
    *) echo "Unsupported Linux architecture: $ARCH" >&2; exit 1 ;;
esac
exec "$BIN" config/otp.yml
