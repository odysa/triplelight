#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [ -z "${SOURCE:-}" ]; then
    "${PYTHON:-python3}" -IBS -Werror ../incidence-history-01/restore.py "$work/history"
    SOURCE="$work/history/src13"
fi
sh build.sh "$SOURCE" "$work/replay"
