# Clock protocol and public replay

## Evidence boundary

```text
Private A119 registration -> scenario checks -> process receipts -> original analysis
                                                                   |
                                                         verified projection
                                                                   |
Public reader archive ------> schedule + normalized cell costs ----> ratios + gate

Private B126 registration -> dry proof -> timed logs and body files -> original audit
                                                                     |
                                                           verified projection
                                                                     |
Public body archive --------> phase order + matched stage sums ------> ratios + coverage
```

The private exporter checked pinned producer code and both complete registrations. It reproduced all six A119 report files byte for byte, including batch membership verification against the prepared scenarios and the private pressure-set check. B126's original verifier rechecked the dry and measured logs and body digests, then exactly reconstructed the pinned report. Registration, source and capture commitments appear in [the data index](data/index.json). The digest of that index is fixed outside both payloads in the verifier. These commitments detect changes relative to the trusted release. They do not authenticate the capture host.

A119 had one failed launch before timing. The identity assertion ran before creation of the timing directory. The operator diagnosed a different Python interpreter. A retry matched the prepared identity and completed the whole trial. The refusal has no clock denominator. There were no excluded timed processes. B126 retains all 11 completed case assignments, including all three ordinary-writer fallbacks.

The compressed JSON files omit original graph identifiers, bound terms, row positions, predicates, query keys, answer checksums, host and process identifiers, wall-clock origins, commands, source files and binaries. Public case names denote experimental assignments. The raw producer checks and independent semantic oracle are private. Public verification cannot reconstruct row-level results or the machine state. The scripts check the archived evidence offline.

## A119 reader protocol

Each of two overlapping projections has a truth preparation, then six matched blocks of three reader processes and six matched blocks of three reconstruction processes. Query blocks precede reconstruction blocks. The projection run first alternates by block. In both phases, arms A, B and C correspond to A117, A118 and Auto. The six triplets are ABC, BCA, CAB, CBA, ACB and BAC. Every arm occupies every position twice. Every directed transition within a triplet occurs twice. The order between triplets remains uncontrolled.

The two mass16 readers use identical frames with 788,992 wire and 821,376 retained bytes on compact, then 2,461,432 and 2,494,724 on expanded. Auto uses 813,982 and 815,106 bytes on compact, then 2,435,040 and 2,435,944 on expanded. All figures include the reader's label handling. This is a complete-reader comparison. It does not isolate one local navigation choice.

* **Primary work.** Each packet has 720 counts, 2,880 inclusive seeks, 960 inclusive ranges and 576 ordered intersections. Repeated anchors and both order labels stay in the denominator. A first pass is followed by auxiliary warmup and one directly timed four-pass mixture. Dividing the latter by four gives the source-order cost per pass. A separate diagnostic sums disjoint grouped primary cells after normalizing each duration by its own repetition count.
* **Additional work.** Each packet adds 480 exact probes, 54 scans capped at 64 returned rows and eight late seeks per predicate (115 compact or 116 expanded). Each full scan group emits 1,176 or 1,418 rows. Shape diagnostics repeat the existing 576 intersections under new groupings. Every reader runs a rotated list of 153 nonpressure diagnostic groups, a pressure warmup, then 24 rotated pressure cases. The lists shift by one sixth per block. Counting the initial three intervals gives 181 timed cells per reader. Warmup and shape copies have separate labels.
* **Pressure.** Per predicate and order, the selector retained up to 16 large postings with degree at most 32,768. Same-predicate candidates used those postings. Cross-predicate candidates used the top two per predicate. A ratio strictly above eight defined the skewed cross class. Each class retained one hit and one miss, maximizing smaller then larger degree with position tie breaking. Both orientations were issued. No endpoint values are included here. Identical cases may recur across projections.
* **Accounting.** The 36 readers recorded 6,516 cells with 272,268 instrumented calls per compact process and 272,330 per expanded process, totaling 9,802,764 calls including repeats. Counts repeat 128 times for empty prefixes and 16 otherwise. Edge seeks repeat 64 times. Anchor seek repetitions are 96, 24 and 12 by prefix length. Ranges repeat eight times. Intersections, pressure cases and exact probes repeat 16 times. Unbound scans repeat eight times, other scans four times. Late seeks repeat enough to reach 1,024 requests per group. Zero-duration cells disqualify the trial.
* **Resources.** Each process reports wall time, CPU components, faults, context switches and peak RSS in bytes. Reader wall includes setup, verification and supplemental work. Reader-retained bytes exclude buffers owned by the caller. Allocated output bytes represent individual generated artifacts. They do not estimate peak temporary space. Reconstruction comprises input read, decoding sorted identifiers, encoding and file write with sync. It excludes source parsing and dictionary assignment.

