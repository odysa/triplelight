# Public replay of matched PSO measurements

Each invocation reduces one complete, partial or rejected study. It reproduces the merger's gate, issue ledger, every timing and resource contrast and the paired SVG. It cannot reacquire the experiment or verify an answer independently from a hash.

## Stage a packet

Work privately with Python 3.12. Stage only the three reviewed source files `pso_release.py`, `pso_merge.py` and `pso_plot.py` together. The checked merger and plotter are in this directory. Use the same source bytes for packaging and replay. Include `test_pso_release.py` for deterministic synthetic controls. Run `python3.12 -I -B test_pso_release.py` from this directory.

Give `release` the exact chronological plan, observations, oracle and original merger output from a single acquisition. Keep absent sessions, rejected proofs, timeouts, duplicate observations and unissued slots in the original inputs. Require independent verification of body bytes before issuing a proof. Record external provenance only in the fixed fields below. Use `fixture=True` for invented controls.

~~~python
from hashlib import sha256
from pathlib import Path
from pso_release import release, replay

blob = release(plan, observed, expected, grade=original_grade, pins=reviewed_pins)
digest = sha256(blob).hexdigest()
public_grade, figure = replay(blob, digest)
with Path("ledger.json").open("xb") as output:
    output.write(blob)
~~~

The release step reruns the private merger, checks the supplied original grade, reduces the allowed evidence and runs both merger and renderer on the reduced inputs. The complete private and public gate and analysis must compare byte for byte after relabeling worker IDs and grouping non-protocol statuses. The plan and observation hashes change when worker IDs are replaced. The expected-answer hash survives the reduction. Any additional analytical change stops release. Supply the original grade for every real packet. Omitting it only compares the private rerun with the reduced rerun.

Distribute an explicit file list. Include the canonical ledger, the reviewed scripts, synthetic tests, this note and a detached digest manifest. Publish the detached manifest through an authenticated channel. Do not copy the raw acquisition directory. Review `pins` before release. It accepts optional `main_git` and `trial_git` commit IDs in 40 lowercase hexadecimal digits and SHA-256 digests in the following fixed fields.

~~~text
registration  schedule  worker  verifier  main_ids  main_http  trial_ids  trial_http
dense_snapshot  skew_snapshot  mixture_snapshot  host_manifest  build_manifest
~~~

Only include known provenance. Missing commitments leave deployment details unbound. Complete them for research evidence where available. The reducer cannot tell a genuine checksum from some other 64-digit hexadecimal string.

## Verify a published packet

First verify the detached manifest and review the code before executing it. From the directory containing the three scripts, use a fresh output directory.

~~~sh
python3.12 -IBS pso_release.py ledger.json \
  b0ec1b27ae65245cb543b15d6f8d7ce1001c8b5c1f7a67814e3507887621b754 reproduced
python3.12 -IBS pso_release.py repeat-ledger.json \
  673159c1d9407f5c26be2a921be7b054fd0d797edc054c71be525897adac9e5b reproduced-again
~~~

The public command checks the external ledger digest, duplicate keys, canonical byte encoding, code commitments, input allowlist, reconstructed grade digest and SVG digest before writing `report.json` and `paired.svg`. A successful command confirms reproducibility. Read `gate.passed` in the report for study validity. A faithfully reproduced rejection has an empty analysis and a figure showing coverage only. Never report speedups from a failed panel.

The design has 108 scheduled workers and 864 calls. Rust measures ID return. HTTP measures receipt of complete framed response bytes. Each contrast pairs 24 calls over six blocks and four phases per API, layout and first or repeat pass. Columns reuse measurements. First follows the startup probe without dropping OS caches. Block omissions describe sensitivity. The plotted time ratio is the reciprocal of merger speedup.

## What the ledger contains

- The schedule contains blocks, positions, fixed arm, layout and API labels, and phase rotations. Each observation names a schedule ordinal. Replay generates public IDs `w000` through `w107`. Unknown observations become null markers. Repeated known observations preserve their ordering.
- Fixture commitments are ordered by query phases 0 through 3, then dense, skew and mixture graphs. Each stores a byte count and SHA-256. The 12 oracle answers bind layout, phase, 40,960 rows and the generator's canonical bag hash.
- Calls contain slot and phase, input and normalized query hashes, primary and wall times, protocol measurements, outcome, body length and body hash. Proofs retain slot, row count, layout, phase, raw body hash and typed bag hash. The file format also supports optional verification flags. The two published ledgers omit them. The bag commitment applies to this generator's two projected URI variables in order with duplicate rows preserved. It is specific to this fixture.
- Workers retain explicit measurement settings, switch state, outcome, resource counters and stop status. PID validity and the expected per-slot filename match become booleans. Replay uses local sentinels for those checks. No OS PID, filename, result term, graph content, raw query, free-text error, environment, host name, path or log is needed.
- Non-protocol status names collapse to `other` or `malformed`. No arbitrary labels pass through. Ill-typed fields may lose detail. If the reduced evidence cannot preserve merger decisions and measurements, release fails. An invalid plan or oracle that cannot be merged needs a separate reviewed incident report.
- Code, source report, public report, file and SVG hashes use SHA-256. JSON objects in this kit use sorted keys, compact ASCII and one final LF. The merger's three original canonical input hashes omit that LF. All retained commitment strings use lowercase hex.

This is an analytical replay. It does not establish trusted execution, prove binary activation, demonstrate that submitted hashes came from validated results, or recover withheld bytes. Keep the private verifier, query files, original bodies, snapshots, manifests and failure details available for authorized audit. A party able to substitute the ledger and its detached digest can rewrite the record. Independent provenance remains essential.
