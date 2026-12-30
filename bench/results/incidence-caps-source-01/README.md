# Reproduce the bounded WDBench collector

This release restores the historical Linux collector for [the four bounded sweeps](../incidence-caps-01/README.md). The question is whether negotiating limits before SELECT delivery can avoid building an unusable response. The server and embedded worker ran with the same row and byte ceilings. Both V5 and SEG used bounded delivery. A causal comparison against the earlier [WDBench campaign](../incidence-wd-01/README.md) would require new matched trials.

**Only the V5 embedded sweep reached the end without a monitor halt.** The other three sweeps retained a transport error, an inconclusive process observation and the unsent suffix. The [protocol](PROTOCOL.md) explains the distinction between reaching a cap, a client abort and a failed monitor. A closed record establishes accounting for all assigned cases. It does not imply all queries ran or returned answers.

## Offline verification

Run from this directory with the public sibling releases present, using standard CPython 3.12 or 3.14 on Linux or macOS.

~~~sh
export PYTHON=python3.12
sh verify.sh --result ../incidence-caps-01/evidence
~~~

This reconstructs the 29-file [collector](collector/SHA256SUMS) in private temporary storage, verifies both source manifests, regenerates the public design and checks the exact [final receipt](../incidence-caps-01/evidence/final.json). Omit `--result` to check only the sources and design. Use `--results PATH` to locate the public bench/results directory from another checkout.

The offline checks run 27 wire, process and synthetic campaign tests with one additional private-input test skipped. Five mutations of the design must fail. Tests exercise mocked exits, permission errors, unlinked files, failed handshakes, deadline handling and malformed frames. They require no Rust build, worker launch, live socket, real graph or cache changes. For the released observations and independent accounting checks use the [result packet](../incidence-caps-01/README.md).


[restore.py](restore.py) strips the archival `.in` suffix from 23 files and takes six unchanged files from public releases. The workload identities come from [incidence-wd-01](../incidence-wd-01/evidence/eligibility.csv). The secondary reference checks come from [wd-linux-crj-01](../wd-linux-crj-01/secondary), [wd-hdt-pairs](../wd-hdt-pairs/registration.json) and [wd-hdt-witness](../wd-hdt-witness/supplement.json). Every restored byte is checked against the original inner manifest. The public wrapper and stored files have a separate [outer manifest](SHA256SUMS). Mutable copies of the current WDBench driver cannot substitute for this collector.

The [existing worker release](../incidence-latin-tools-01/worker/README.md) carries the relevant Rust inputs. Its deployment has the same staged tree label and both Linux executable hashes enrolled here. The reconstruction covers 655 registered files plus seven auxiliary files. It cannot prove a historical binary was built from those files or restore the entire development tree. The collector and the public worker source projection have independent checks.

## Prepare a fresh Linux build

Use an isolated x86-64 Linux host with Git objects for public commit `1a9cd0b158a0b0382cad68015453cb54fe16a257`, Rust 1.100.0, the GNU build toolchain and cached Cargo dependencies. Keep all outputs in a private workspace outside the repository. These Bash commands leave every attempt intact.

~~~bash
set -euo pipefail
umask 077
export PYTHON=python3.12
repo=$(cd ../../.. && pwd -P)
worker=$(cd ../incidence-latin-tools-01/worker && pwd -P)
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
collector="$work/collector"
sh verify.sh --stage "$collector" --result ../incidence-caps-01/evidence
sh "$worker/build.sh" "$repo" "$work/source" "$work/build"
release="$work/build/target/release"
(cd "$release" && sha256sum -c "$work/build/binaries.sha256")
~~~


The build creates three executables. Only `wdbench-ids` and `triplelight` participate in these sweeps. The embedded mode uses Rust IDs. Owned RDF results were excluded. New binaries may have different hashes. Keep the new binary manifest and build log separately.

## Inputs for a fresh campaign

Use absolute physical paths without symlinks. The command below assumes four environment variables.

