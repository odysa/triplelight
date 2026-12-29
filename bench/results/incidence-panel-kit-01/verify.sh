#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
py=${PYTHON:-python3}
"$py" -IBS -Werror tests.py -v
"$py" -IBS -Werror test_projection.py ../incidence-pages-01
