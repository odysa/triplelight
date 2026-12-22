# Exact cost of sharing POS ranks while retaining a boundary frame

Retaining a frame changes which ranks should use references. On
the [1.25B-row journal](pos-wd-holdout.md), at one sweep per
stored copy and 64 B per request, repricing all choices for full
retention improves the modeled score by **168,726,792 B
equivalents** over keeping the earlier heavy placement. Of that,
**56 B** comes from solving the primary request cuts exactly.
The remaining 168,726,736 B comes from the simple multiplicity
change. The exact solution stores 705,064,586 fewer payload bytes
but requests 493,749,634 more bytes and makes 665,440 more calls
than the earlier heavy placement with the same retention.

The new [suffix algorithm](pos-wd-cut-proof.md) is useful here
as an oracle. These results give little reason to embed its search
in a writer. They give a reason to measure the boundary-frame
policy before pricing an index. These are offline costs, with no
observations of build throughput, read latency or query completion.
The [protocol](pos-wd-cut-protocol.md) records the earlier exposure
and first attempt's memory failure.

## The seven fixed layouts

The [previous analysis](pos-wd-carry.md) had exact full-sweep
bytes and bounded full-sweep requests. This replay counted
requests by scanning forward with separate free capacities
and by independently packing the full-retention runs backward.
All seven counts agree. Primary savings never cover the donor
requests. The following totals are relative to full retention for
**every** comparator. Only primary bodies and complete donor
requests enter the read model.

| Placement | Read bytes | Primary calls saved | Donor calls | Total calls |
|---|---:|---:|---:|---:|
| Inline | 4,546,970,882 | 0 | 0 | 3,224,507 |
| Unpriced | 5,960,508,743 | 555 | 1,935,431 | 5,159,383 |
| Light | 5,276,375,905 | 555 | 1,139,745 | 4,363,697 |
| Heavy | 4,554,537,870 | 15 | 23,486 | 3,247,978 |
| High call | 4,547,484,762 | 5 | 4,732 | 3,229,234 |
| Light transfer | 5,308,483,156 | 555 | 1,172,740 | 4,396,692 |
| Transfer | 4,582,604,772 | 40 | 74,004 | 3,298,471 |

The aggregate bounds contained every observed pairwise difference.
The exact breakpoints across the seven fixed placements are below.
Each previously certified interval is contained in the corresponding
observed interval, which in turn lies in the earlier outer interval.

| Sweeps per thousand | Optimal placement at integer call price in bytes |
|---:|---|
| 100 | Unpriced 0–6,827, inline ≥6,828 |
| 1,000 | Unpriced 0–21, transfer 22–28, heavy 29–291, high call 292–473, inline ≥474 |

Every possible reference set shortens no more ranks than unpriced
sharing. Thus even under an arbitrary alternative selection, primary
savings in the full sweep cannot exceed 555 calls. Each descriptor
requires one donor call. A strict requirement to avoid *any* increase
in calls would leave room for at most 555 shared ranks. That alone
caps storage savings at 3,412,695 B using the maximum legal 6,149 B
per reference. The approximately 1.46 GB unpriced saving is far
outside that envelope.

## Reoptimizing the reference set

`H` keys are grouped with uniform random phase. `Full` is an
uninterrupted sorted sweep retaining only the final decoded frame.
Each price uses the earlier arm's `(q,c)` pair. Heavy uses
`(1000,64)`, high call `(1000,256)`, light `(100,256)`, transfer
`(1000,0)` and light transfer `(100,0)`.

**Repricing gain** compares the exact solution to the named earlier
placement, both using the specified `H`. **Cut gain** is the part
of that improvement beyond the local expected-multiplicity selector.
These gains are byte equivalents. Extra cut descriptors count
references added to the local rule in one optimal witness. Cost
ties may have other witnesses.

| Price | H | Exact references | Repricing gain | Cut gain | Extra cut descriptors | Peak labels forward / reverse |
|---|---:|---:|---:|---:|---:|---:|
| Heavy | 1 | 23,492 | 56 | 56 | 6 | 6 / 6 |
| Heavy | 2 | 23,635 | 15,452 | 28 | 3 | 24 / 6 |
| Heavy | 7 | 24,638 | 118,800 | 37.71 | 6 | 22 / 6 |
| Heavy | Full | 688,928 | 168,726,792 | 56 | 6 | 6 / 6 |
| High call | 1 | 4,735 | 412 | 412 | 3 | 16 / 16 |
| High call | Full | 482,812 | 64,182,606 | 176 | 4 | 17 / 16 |
| Light | 1 | 1,139,745 | 0 | 0 | 0 | 1 / 1 |
| Light | Full | 1,935,431 | 755,076,384.6 | 0 | 0 | 1 / 1 |
| Transfer | Full | 798,316 | 213,274,080 | 0 | 0 | 1 / 1 |
| Light transfer | Full | 1,935,431 | 745,854,864.3 | 0 | 0 | 1 / 1 |

