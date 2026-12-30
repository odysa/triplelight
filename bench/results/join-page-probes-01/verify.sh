#!/bin/sh
set -eu

cd -P "$(dirname "$0")"
exec "${PYTHON:-python3}" -I -B -S verify.py
