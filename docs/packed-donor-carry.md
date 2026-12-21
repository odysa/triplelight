# Reusing a checked OSP boundary in POS joins

This experiment is opt-in. It changes no files on disk and performs no
extra construction. Its question is whether a single retained subject lane
can eliminate the repeated physical reads caused by misaligned borrowed
frames. Reusing overlapping inputs is an established technique. The
specific contribution under test is a local proof that makes that reuse
safe and measurable across compressed RDF orders.

## Data flow

Before, two adjacent POS references independently authenticate and decode
the overlapping OSP frame.

```mermaid
flowchart LR
    L[POS block i] --> A[OSP donor j]
    L --> B[OSP donor j+1]
    R[POS block i+1] --> C[OSP donor j+1 again]
    R --> D[OSP donor j+2]
```

After, the earlier read validates the entire ordered subject lane. An
exact successor can consume its unused suffix from the same fold.

```mermaid
flowchart LR
    L[POS block i] --> A[Check donors j and j+1]
    A --> T[Private subject lane j+1]
    A --> U[Check logical fences]
    U --> V[Publish successor metadata]
    R[POS block i+1] --> W[Check descriptor and continuity]
    V --> W
    W --> X[Read and verify donor j+2]
    X --> Y[Check order and fences]
    T --> Y
    Y --> Z[Deliver complete POS lane]
```

The disk reader chooses eligibility. A series owns a file borrow, codec,
key, one lane and a continuation. It never opens an index. The wire
module alone interprets offsets, lengths and CRCs. Every attempted
projection returns its own saved byte count, including a later decline.
There is no externally polled counter in the series. A fresh frame
probe, a new fold or a different key cannot inherit a continuation.

## Local proof and cost

Let the frame size be $B=256$, the prefix be $(p,o)$ and the first
donor start position be $0 < a < B$. A borrowed complete POS frame
contains the subject sequence

$$
D_j[a:B] \mathbin{\Vert} D_{j+1}[0:a].
$$

Its proof requires two full donors. The outer descriptor CRC, both
donor CRCs, both constant prefix columns, positive strictly ordered
subjects across the *whole* of each donor, the join boundary and the
two logical directory fences have been checked. Retain $D_{j+1}$ only
until the next projected frame. An eligible successor has logical rank
one greater, the same file, codec and key, the same $a$, and its first
donor agrees exactly with the preceding second donor in absolute byte
offset, length, row count and CRC. Under the immutable-file invariant
this is the same physical lane. The previous proof already covers its
suffix as well as its prefix. The new frame must be

$$
D_{j+1}[a:B] \mathbin{\Vert} D_{j+2}[0:a].
$$

Authenticate the second interval with the ordinary one-donor reader.
Check its complete ordered lane. Validate the combined order and both
current fences before allowing output or another continuation. A mixed
donor declines, discards the tentative lane and uses the normal checked
decoder. Corruption fails the operation. An overflow in successor
arithmetic cannot establish a continuation. Skipped ranks, partial end
frames and mismatching descriptors must take the normal path.

For $r$ consecutive eligible references, the ordinary projected path
reads $2r$ donor frames. Continuation needs $r+1$, saving the sum of
the interior frame lengths. If there are $k$ disjoint runs, the count
is $r+k$. A reader that validates each whole donor from an initially
empty fold must touch each of these distinct donors, so this is exact
for that model. It does not bound page faults or wall time. Each
descriptor still needs a positional read, even on reuse. The compile-time
bound covers both raw donors, one decoded fallback frame and the entire
continuation within the existing 22 KiB shared-frame allowance. The
posting builder and streaming filter retain their previous reservations.

The `packed_donor` trace counts only omitted projected reads. A failed
projection can save a first donor and still pay both donors again in
its ordinary retry. This preserves the mixed-input penalty. An isolated
test compares the process-wide OSP positional read counter against the
sum of distinct source-directory lengths, including a hole in the rank
sequence. It needs no packed telemetry to compute the expected count.

## Reproduction

For the implementation tests, run from the repository root.

```sh
cargo test --locked -p triplelight-storage --lib -- donor seam access::tests --nocapture
cargo test --locked -p triplelight-storage --lib packed
TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive TL_PACKED_SOURCE=all \
  TL_PACKED_GAPS=words TL_PACKED_DONOR=carry TL_PACKED_TRACE=1 \
  cargo test --locked -p triplelight-storage --lib packed -- --nocapture
python3 -B -m unittest discover -s bench/vldb/packed_study
```

Use two release directories, each with `triplelight` built with the
server feature and `wdbench-ids` from the same revision. Supply their
exact 40-character Git revisions and fresh work and output directories.
Use `--no-evict` only for a development replay with uncontrolled OS
pages. Keep the complete log and every partially completed directory on
failure.

```sh
study=bench/vldb/packed_study
RAYON_NUM_THREADS=4 python3 -B "$study/donor_trial.py" \
  "$main" "$candidate" "$work" "$results" "$main_sha" "$candidate_sha"
python3 -B "$study/check_donor.py" "$results"
```

The fixed campaign has 1,402,467 unique triples, ten builds and 17 arms
across six queries. Each of two interfaces receives a rotated and a
mirrored pass. The 408 workers yield 3,264 timed requests, including
each worker's first request. Disabled controls and the unmodified
reference binary are distinct from six matched pairs. Each pair changes
only `TL_PACKED_DONOR=carry`. Two have no borrowed frames and measure
the effect of ineligibility. Four exercise shared V5/V6 streams and
retained postings. Verify every typed result against independently
regenerated answers. A separate 288-request serial replay reconciles
logical, omitted and physical OSP byte counts. The HTTP replay disables
streaming when tracing, so its timing cannot substitute for the real
HTTP session. The verifier lists demand changes separately
from saved donor work. Report unsupported inputs, failures, residual
pages and every query-level regression alongside improvements.
