# Reduce read amplification on compressed label streams

The [original point study](../incidence-coarse-probes-01/README.md) exposed a storage tradeoff. Removing a full inverse saved file bytes, but locating one answer could read an entire compressed block. This follow-up reused exactly those arguments. On the 763 requests over forward labels and hot tags, **direct bounded-window operations cut requested bytes 74.32%** relative to the original coarse reader, without adding storage. The result still used 5.39 times the bytes of the byte-tight SEG control. A sampled inverse narrowed that gap to 1.50 times at an additional 22,395,734 stored bytes.

These are Python logical-read counts. No time, throughput, physical device traffic, cache state or engine behavior was measured. The algorithms were designed after seeing the first study. This is a diagnostic replay on the same observations, with no held-out test or novelty claim.

## Paired results

The primary comparison fixed before the new run was `window` versus `coarse` on F and H. F stores forward labels. H stores two-bit tags and a cold tail. All 391 requests on local inverse slots (I) remain unchanged controls. The [receipt](evidence/receipt.json) records 4,616 matching candidate answers over 1,154 requests, including 248 negative cases. The side file was built for **all** eligible predicates in the graph.

| 763 F/H requests | Bytes read | 4 KiB pages | 16 KiB pages | `pread` calls | Extra stored bytes |
|---|---:|---:|---:|---:|---:|
| SEG control | 728,691 | 13,166 | 9,746 | 40,933 | Separate source image |
| Original coarse | 15,296,964 | 14,705 | 9,376 | 40,484 | 0 |
| `point` | 7,047,703 | 12,782 | 8,857 | 36,340 | 0 |
| `window` | 3,928,193 | 11,380 | 8,090 | 30,525 | 0 |
| `grid` | 1,090,657 | 11,266 | 8,405 | 30,216 | 22,395,734 |
| `large` | 1,188,919 | 11,040 | 8,208 | 30,153 | 22,395,734 |

Each request uses a fresh reader. Bytes count all returned data, including repeated fetches. Pages are deduplicated within each file and request, then summed. The same page number in two files costs two pages. File admission, construction and query reads are separate. [All paired costs](evidence/paired.tsv), [original strata](evidence/summary.tsv) and [extra contrasts](evidence/contrasts.tsv) retain regressions. `less`, `same` and `more` in the original summary compare to coarse. The worst signed increase is the maximum of `(difference,frame,request)` in lexicographic order.

* **Windows.** Against coarse, `window` used fewer bytes 556 times, tied 197 times and used more 10 times. A missing pair in frame 775 cost 3,013 extra bytes. Calls increased on 108 requests. The 166 short counts and fixed-center stars consumed 475,004 bytes on `window` and 171,125 on `grid`, versus 218,926 on SEG. Only two were cross-predicate stars and both were more expensive than SEG on `grid`.
* **Inverse access.** Of 121 F/H POS points, 82 requested the first or last row. The sampled inverse used 68,291 bytes for those endpoints versus 57,902 on SEG. On the 39 interior requests, 103,375 versus 27,586 was a 3.75× penalty. The 41 occurrence selects sampled by PSO slot and the 41 sampled by label cost 4.04× and 5.83× SEG respectively.
* **Side-file tradeoff.** Against `window`, `grid` increased 4 KiB page counts 184 times and 16 KiB counts 224 times. Total 16 KiB pages rose 3.89%. Compared with `grid`, the `large` guard used fewer 4 KiB pages on 90 requests and more on none. It increased bytes on 84 requests. It pays the same storage cost.
* **Remaining bottleneck.** I alone still cost 10,068,003 bytes versus 377,287 on SEG. Including it, `grid` used 11,158,660 bytes versus 1,105,978 on SEG, a 10.09× ratio. The 62 selected frames overrepresent large predicates. These ratios describe this query mix.

## Why the operations work

[Point access](archive/probe.py) locates an object's monotone count record from the nearer boundary of its group. Neighboring degrees determine skipped record lengths. For a strict integer axis, subtracting the packed slope 0 or 1 leaves a nondecreasing sequence, so a page's minimum residual identifies its first key. This optimization applies to posting ends and object IDs. Subjects can repeat. Rank uses the shorter side of a block with known mass, and select scans from the nearer occurrence rank. A packed XOR followed by an OR over exactly one field width identifies matches at field starts.

`window` adds direct counts, membership and selection on a clipped outer interval of at most a block's length. In H the zero tags in the interval map in order to a contiguous cold subrange. One boundary rank and the zero count give both endpoints. For a fixed center with `m` matching outer slots and `d` inner neighbors, there are `md` ordered answers including self-pairs. For `k<md`, quotient and remainder by `d` locate the two occurrences. A zero count or past-end rank needs no select. Longer intervals fall back to rank operations. No unknown-center join is inferred.

[Grid construction](archive/grid.py) samples each label's inverse on every F/H frame with more than 512 edges. Given label ordinal `x` and posting interval `[a,z)`, its sample interval is

```text
[2x + floor(a/64), 2(x+1) + floor(z/64)).
```

