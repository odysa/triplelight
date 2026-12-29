#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python=${PYTHON:-python3.12}
case ${1-} in
  python3|python3.12|python3.14) python=$1; shift ;;
esac
"$python" -IBS -Werror "$here/test_verify.py"
exec "$python" -IBS -Werror "$here/verify.py" "$@"