The independent heavy and high-call cuts recover 56 and 412 B of
their respective 1,792 and 9,728 B omission bounds. Even those
small improvements illustrate the tension in the objective.
With independent keys the exact heavy cuts save 3,230 B more
storage than local selection. They cost 2,918 more read bytes
and four extra calls, a net gain of `3230 − 2918 − 4 × 64 = 56`.
At zero call price the local and exact scores coincide as required.

Against inline with the **same** grouping, the exact heavy choice
has the following changes. Rows with a partial batch size report
expectations. Seven-key values are rounded.

| H | Stored bytes saved | Extra requested bytes | Extra calls |
|---|---:|---:|---:|
| 1 | 15,271,124 | −42,365,575 | 292,266 |
| 2 | 15,394,463 | −17,304,739.5 | 158,102.5 |
| 7 | 16,289,622 | +1,247,297.6 | 63,260 |
| Full | 720,332,480 | +501,316,622 | 688,911 |

Consequently the reversal survives reoptimization at both tested
sides. These four cases do not establish a unique crossing for the
entire family of reoptimized plans. The earlier proof of the first
crossing applies to the fixed heavy placement.

## Work, control and refusal accounting

Of 369,686,747 keys, 290 span more than one all-inline capped
request. Their total body mass is 320,148,578 B, below the
`2NC = 580,386,816` bound. Their 272 intersecting components
cover 779,092 of 4,896,750 ranks, or 15.91%. Only these ranks
need joint optimization. The longest component has 147,576 ranks.
The whole sweep still requires decoding the journal and deciding
the other ranks independently.

Across ten settings the forward search evaluates 38,283,128
proposals and the reverse search 33,320,626. The largest live
frontiers hold 24 and 16 labels respectively. The reverse witness
tape reaches 2,057,590 B. A larger theoretical reduction does not
imply a large advantage on these data. Each search agrees with
the other and with explicit repricing of the recovered choices.
Across six public development journals, all 60 local choices
already achieve the exact optimum. Five of those journals have
no active region. The [927-rank tie](pos-order-bound.md#a-realizable-nearly-tight-example)
and a tiny instance below the half-cap condition retain known
nonzero gaps as positive controls.

The [initial attempt](../bench/results/vldb-pos-wd-v1/cut-attempt.json)
stopped above the 120 MiB process limit at 140,951,552 B. Its
post-case guard detected the excess after the first price case.
The [second attempt](../bench/results/vldb-pos-wd-v1/cut.json)
reused the validated arrival buffer for selection and trace storage.
All common counters and both overlapping choice hashes match.
Peak RSS was 96,944,128 B, independently confirmed by the parent
process. The worker reported 138.00 s elapsed, 137.33 user and
0.20 system seconds for all ten cases with both solvers. Each run
used a single low-priority Python 3.14.5 process on shared Darwin
arm64. These values characterize diagnostics, with no controlled
machine timing claim. The guard checks peak resident memory at
stage boundaries. It cannot prevent a transient overshoot.

## Verification

The public [checker](../bench/vldb/packed_study/wd_cut_check.py)
validates both captures, the old upper and lower intervals, exact
integer breakpoints, registration, budgets and score arithmetic.
The [compact report](../bench/results/vldb-pos-wd-v1/cut-report.json)
uses arrays of repricing gain, cut gain, additional descriptors,
forward peak and reverse peak. Gains there are integer numerators
in units of `1/(1000h)` for `h=H` or `h=1` on full sweeps.
The full receipt orders bytes and calls as independent, full.
Each commitment hashes a byte per rank, one for a selected
descriptor and zero otherwise. No vector of decisions, journal
or RDF identifiers is published.

```sh
p=bench/vldb/packed_study
python3 -B "$p/wd_cut_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_carry_cuts test_wd_cut_worker test_wd_cut_receipts
```

Recomputing rank-level optimality requires authorized access to
the [original journal](pos-wd-holdout.md#reproduction-and-retention).
Use worker `6fded9ecd22badaa3d625e2de29a710993391c3b` or its
byte-identical files in this release, with a fresh output path.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/wd_cut_worker.py" "$s/journal/frames.gz" "$r/again.json"
python3 -B "$p/wd_cut_check.py" --compare "$r/again.json"
```

The first worker was frozen at `578f6798f7e8c73e1924e19849cd00fdc4d6ed68`.
The same worker command on that source addresses the initial run.
Allocator-dependent RSS and interruption points can differ.
The replay compares logical hashes and prices on successful runs
within the protocol budget.
