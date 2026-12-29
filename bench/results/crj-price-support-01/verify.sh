#!/usr/bin/env bash
set -euo pipefail
(cd grid && "${PYTHON:-python3}" -IBS -Werror verify.py | cmp - report.json)
(cd exact && "${PYTHON:-python3}" -IBS -Werror verify.py | cmp - report.json)
(cd width && "${PYTHON:-python3}" -IBS -Werror check.py)
(cd tickets && "${PYTHON:-python3}" -IBS -Werror verify.py | cmp - report.json && "${PYTHON:-python3}" -IBS -Werror test.py)
echo OK
