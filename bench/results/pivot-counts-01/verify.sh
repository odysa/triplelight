#!/bin/sh
set -eu
if [ "$#" != 0 ] && { [ "$#" != 2 ] || [ "$1" != --history ] || [ -z "$2" ]; }; then
  echo 'Usage: sh verify.sh [--history CLONE]' >&2
  exit 2
fi
PYTHON=${PYTHON:-python3}
export PYTHON
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
check() {
  "$PYTHON" -IBS -Werror "$here/$1"
}
check verify.py
check test_cross.py
for study in moments gram; do
  check "$study/verify.py"
  check "$study/test_verify.py"
done
sh "$here/source/verify.sh" "$@"
check fold/tests.py
echo 'Pivot evidence and public reconstructions verified.'
