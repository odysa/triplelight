# Reproduce the Jena answers from raw N-Triples

The recorded acquisition decompressed a local Zstandard archive with `zstd` 1.5.7 `-dc` into the Java source launcher. Both processes exited zero. The relevant input identity is the **uncompressed** stream with SHA-256 `9f39847f0d8dd263991e47b8147121fe54b6a67e2aad1cc6f7a925b59fd23ca9`. Neither the data nor the binaries are bundled.

The [optional launcher](rerun.py) feeds the same raw bytes from a regular file. It uses a fresh private output directory and retains the status, stderr, ledger and raw answers there. In this route the only child is Java. Run on a compatible Unix machine with a JDK 21 installation and the 39 Maven artifacts already available offline. Use the exact paths relative to `JAVA_HOME` for `bin/java` and `bin/javac`, and relative to the local Maven repository for each jar, in [runtime.sha256](runtime.sha256). These are platform-specific launcher hashes and exact jar hashes. They do not identify every file of the JDK distribution.

Run from the installed packet directory. Reserve space for the 13.97 GB file plus working space and memory for a 5 GiB heap plus VM overhead. Set `SCRATCH` to an existing writable directory outside the repository and `JAVA_HOME` to the matching JDK. The generator skips existing files, so use a fresh directory. If an identical uncompressed graph is already available, skip generation and supply its path to `--nt`.

```bash
set -euo pipefail
umask 077
work=$(mktemp -d "$SCRATCH/merge-jena.XXXXXXXX")
python3.12 -IBS - "$work/graph.nt" <<'PY'
import hashlib
from pathlib import Path
import runpy
import sys

generator = Path("../../vldb/workload.py")
expected = "0972f4e694f7d30926985b69743c81d10f4d7c43a1e2388493d04fa2e638bbf8"
if hashlib.sha256(generator.read_bytes()).hexdigest() != expected:
    raise SystemExit("generator differs")
output = Path(sys.argv[1])
if output.exists():
    raise SystemExit("fresh path required")
generate = runpy.run_path(str(generator))["gen_bsbm"]
generate(str(output), scale=11)
PY
python3.12 -IBS -Werror rerun.py \
    --jdk "$JAVA_HOME" --maven "$HOME/.m2/repository" \
    --nt "$work/graph.nt" --output "$work/reference"
PYTHON=python3.12 bash verify.sh --answers "$work/reference/answers"
```

The launcher checks the packet, runtime hashes and file length before execution. It preserves the captured jar order in the colon-separated classpath. It passes only `PATH=/bin:/usr/bin`, `LC_ALL=C`, `TZ=UTC` and a fresh private directory as both `HOME` and `TMPDIR`. It waits up to 2,350 seconds. The Java command has the following form.

```bash
"$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -XX:+UseSerialGC \
    -Xms128m -Xmx5g -XX:-UsePerfData -Dfile.encoding=UTF-8 \
    -Duser.timezone=UTC "-Djava.io.tmpdir=$tmp" "-Duser.home=$tmp" \
    --class-path "$classpath" --source 21 Supplier.java "$queries" "$answers"
```

The Java source checks the stream digest, census, model size, query bytes and runtime. The launcher checks the exit code, all ledger fields against the new bodies and the ordered RDF answers against the original capture. JSON serialization may differ. Retain failed directories for diagnosis and use a new output directory on every attempt. The raw-file launcher is a reproduction aid. The archived capture came from the decompression pipeline.
