#!/usr/bin/env bash
# Local consistency by default. Supply PIN from separate trusted evidence.
set -euo pipefail
kit=$(cd "$(dirname "$0")" && pwd -P)
py=${PYTHON:-python3}
pin=${PIN:-$("$py" -IBS -Werror -c 'from hashlib import sha256; import pathlib,sys; print(sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$kit/SHA256SUMS")}
exec "$py" -IBS -Werror "$kit/verify.py" --pin "$pin" "$@"
