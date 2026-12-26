# Replay a full WDBench run

Use one unmodified [run.py](run.py) output directory per archive. The run must
use `--suite full` and a [first-generation reference](gap_audit.md#frozen-runner-references),
a [reference with projected answers](gap_bindings.md) or the
[isolated primary supplement](gap_isolated.md).
Both interfaces may share a run. An isolated run also needs `--isolated-bnodes`.
The standard graph is the mapped 1,253,567,798-triple `derived-55-v1` graph.
The collector checks only the cardinality of an open store.
This audit covers the six-file A store only. A seventh `values` file and
other store layouts fall outside its scope. The receipt records explicitly
chosen `--chain`, `--product` and `--sip` policies in `physical`. These settings
describe requests. Separate execution traces are needed to show use.

## Retained evidence

Provide a private directory with all eight files. The checksum files use the
GNU `sha256sum` format. Absolute path prefixes are stripped before publication.

| File | Required contents |
|---|---|
| `hdt.sha256` | SHA-256 of `wdbench.hdt` |
| `store.sha256` | SHA-256 of each of `dictionary.unified MANIFEST spo pos pso osp` |
| `MANIFEST` | Exact 170 bytes of the verified four-order RDFSNAP6 base |
| `build.log` | Entire importer stdout and stderr including the mapped substitution count and HDT domains |
| `verify.log` | Successful `triplelight verify` transcript for that base |
| `bin.sha256` | SHA-256 of `triplelight-import-hdt triplelight wdbench-ids` |
| `importer.sha` | Full lowercase 40-digit importer revision and newline |
| `worker.sha` | Full lowercase 40-digit worker revision and newline |

Use Python 3.10 or newer from the repository root. The archive must be a new path.

```sh
python3 -B -m bench.vldb.wdbench.gap_pack "$RUN_DIR" "$REF" "$OUT.json.gz" --evidence "$EVIDENCE_DIR"
python3 -B -m bench.vldb.wdbench.gap_pack --check "$OUT.json.gz" --sha256 "$SHA"
WDBENCH="$CHECKOUT" python3 -B -m unittest bench.vldb.wdbench.test_gap_pack
```

The first command prints the archive SHA-256 and a summary. Preserve that digest
separately for public replay. Without `--sha256`, replay checks internal consistency.
Set `WDBENCH` only for private integration tests. The remaining tests use published
receipts and synthetic frames.

### File residency and campaign duration

On a dedicated Linux account with user delegation, run
[`paired_full.sh`](paired_full.sh) using a new directory for each sweep.
The four full runs use the worker revisions in [gap_compare](gap_compare.py),
the V3 isolated reference, four Rayon threads, 12 GiB worker cgroups with
swap disabled, a 1 GiB query budget and a 6 GiB process cache. The gate is
a separate 30-case smoke and does not contribute to the full results.

```sh
w=bench/vldb/wdbench
bash "$w/paired_full.sh" gate "$QUERIES" "$STORE" "$A" "$P" "$REF" "$GATE"
bash "$w/paired_full.sh" full "$QUERIES" "$STORE" "$A" "$P" "$REF" "$OUT"
for slot in A-ids P-ids P-http A-http; do
  python3 -B -m bench.vldb.wdbench.gap_pack "$OUT/$slot" "$REF" "$OUT/$slot.json.gz" \
    --residency --evidence "$IMPORT/${slot%-*}"
done
python3 -B -m bench.vldb.wdbench.gap_compare "$OUT"/{A-ids,P-ids,P-http,A-http}.json.gz \
  --timing --output "$OUT/paired.json"
```

`--residency` includes the adjacent `.before.json`, `.after.json` and
`.status` files in an extended archive. The private collector checks the
Linux boot UUID both with and without the kernel procfile newline. Only
the digests are published. Public replay checks those digests across
runs and verifies the manifest, six file sizes, page counts, observation
order, worker status and elapsed time. It cannot recover the private
UUID or independently prove the two digests have the same preimage
after stripping the newline.

`observed_cold` means all six files had zero mapped resident pages
according to the second pre-launch mincore observation. The first check
after file-specific advisory eviction is retained separately. The kernel
and storage device can retain other data. Results describe one ordered
sweep, with later queries sharing data and caches. `interval_ns` is the
monotonic time between preflight completion and the postflight probe.
It includes process startup, restarts, and supervision. Request-wall
and successful-request native clocks cover narrower intervals. Timed
replay rejects overlapping windows and partial residency evidence.
Nonzero exits or unsuccessful cold preparation remain explicit issues.

```mermaid
flowchart LR
    subgraph Existing
        RUN[run.py] --> RAW[Local receipt and attempt ledgers]
    end
    subgraph Added
        RAW --> BIND[gap_provenance]
        E[Eight evidence files and frozen reference] --> BIND
        BIND --> PACK[gap_pack]
        PACK --> ARCH[Public archive]
        ARCH --> REPLAY[gap_pack --check]
        B[Published independent answers] --> A[gap_attempts]
        A --> REPLAY
        A --> PACK
    end
```

## Interpretation

The denominator is 2,658 per mode. Every slot is missing, a typed match,
typed wrong, typed unverified, invalid, or incomplete with a recorded status.
Counts reported without completed typed results are separate diagnostics.
Neither reference coverage nor timely completion is required for a clean audit.
The ordinary file includes one answer above the default row limit. The isolated
file includes two. Keep different limits, protocols and modes separate.

* Exit 0 indicates a consistent complete attempt ledger. Inspect all outcomes.
* Exit 1 preserves an archive carrying issues. These include missing slots,
  invalid answers, typed mismatches, count or blank conflicts, cross-mode
  mismatches, stale coverage, and missing required sidecars.
* Exit 2 rejects malformed or inconsistent inputs. Examples include duplicate
  assignments, reordered IDs, wrong references or binaries, partial typed
  claims and stale comparison labels. The packer excludes HTTP drain telemetry.

The archive retains allowlisted frames, cgroup accounting, the store manifest
and hashes. It omits query text, RDF bindings, host names, raw boot identifiers,
paths, logs and CRJ payloads. Public replay reconstructs the sample and cgroup
byte streams and computes the expected coverage digest. The private phase also
checks the exact full query schedule, reference bytes, import and verify markers,
store and binary bindings and any diagnostic checksums. The worker revision is
`source_revision`. Use `receipt_sha256`, `samples_sha256`, `coverage_sha256` and
`reference_sha256` to link metrics for the same run.

A retained transcript is evidence from the collector. File digests alone cannot
prove the reported revisions produced the binaries or the recorded import produced
that store. Rebuilding from the pinned HDT, re-verifying the store and retaining
the original files allow independent checks of those steps. Public replay cannot
reconstruct private runner receipts or raw output bodies from these commitments.
