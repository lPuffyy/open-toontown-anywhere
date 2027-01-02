#!/bin/sh
cd "$(dirname "$0")/../otpgo" || exit 1
./bin/otpgo_darwin_universal2 config/otp.yml