- `SOURCE` is a [WDBench checkout](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab) containing `Queries/`. The collector checks five original file hashes, the complete ordered workload commitment and each query identity.
- `V5` is the immutable four-order directory containing MANIFEST, dictionary.unified, spo, osp, pso and pos. See [the pinned sizes and hashes](collector/stock.json.in).
- `SEG` contains dictionary.unified and the corresponding 8,004,449,712-byte graph.seg. See the [numeric conversion](../incidence-billion-01/README.md) and [direct construction](../incidence-direct-01/README.md). Use distinct files for both dictionaries even though their contents match.
- `V3` is the original `wdbench-combined-v3` isolated blank-node reference with SHA-256 `c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504`. **This private reference is required for fresh acquisition and is excluded from the release.** The public secondary receipts cannot replace it. Public offline verification remains available without it.

Use one boot, one interpreter, one CPU affinity set, procfs access and a working loopback server. Allow file locks and per-file cache requests. The collector checks the scratch filesystem against a 2 GiB free-space floor and an 8 GiB scratch threshold. Reserve additional room for the independent store copies, build and records. The [protocol](PROTOCOL.md) describes when these thresholds are sampled.


## Freeze, run serially and close

Run these commands only on a prepared Linux host. Keep the original case order. Failed attempts, rejected requests, guard halts and unissued suffixes all belong in the record.

~~~bash
"$PYTHON" -IBS -Werror "$collector/tests.py" --source "$SOURCE" --reference "$V3"
out="$work/campaign"
ids=$(awk '$2=="wdbench-ids" {print $1}' "$work/build/binaries.sha256")
http=$(awk '$2=="triplelight" {print $1}' "$work/build/binaries.sha256")
full=("$PYTHON" -IBS -Werror "$collector/full.py")
"${full[@]}" freeze "$out" --source "$SOURCE" --reference "$V3" \
  --store "$V5" --seg "$SEG" --candidate "$release" \
  --seg-sha 4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8 \
  --ids-sha "$ids" --http-sha "$http" --pages off --cool \
  --recycle-every 0 | tee "$work/frozen.json"
pin=$("$PYTHON" -IBS -c 'import json,sys
print(json.load(sys.stdin)["plan"])' < "$work/frozen.json")
for i in 0 1 2 3; do
  "${full[@]}" run "$out" --pin "$pin" --sweep "$i" | tee "$work/sweep$i.log"
done
"${full[@]}" finish "$out" --pin "$pin" | tee "$work/closure.json"
final=$("$PYTHON" -IBS -c 'import json,sys
print(json.load(sys.stdin)["final"])' < "$work/closure.json")
~~~


An exit code of zero after a sweep can mean that a halt was successfully recorded. Read each printed outcome. Later sweeps have their own workers. An interrupted directory stays private. Use `full.py status` to identify unsealed work. The explicit `recover` action seals a retained prefix with missing or recovered observations. It does not retry the query. Do not mix records across fresh attempts.

Store the plan and closure seals outside the run. The optional historical export validates the private record and writes a separate review directory. The public result packet uses its own narrower format. Never publish the original plan, source inputs, raw logs, process environment, bindings or private references.

~~~bash
"$PYTHON" -IBS -Werror "$collector/public.py" extract "$out" "$work/review" \
  --pin "$pin" --final "$final" --reference "$V3" | tee "$work/export.log"
index=$(awk -F'[ =]' '$1=="index" {print $2}' "$work/export.log")
"$PYTHON" -IBS -Werror "$collector/public.py" replay "$work/review" --index "$index"
~~~

## Historical commitments

| Item | SHA-256 |
|---|---|
| Worker source package | `d0d7b7f4ca4bdbbef479f79b99032350f9c150e4116f6ec6be114f1bedde5fb0` |
| Restored collector | `6852e753811dfe0a5407c6eb74647ffe7bccda6824f1c4a2f689277a22667c24` |
| Public design | `ed4d9d799ae3b1f49d4f59ffdd0fa9a384c43ed22166d783a52f96d285f604c5` |
| Private plan commitment | `5ff1a156a8b073605a59d025d04b40af6650681e37437c43b37dab2b887ef94d` |
| Four-sweep closure | `b68678baf883ee11a5552ad5a9b16e1b07f3ec4507144f8a793a4af6582b0a35` |
