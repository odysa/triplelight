#!/usr/bin/env bash
# Linux only. Operates on a fresh reproduction of the preceding conversion.
set -euo pipefail
umask 077
ulimit -c 0
: "${SOURCE:?stock checkout}" "${STORE:?frozen store}" "${RUN:?prior replication root}"
: "${READER:?incidence-reader-01 reconstructed source}"
cd "$(dirname "$0")"
kit=$(pwd -P)
py=${PYTHON:-python3.12}
export RUSTUP_TOOLCHAIN=1.100.0 G="$STORE"
export MTR="$SOURCE/bench/vldb/unified/trial" FNS="$RUN/seg/feed"
export TMPDIR="$RUN/tmp"
unset RUSTFLAGS RUSTC_WRAPPER
sha256sum -c SHA256SUMS
"$py" -IBS -Werror - "$SOURCE" "$READER" "$RUN" "$STORE" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, ".")
import audit as a
base = a.Baseline(a.PRIOR)
a.verify(base, a.ROOT / "data")
source, reader, out, store = map(Path, sys.argv[1:])
for path in (source, reader, out, store):
    a.need(path.resolve(strict=True) == path and path.is_dir(), "canonical absolute directory")
    if path != out:
        a.need(not out.is_relative_to(path), "run inside an input")
a.need(not out.is_relative_to(a.ROOT), "run inside evidence")
a.need(set(p.name for p in store.iterdir()) == set(base.files), "snapshot inventory")
a.need(a.digest(source/"bench/vldb/unified/trial/resources.py") == base.provenance["meter"],
       "cache meter")
a.need(a.digest(source/"bench/vldb/layout_trials.py") == base.provenance["probe"], "page probe")
a.need(a.digest(out/"seg/feed/verify.py") == a.DEPENDENCIES["feed/verify.py"], "feed audit")
a.need(a.digest(out/"ref01/check/stats.json") == a.DEPENDENCIES["calibration.json"], "calibration")
stage = out / "seg01/whole01"
a.need((stage/"exp.rc").read_bytes() == b"0\n", "failed prior conversion")
for order in a.FOLDED:
    reference = a.read(stage/f"compare-{order}-0.err")
    a.need(reference["sha256"] == base.streams[order], "incorrect historical reference")
PY
(cd "$STORE" && sha256sum -c "$kit/../incidence-billion-01/feed/graph.sha256")
(cd "$RUN/seg01" && sha256sum -c programs.sha256)
mkdir "$RUN/check655"
cd "$RUN/check655"
sh "$kit/restore.sh" "$READER" all-src >restore.log
rustc -vV > toolchain
flags=(--edition 2024 -C opt-level=3 -C overflow-checks=on -Dwarnings)
build() {
    local name=$1 source=$2
    rustc "${flags[@]}" "$source" -o "$name"
    rustc "${flags[@]}" --test "$source" -o "$name-tests"
    "./$name-tests" --test-threads=1 > "$name-test.log"
}
build all all-src/main.rs
build reorder "$kit/reference/reorder.rs"
sha256sum toolchain all reorder *-tests *-test.log > RECORD
mkdir six01
cd six01
cp "$kit/capture.py" .
ulimit -v 12582912
rc=0
setpriv --no-new-privs "$py" -IBS -Werror capture.py whole 2>exp.err | tee exp.log || rc=$?
echo "$rc" >exp.rc
find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > ../six01-CAPTURE
sha256sum ../RECORD ../six01-CAPTURE
if [ "$rc" != 0 ]; then
    echo "failed capture preserved" >&2
    exit "$rc"
fi
(cd "$STORE" && sha256sum -c "$kit/../incidence-billion-01/feed/graph.sha256")
"$py" -IBS -Werror - "$kit" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import audit as a
import prepare as p
base = a.Baseline(a.PRIOR)
expected = a.verify(base, a.ROOT / "data")
here = Path.cwd()
directory, files = p.capture_files(here.parent, a.digest(here.parent/"six01-CAPTURE"))
a.need(set(files) == a.filenames() and not (here/"exp.err").stat().st_size, "missing receipts")
a.need(files["capture.py"] == a.DRIVER, "changed driver")
p.routing(directory, base)
docs = p.documents(directory, files)
p.console(directory, docs)
observed = [st["witness"] for st in a.checks(base, docs).values()]
for original, fresh in zip(expected["streams"], observed, strict=True):
    a.same(fresh["match"], original["match"], "new stream differs")
print("All six rerun digests agree with the published observation.")
PY