These intervals abut and total `2g+floor(n/64)` fields for `n` rows and `g` objects. With `d=z−a` and `c` samples, field `t` stores the PSO slot of occurrence `floor(t(d−1)/(c−1))`. Both endpoints occur, even for a singleton. Since `c−1 ≥ 1+floor(d/64)`, successive occurrence ranks differ by at most 64. At most 63 occurrences remain inside a bracket. Their physical slot span can still be arbitrarily wide. A posting with a single matching slot in an otherwise uniform block illustrates the underlying problem. The block histogram is unchanged as the match moves, so a deterministic field-by-field search without positional advice can be forced to inspect every slot but one.

The [builder account](evidence/build.json) charges 64 header bytes, 68,840 offset bytes, 21,468,662 slot bytes and 858,168 bytes for extra H cold-prefix cuts. Including the [coarse image](../incidence-coarse-01/README.md) gives **4,837,335,662 bytes**, 3.85885 per numeric triple. `large` skips advice when the largest possible block payload fits in 8 KiB. The builder visited 316,030,989 eligible slots in 559 frames, requesting 419,477,427 bytes in 57,440 reads. Its maximum integer-array payload of 8,623,060 bytes excludes interpreter overhead and buffers. At the observed difference of 2,837,536 bytes between `window` and `grid`, the construction reads alone equal roughly 148 repetitions of the F/H request mix. This arithmetic excludes writes, validation and caching.

## Public replay

Use standard CPython 3.12 or 3.14 from this directory with sibling [probes](../incidence-coarse-probes-01/README.md), [acquisition source](../incidence-coarse-source-01/README.md) and [results](../incidence-coarse-01/README.md). Override locations with `--probes`, `--source` and `--results`. No graph or compiler is required.

```sh
PYTHON=python3.12 ./verify.sh
PYTHON=python3.14 ./verify.sh
```

[The audit](audit.py) joins requests by frame and ordinal and rebuilds all strata, directions, worst cases and region totals. Row zero of [the charge details](evidence/charge.tsv) refers to the first data row of the paired ledger. Base headers and directory costs are shared with the earlier coarse observations. `hint_` columns charge side reads. [The checks](tests.py) exercise 19 mutations and sample-spacing boundaries. The full layout determines grid size and array requirements. Axis traffic and builder call counts remain recorded observations.

No raw IDs, arguments, answers or image contents are distributed. Public replay checks the recorded success conditions and accounting. Verifying answers requires the two private ledgers. The following command checks the exact original ledger hashes, paired arguments, ordered results and charges without opening either image or the grid.

```sh
./verify.sh --control "$PROBE_RESULTS" --holder "$LABEL_RESULTS"
```

## Repeat the exact acquisition

Use immutable images and keep staging, inputs and outputs separate. Obtain `PROBE_RESULTS` using the earlier probe kit. `CONTROL_SHA` is the separately recorded digest of its `receipt.json`. The original seal is `440523bad3a7cab2fc3a26f5c468ecd369014d6cc16a128e76b5003ff378ed85`. Use a fresh workspace outside the releases. The native miniature check uses an existing acquisition build's `tests` directory.

```sh
set -eu
export PYTHON=python3.12
work=$(mktemp -d)
./verify.sh --control "$PROBE_RESULTS" --control-seal "$CONTROL_SHA" --stage "$work/tools"
sh "$work/tools/labels/verify.sh" "$NATIVE_BUILD/tests" "$work/tiny"
"$PYTHON" -IBS -Werror "$work/tools/labels/measure.py" real --grid \
  "$work/tools/control" "$COARSE_RUN/image.coarse" "$work/trial"
```

Staging restores the [original ten files](archive/SHA256SUMS) under `labels`, the original probe code under `accessmatrix1087` and its reader under `coarse1079`. The historical code requires the original control receipt. When `--control` accompanies `--stage`, the tool constructs a private historical control view only after the input ledger and all tables match the historical hashes. It combines those unchanged outputs with the original registration and receipt. `control-view.json` records both seals. This preserves a fresh native registration separately when its host metadata differs. Omit `--control` to restore only code and schedules.

The real command hashes the full coarse image and writes a new grid. Reserve 64 MiB free for the trial. Keep failures and use a fresh path on retry. Record its printed receipt digest as `TRIAL_SHA`. The first audit below also hashes the side file. The second independently checks the historical ledger projection.

```sh
"$PYTHON" -IBS -Werror "$work/tools/labels/measure.py" audit \
  "$work/tools/control" "$work/trial" "$TRIAL_SHA"
./verify.sh --control "$work/tools/control" --holder "$work/trial"
```

| Commitment | SHA-256 |
|---|---|
| Original tool inventory | `87906d305dccda4917c11baefabd4c57fe231471a845594e3842f92c83bcc1e8` |
| Label trial receipt | `882c9174280bc3d816e07207d00d2ee0de41c6657defa4039ae866fe6253868a` |
| Private ledger | `8a9d759e517e0db09bbe86b75400881bd4cd9e82d83267e85e31d1154a8fe147` |
| Grid file | `0fb59811941f10dfc04679ca73f64cfbaada3e04ac1125b066625c1eb0866297` |
