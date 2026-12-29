#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3}
check_packet() {
    "$python" -IBS -Werror "$@"
}
check_packet panel/verify.py
check_packet startup/verify.py --prior ../slim-directories-01
check_packet acquisition/verify.py --prior ../slim-directories-01
check_packet activation/replay.py
check_packet source/verify.py --acquisition acquisition --activation activation --startup startup
check_packet overview.py --check
for section in startup panel acquisition activation source; do
    check_packet "$section/tests.py"
done
