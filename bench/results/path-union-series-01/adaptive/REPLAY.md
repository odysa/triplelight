# Reading and reproducing the ledger

## Start with the public data

`verify.py` without arguments checks the commitments, enrollment, launch controls, worker lifetimes, ordered assignments, observer bounds, answer and trace linkage and all six tables. It compares reconstructed metrics to both producer replays. Add `--full` to regenerate the graphs and independently derive answer sets and witnesses, or `--show contrasts` to emit a checked table. No server, JVM, compiler, database or external data is needed.

The independent evaluator in [independent](evidence/independent/README.md) is the unchanged TripleLight `adapttruth348` packet. It builds its own graph from serialized triples, uses iterative Kosaraju, checks typed bags including blank-node multiplicities and validates chain witnesses. Its archived reference includes 72 distinct strict Jena ARQ 5.4.0 executions from the prior registration 02. Only matching graph, query and bundle digests permit reuse. There were 7,296 direct agreements with these archived answers. Another 96 unordered slices were legal, all with different bags from ARQ. These slices also satisfy the registered local order. The larger pressure and rank profiles have no ARQ cross-check. Run the capture verifier separately with

```sh
cd evidence/independent
python3.12 -IBS -Werror captures.py --archive ../capture01/python3.12-archive |
  cmp - ../capture01/python3.12.json
```

## Read one call

`evidence/<profile>.json.gz` is compressed UTF-8 JSON. Its `files` map holds the plan, synthetic cases, stock load and verify receipts, worker evidence and the complete producer report under `replay.json`. For example, this prints worker 001's first recorded call, with raw integer clocks and the answer digest.

```sh
python3.12 -IBS -Werror - <<'PY'
import gzip, json
with gzip.open("evidence/small.json.gz", "rt") as f:
    files = json.load(f)["files"]
print(files["run/001/samples.jsonl"].splitlines()[0])
PY
```

Each worker also has `launch.json`, `stderr` and `receipt.json`. The monotonic start and end times give observer wall time including answer export and exchange, excluding validation and process startup. Embedded Rust `ids_ns` stops before exporting answers. HTTP `http_ns` covers a fresh POST through response drain. Complete successful bodies are stored by SHA-256 in `bodies` inside the independent archives, encoded with base64. The 176 `memory_limit` outcomes have no answer body. They appear in the original `failures` list as unanswered calls. A `declined` marker concerns the optimization only. Fallback may still answer.

## Compare like with like

The [acquisition kit](evidence/synthetic01/README.md) documents the source pins, CLI, arm settings, enrollment and clean rerun commands. The executable identities are in [release.sha](evidence/release.sha). S is clean stock. U is the candidate binary with the switch absent. P and C use two passes, with and without successor skips. B and A use one pass, with B holding the wide packed search fixed. Each graph has twelve diagnostic workers. Only the two ordinary profiles add timed workers in two six-way Williams cycles. Each arm sees the same query permutation per block. First and repeat share a worker. Only diagnostics enable markers.

Each two-letter column divides the first arm's eleven-query total by the second's in each matched block, then takes the geometric mean across twelve blocks. UA is primary, SA compares clean stock, SU measures disabled drift. PB includes capacity and copying costs. BA mainly changes rank width on ample profiles. [Contrasts](contrasts.tsv) lists all fifteen per API, pass, graph and clock. [Regressions](regressions.tsv) lists every case with geometric mean below one. The original `replay.json` also retains per-case estimates and every block ratio. Quantiles use nearest rank over 132 calls per cell. Serial QPS divides successful calls by summed seconds on that clock. Worker peak RSS spans both passes. It appears twice and must never be summed. P/C report requested SCC bytes, B/A report peak accepted reservations. [Proof](PROOF.md) explains partial counts.

## Provenance and failed checks

[Registration](evidence/reg01.sha), [trial](evidence/trial.sha) and [producer replay](evidence/replay.sha) preserve the original hash lists. [MATCHED01](evidence/MATCHED01) binds the independent 3.12 archives, run snapshots and [original summary](evidence/verified01.txt). `packet.py` records the checks and export transformation. Absolute workspace prefixes were replaced with equal-width placeholders to preserve log offsets. Device and mount labels were removed. The original boot file, native binaries and snapshot files are omitted. Synthetic input graphs regenerate from the kit. Original commitments cover private records, while the public seal covers the redacted text. Redacted bytes cannot re-establish the original paths or boot.

Three local checks needed correction. The focused `diagonal_union_select_dispatch` test still expected the previous trace fields and exited 101 with fifteen tests passing and one failing. After correction the focused suite passed all seventeen tests. A summary printer expected a dictionary where the report contained a list. A bytewise archive comparison failed because the gzip OS header byte at offset nine was 19 under CPython 3.12 and 255 under 3.14. Both sets of archives are preserved. Replay requires them to agree at every other byte and both independent reports to match. Those checks are separate from the 8,760 registered calls.