The independent reducer uses exact rational normalization before computing derived ratios. For each metric and control it checks six paired ratios, geometric mean, median, signed margin, wins, ratio of sums, per-unit means, maxima, omission of each block in turn and original rate accounting. Floating comparisons permit 2e-13 relative and 2e-12 absolute tolerance for alternative reduction order. Rates have the original metric's unit, which can be requests, rows or processes. Reader subgroup means are not per-call latency percentiles. Several overlapping groups describe the same observations.

### Registered reader decision

Only A118 against A117 controls eligibility. Both projections must pass all of the following conditions.

* Actual unbound object seeks must have a ratio at most 0.90. All unbound object seeks must be at most 0.95. Each must win at least five blocks.
* Mixed must be at most 1.05. Count, seek, range, join, probe, scan, late seek, reader wall, checked open and reconstruction must each be at most 1.10.
* Every nonpressure cell mean must be at most 1.5. For each of query and reconstruction the largest peak RSS may exceed the reference maximum by at most the greater of 10% and 1 MiB. Wire and retained sizes must remain identical.

A pass authorizes further measurement only. The pressure contrast, individual slow blocks and comparison against Auto remain visible regardless of this decision.

## B126 body protocol

Each case uses one process. The role, flip and trial arms are A, B and C. A recorded BCA warmup precedes ABC, BCA, CAB, CBA, BAC and ACB. Within a block the same 16 query kernels rotate by five positions for all three arms. A fresh synchronized file is written in each turn, followed by a read, checked open, all queries and release. No filesystem cache eviction is assumed. File sync excludes a parent-directory sync.

There are 231 turns, including 33 warmups. Each turn has five stage intervals and 16 kernel intervals. All 4,851 intervals remain in the archive. The 693 warmup intervals are excluded from scored pairs. The 198 scored turns perform 510,228 query operations. Each case also records six setup intervals separately. Two zero-duration companion intervals occur in the expanded donor case where there is no fixed companion. Neither enters a scored ratio.

For each target orientation there are 256 seeks, 256 prefix counts, 256 half-open range counts and nine complete 256-row windows, or six windows for the donor cases. Within a predicate, F enumerates PSO and R enumerates POS. Four combinations of orientation each have 128 mixed requests. The right-first kernels repeat exactly those pairs in reverse operand order. Thus `join_fr` mirrors `right_rf`. The 16 kernel times include response folding. The private preflight checked individual answers and physical bodies. Measured calls were checked against their aggregate response, request, hit and row counts.

Trial pays for its decision and, on decline, the full ordinary writer. Its original controls use the same sorted source slices. In ordinary cases the fixed companion is included once in combined bytes, with its one-off construction and validation visible in setup. The sparse donor cases include both bodies in every arm. Tracked writer capacities include failed work and outputs. They exclude allocator overhead, oracle, parsing and read-side buffers and do not bound process RSS.

The published primary comparison uses the median of within-block trial/control ratios. An invalid denominator invalidates that ratio. The difference of medians, median of paired differences and total difference are distinct quantities. Pipeline sums exclude setup, the fixed companion, assertions and logging. They are not process wall times. The alternative support partition and the 1.5 block threshold applied to B126 are descriptive checks added during review.

## Output reference

Choose one experiment at a time with `python3 -IB replay.py A119 --view pairs` or `python3 -IB replay.py B126 --view pairs`. Every view is tab-separated and independently checks its complete experiment before writing. Ratio classification precedes rounding. Blanks mean unavailable. Paired indices 1 through 6 always follow measured order. A119 raw labels use zero-based blocks. B126 has warmup block zero and scored blocks 1 through 6.

| View | A119 rows | B126 rows | Meaning |
| --- | ---: | ---: | --- |
| overview | 102 | 88 | Selected headline groups for every registered control |
| pairs | 2,496 | 550 | Every original comparison, signed differences, paired ratios, omission ranges |
| controls | 832 | 275 | Same candidate against both controls with strict sign reversals |
| tails | 148 | 80 | Reader cells or body metrics exceeding 1.5 in at least one block |
| coverage | 202 | 176 | Projected answer and workload counts, with overlaps |
| clocks | 6,516 | 4,851 | Reader batches or body stage intervals, including warmups |
| processes | 74 | — | Two truth, 36 query and 36 build processes |
| costs | 14,976 | — | Normalized reader costs for each arm and block |
| pressure | 144 | — | Direction, degree, answer count and cost of reader pressure cells |
| setup | — | 11 | Source, companion and verification costs |
| physical | — | 33 | Admission, capacities, image bytes and donor charges |
| support | — | 110 | Five overlapping kernel groups per case and control |

In `pairs`, sums and signed differences use the indicated unit. A119 normalized durations can be fractional nanoseconds. Sums of byte metrics across blocks are descriptive and must never be interpreted as image size or peak RSS. The `controls` view compares signs using both the original estimator and the sum ratio. In `support`, the four synthetic cases have no all-empty kernel group. Their eight missing comparisons retain zero kernels and blank ratios. The other groups include entire batches, even when some requests within a batch are empty. No table should be pooled across the two experiments.
