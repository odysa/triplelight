#!/usr/bin/env bash
# Linux only. The offline verification script never calls this collector.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
: "${SOURCE:?absolute path of original checkout}" "${SEGMENT:?absolute path of restored segmented source}"
: "${RUN:?fresh absolute output path}" "${STORE:?absolute path of frozen stock snapshot}"
py=${PYTHON:-python3.12}
export RUSTUP_TOOLCHAIN=1.100.0
export G="$STORE" MTR="$SOURCE/bench/vldb/unified/trial" FNS="$RUN/seg/feed"
export TMPDIR="$RUN/tmp" CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0
unset CARGO_TARGET_DIR RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
kit=$PWD
sha256sum -c SHA256SUMS
"$py" -IBS -Werror - "$SOURCE" "$SEGMENT" "$STORE" "$RUN" <<'PY'
from pathlib import Path
import shutil, sys
sys.path.insert(0, ".")
import replay as r
source, segment, store, out = map(Path, sys.argv[1:])
r.sources()
for path in source, segment, store:
    r.need(path.resolve(strict=True) == path and path.is_dir(), "canonical input path required")
    r.need(not out.resolve().is_relative_to(path), "output inside source")
r.need(not out.resolve().is_relative_to(r.HERE), "output inside release kit")
r.need(out.is_absolute() and not out.is_symlink() and out.resolve() == out, "output path")
r.need(r.digest(source/"bench/vldb/unified/trial/resources.py") == r.EVIDENCE["meter"], "meter")
r.need(r.digest(source/"bench/vldb/layout_trials.py") == r.EVIDENCE["probe"], "resident page source")
r.need(r.digest(segment/"SHA256SUMS") == r.EVIDENCE["segment_source"], "segment source")
r.need(sorted(p.name for p in store.iterdir()) == sorted(r.FILES), "snapshot inventory")
out.mkdir(mode=0o700)
for p in ("seg", "seg01", "ref01", "ref01/check", "tmp"):
    (out/p).mkdir()
shutil.copytree("feed", out/"seg/feed")
shutil.copyfile("calibration.json", out/"ref01/check/stats.json")
for scope in r.SCOPES:
    path = out/"seg01"/(scope + "01")
    path.mkdir()
    (path/"capture.py").write_bytes(r.driver(scope))
PY
(cd "$STORE";sha256sum -c "$kit/feed/graph.sha256") > "$RUN/stock.before"
(cd "$SEGMENT";sha256sum -c SHA256SUMS) > "$RUN/segment.check"
cd "$RUN/seg01"
sh "$FNS/build.sh" "$SOURCE" "$PWD/build" > build.log 2> build.err
"$py" -IBS -Werror - "$kit" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import replay as r
r.need(r.digest(Path("build/input.sha256")) == r.EVIDENCE["feed_inputs"], "stock sources")
r.need(r.digest(Path("build/toolchain")) == r.EVIDENCE["toolchain"], "compiler versions")
PY
flags=(--edition 2024 -C opt-level=3 -C overflow-checks=on -Dwarnings)
rustc "${flags[@]}" "$SEGMENT/main.rs" -o rect
rustc "${flags[@]}" --test "$SEGMENT/main.rs" -o suite
./suite --test-threads=1 > tests.log
sha256sum build/fullfeed rect suite > programs.sha256
for scope in smoke whole;do
    (
        cd "${scope}01"
        # Bash uses KiB here. Apply soft and hard per-process limits for the
        # measured driver and its children, independent of the image cap.
        ulimit -v 12582912
        rc=0
        setpriv --no-new-privs "$py" -IBS -Werror capture.py "$scope" 2>exp.err | tee exp.log || rc=$?
        echo "$rc" >exp.rc
        find . -type f ! -name graph.seg ! -name selected.bin -print0 | LC_ALL=C sort -z |
            xargs -0 sha256sum > "../${scope}01-CAPTURE"
        test "$rc" = 0
        "$py" -IBS -Werror - "$kit" "$scope" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0,sys.argv[1])
import prepare, replay as r
scope=sys.argv[2]
plan=r.read(Path("plan.json"))
r.need(plan["mem"] == [r.ADDRESS_SPACE] * 2, "address space")
doc, records = prepare.project(Path.cwd(), scope)
r.need(doc["rows"] == r.PINS[scope]["rows"] and doc["predicates"] ==
       r.PINS[scope]["predicates"], "graph dimensions")
r.need(doc["image"]["sha256"] == r.PINS[scope]["image"], "different image")
r.need(doc["selected"]["sha256"] == r.PINS[scope]["extraction"], "different selection")
r.need(doc["matched"] == [[k,r.PINS[scope]["streams"][k]] for k in r.ORDERS], "different answer")
r.predicates(records, doc["rows"], doc["predicates"], doc["image"]["bytes"])
for key in r.STAGES:
    r.cache(scope,key,doc["stages"][key]["cache"])
PY
    )
done
(cd "$STORE";sha256sum -c "$kit/feed/graph.sha256") > "$RUN/stock.after"
cmp "$RUN/stock.before" "$RUN/stock.after"
