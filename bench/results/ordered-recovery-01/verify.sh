#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python=${PYTHON:-python3}
for packet in ordered-bands-01 ordered-pages-01 ordered-recovery-01; do
    (
        cd "$packet"
        if command -v sha256sum > /dev/null; then
            sha256sum -c SHA256SUMS
        else
            shasum -a 256 -c SHA256SUMS
        fi
    )
done
check_pages() {
    "$python" -IBS -Werror "$@"
}
(
    cd ordered-bands-01
    check_pages source/verify.py --measurements measurements --historical
    check_pages source/test_replay.py --measurements measurements
    check_pages source/driver/test_driver.py
    check_pages replay.py
    check_pages tests.py
    check_pages tables.py --check
)
(
    cd ordered-pages-01
    check_pages source/verify.py --measurements measurements --guarded ../ordered-groups-05/guarded/source
    check_pages source/test_replay.py
    check_pages replay.py
    check_pages tests.py
)
(
    cd ordered-recovery-01
    check_pages source/verify.py --panel panel --guarded ../ordered-groups-05/guarded/source
    check_pages source/test_replay.py
    check_pages panel/replay.py
    check_pages panel/tests.py
)
