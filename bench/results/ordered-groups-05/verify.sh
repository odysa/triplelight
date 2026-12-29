#!/bin/bash
# Recompute both studies with the same interpreter.
set -eu
for arm in observed guarded; do
  (
    cd "$arm"
    "${PYTHON:-python3}" -IBS -Werror source/verify.py
    "${PYTHON:-python3}" -IBS -Werror replay.py
    "${PYTHON:-python3}" -IBS -Werror tests.py
    "${PYTHON:-python3}" -IBS -Werror tables.py --check
    cd source
    "${PYTHON:-python3}" -IBS -Werror tests.py
    "${PYTHON:-python3}" -IBS -Werror driver/test_driver.py
  )
done
"${PYTHON:-python3}" -IBS -Werror compare.py
