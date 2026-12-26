# Provenance and offline verification

## Anchors

All digests here use SHA-256. The public release has a separate commitment
from the original sealed inventories. Keep the trusted revision or these
digests outside the copy being checked.

| Object | SHA-256 |
| --- | --- |
| `evidence/manifest.json` | `0c884ca05d7b792d94a067fb146c0cdfb75d0e49740510888894b2f912003edc` |
| `evidence/pilot.json.gz` | `de8480854e60922c0589011749b8abdd4dabad30bd1cc464383af0eceb95766b` |
| `evidence/links16.json.gz` | `8c5217cae3e8b768700d4a0123e0a4e349db50b297ca341e423b291a189e6a03` |
| Public pilot, canonical uncompressed JSON | `c3f58fad14585cec3ec1d2674a5a40a540cac387307ef952903e97a56066b43e` |
| Public links16, canonical uncompressed JSON | `ab0dd586447fd9b3980c32e42352f9f92bfe4fb8cd803b272710faeba002a197` |
| Original pilot index | `2948232890b7ce983afe1d47c5f8f8727aa057f0ed2cfd7cf9e48f0e12ba2d5d` |
| Original pilot receipt | `7fdf044929a2a5c9cf56d8b386fa13cccebf435c6f06cd8d7975810681e23ce5` |
| Original links16 index | `f7bb9ae801ffbbedd65d7aed66dac3785f50b4dd9f0edbc2e2dac764d045a990` |
| Original links16 receipt | `550b2aebdc1a17242385bdfa94c2f938c5b63cac597b5607522e0ac21f6ed609` |
| Combined historical endpoint output | `08bcdec4f67d51bae06bccc230fc6c99526255f8960aed44a3d1000be6fb6bda` |

Q67 records source revision `a95d90d391b1e7301bb6f389ec0053b24130f59e`.
The original provenance includes the same program pins for both arms and
schedules. The public manifest also gives the ordered 39 JAR basenames
and digests, Java executable and JDK release digests, classpath file
digest, collection Python version, wrapper digests, helper digests and
schedule. The Jena digest below identifies its launcher.

| Program or frozen source | SHA-256 |
| --- | --- |
| Engine | `b9124848e18129df4735caefe95c33ff142ecab4714a9d3a4d5dee324170c833` |
| Embedded lifecycle driver | `9511dfeb40243f841107e920b37ee1ad90cf487efa6c93f575d3640558af5ce8` |
| Jena launcher | `7c181bf1f1682e237d6fbc30b96f040dd2424cb5a98eea77bf3b63462a8aac35` |
| `frozen/lifecycle_receipt.py` | `334e0244c9144d17a2f977abad4de594d25a86a9f1982094807a6c1c34bb087a` |
| `frozen/lifecycle_tail.py` | `70010fb76bdd0d539521fe1920d4a98221bfd0432ccf808db0994086d794e4d0` |
| Original `wal74.py` | `7a6088299574aec6c9244c65bbf07d290411c67f536092d8d4708b5bfa7e3e84` |
| Original `endpoints.py` | `cf9c6824eb02eb4d457ccde1ff8e3036a6d5d7846677421ec863e7b0c2a5ea88` |
| `frozen/gates.py` | `3e79aa5d58e8c2920f15a02f8aa54d7d6109febd04c8292a99160833085b26cb` |

## Public replay

`replay.py` verifies the pinned public manifest, compressed archives and
decoded payloads. It reconstructs the original index and schedule encodings
(sorted JSON with two-space indentation and a final newline), and checks
the revision, program, collector, settings, pseudonymous boot and order
bindings. The pilot used `triplelight-lifecycle-v2`. The linked schedule
used `triplelight-lifecycle-links-v1`. The compatible receipt verifier and
tail reader are the exact files from the historical two-schedule replay.
The pilot's earlier producer and verifier digests remain in its own
manifest entry.

These checks reconstruct the source graph hashes, both query texts, update
stream, reference answers, engine answer bags, process schedules, driver
TSV hashes, worker and reader clocks, update counts, WAL length, statistics
origins, store generations, file lengths and all latency windows. Linked
archives also bind four 24-byte active index headers, including row counts
and block size. Headers cannot prove the contents of every stored link.

`frozen/gates.py` retains the reducer in `wal74.py` lines 132–197 and the
checkpoint routines in `endpoints.py` lines 30–62 with local imports. The
wrapper passes the historical threshold of 300. The verifier's internal
100-sample summaries and lifecycle `qualified` flag alone never authorize
a tail comparison. Both schedules must reproduce their own original
coverage and reduction hashes, including the pilot's withholding reasons.
A combined run additionally checks every byte of the original endpoint
output. Inside that file `receipt_sha256` always denotes the historical
archive. `summary.json` separately identifies the public archive.

For optional inspection of the complete synthetic fixture, this command
recreates the two N-Triples graphs, query files and updates in a new
directory. Normal replay only streams the bytes into a digest.

```sh
python3.12 -B -W error -m frozen.lifecycle_receipt inputs evidence/links16.json.gz linked-inputs \
  --sha256 8c5217cae3e8b768700d4a0123e0a4e349db50b297ca341e423b291a189e6a03
```

## Re-export from sealed originals

Only a custodian with the original two inventories needs this command.
Use a fresh destination outside both inputs.

```sh
python3.12 -B -W error export.py --pilot PILOT --links16 LINKS16 --out public-copy
```

1. Verify each external index pin, exact inventory and file digests,
   including collector output. Match the schedule to the launch plan and
   all before/after provenance. Require an identical boot string in both
   provenance records, the execution record and the original receipt.
2. Parse the boot UUID to 16 network-order bytes. Compute SHA-256 over
   ASCII `triplelight.lifecycle.boot.v1`, one zero byte and those 16 bytes.
   Take the leading 16 digest bytes, set the high nibble of byte 6 to
   8 and the two high bits of byte 8 to binary 10 (zero-based). Render as
   a lowercase hyphenated UUID. This deterministic context-specific tag
   preserves boot equality across schedules, with 122 digest bits.
3. In the canonical uncompressed receipt, replace exactly the single boot
   value. Assert that no other byte changed. Retain all raw sample times,
   statuses, indexed response dictionaries, Jena responses, clocks,
   statistics, timestamps, generic operating system string and CPU count.
   Replace the corresponding identifiers in the public execution and
   provenance projections. Keep one copy of the matching before/after
   provenance, omit the executable path and reduce the Python build
   string to its version. The launch command, environment, raw collector
   and standard streams remain private. The public index retains their
   original file commitments.
4. Compress with gzip level 9, empty filename and zero modification time.
   The exporter reports compressed digests and checks the full projected
   manifest against the public pin. That manifest binds the decoded
   canonical payloads independently of zlib's choice of compressed bytes.
   The shipped replay also checks its specific gzip byte streams.

Public verification requires neither private inputs nor installed
executables. It cannot independently recover the original boot identity,
inspect omitted files, attest that the collector ran the pinned binaries
or validate the host measurements against the original machine. Re-export
with the private inventories is the additional check on the projection.
