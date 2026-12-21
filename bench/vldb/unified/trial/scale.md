# A registered 100M projection of the mapped WDBench store

The input is the fixed 1,253,567,798-triple derived graph, with one language
and 54 IRI substitutions. The six source hashes live in [scale_feed.py](scale_feed.py).
The two full traversals certify the SPO and POS stream lengths, monotonicity
and construction bounds. The query experiment below uses a **100,000,000-row
systematic projection**, retaining each original global ID. It cannot establish
throughput on the entire graph. A rank sample ordered by subject can break
paths, split high-degree stars and substantially change predicate skew.

```mermaid
flowchart LR
  subgraph Before
    File[Small SPO dump] --> Python[All tuples in Python]
    Python --> Panel[Single mixed packet]
  end
  subgraph After
    Store[Native store] --> Feed[Two ordered passes]
    Feed --> Counts[Full grammar census]
    Feed --> Rows[Systematic SPO projection]
    Rows --> Builder[Eleven isolated layouts]
    Rows --> Witness[Two-pass posting oracle]
    Rows --> Whole[Independent tuple sort]
    Builder --> Image[One image per launch]
    Witness --> Narrow[697 targeted requests]
    Whole --> Broad[58 broad requests]
    Image --> Narrow
    Image --> Broad
    Narrow --> Check[Replay by launch and phase]
    Broad --> Check
  end
```

## Commitments

For original rank `i` starting at one, retain the row when
`floor((i k + floor(n/2))/n)` increases, with `k=100000000`. The SPO
feed writes exactly 2,400,000,000 bytes. Its SHA-256 must also match the
complete SPO answer from the reference sorter. POS uses physical `P,O,S`
tuples without sample arguments. The census charges a 65,536-row
soft batch for SPO and no batch argument for POS.

The [design](scale_policy.py) fixes 17 draws with replacement, seed 21764.
For each sampled `(s,p,o)`, keep the entire SP, PO and SO postings. Keep
all `(x,p,*)` for every `(s,p,x)` from these SP postings in the second
pass. This includes every witness for `(s,p,x),(s,p,y),(x,p,y)`.
No other triple can affect the six two-field prefixes, lower bounds, bounded
ranges, three neighbor directions, intersections, corresponding counts,
two-or-more-bound scans and membership probes. The high-bit probe retains
the same SP. Exceeding 3,000,000 distinct witnesses aborts the reference
step. There is no resampling. This yields 41 × 17 = 697 targeted requests.

Separately, [the Rust reference](../production/src/bin/reference-scans.rs)
sorts all tuples by each of six keys and consumes the **original** fields
in order. It also returns all one-bound groups in the last matching order
under the contract. Six complete ranges, the wildcard scan and 3 × 17
one-bound scans form 58 further requests. The wildcard occurs once even if
the first anchor is drawn repeatedly. On the second launch we reverse both
the layout order and this broad packet. The targeted packet keeps its order.
The two packets share the same serialized image. A validated build remains
eligible for its broad packet even on a targeted query timeout. A corrupted
build or unparseable receipt cannot be reused.

Each build starts in a new process after checking zero resident pages for
the SPO file. Proof, cold and warm query batches also use independent
processes. The proof requires SHA-256 and counts for **each** ordered
answer. Timings use the same field consumer without hashing and must
match the fold, count and scalar. Cold and warm refer only to verified
file pages at process start. Opening an image can read the entire file.
These are not cold-per-operation claims. A failed proof cancels the timing
phases for its packet. Preserve a partial prefix, signal or refusal without
counting it as a successful batch.

The process address-space limit is 24 GiB. The targeted phases have 360 s
each. Broad phases have 180 s each. Each full native feed has 1,800 s.
The offline sort has 1,200 s. Disk allocation under the child's scratch
directory is sampled every 10 ms during builds, excluding the persisted
image. Treat this peak as a sampled lower bound. Report constructor time
beside end-to-end build time including row loading and persistence. A–G
are relation costs on common IDs. The 100M layouts have **no private
dictionary**. Only the separate source census includes the production
dictionary and manifest. No projection bytes are divided by the full
graph size. Treat equal-size images as potentially different until their
hashes match.

## Running

Use Linux x86-64 with 4 KiB pages, Python 3.11 or later, Rust 1.100.0 and an
exclusive measurement window. Keep the input store outside the fresh output.
Build the tools in a common directory. The historical target suite uses
`a44025e88490064349b08208b640163865b54dde` for the feed, census and
relation worker and adds the independent reference sorter from
`f2ae4bd9fbd9722c66d46147941b50b78532f9cb`. Exact release hashes and
the boot identifier are recorded separately.

```sh
cd bench/vldb/unified/trial
export CARGO_TARGET_DIR="$PWD/target"
cargo build --locked --release --features fiber
cargo build --locked --release --manifest-path ../production/Cargo.toml --bin production-feed --bin reference-scans
suite="$CARGO_TARGET_DIR/release"
rustc +1.100.0 --edition=2021 -D warnings -O ../radical/study/fixtures/census.rs -o "$suite/census"
RELATION_TRIAL="$suite/relation-trial" REFERENCE_SCANS="$suite/reference-scans" python3 -B -m unittest test_matrix test_scale test_scale_feed
bash scale_linux.sh "$suite" "$store" "$fresh_root"
python3 -B scale_feed.py "$fresh_root" --replay
python3 -B scale_run.py replay "$fresh_root"
```

The [launcher](scale_linux.sh) records all planned starts before the first
feed and binds the concrete input, oracles, host and binary before launching
a layout. `matrix.json` and `scan-results.json` count attempted, invalid
and unstarted layouts. An independent grouping ablation builds the same
role image eight times in mirrored order using four constructors, checking
exact bytes against the first ranked build. It is excluded from both
query denominators. Keep traces and failures when the driver returns
nonzero. The small rehearsal substitutes page observations and process
limits. Only the actual Linux measurement supplies page residency.
