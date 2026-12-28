# Six WDBench queries under six path-reduction settings

Three expensive requests motivated three specialized operators. Running
them together reduced summed latency on those **three selected requests**
in every block. **First-pass controls regressed** on both interfaces.
All 864 timed calls matched the two recorded reference checks. This panel
measures these six cases on one store. It cannot estimate a full-corpus
speedup or establish which settings should be enabled by default.

## Reproduce the tables

Use Python 3.12 or later with the standard library, from this directory.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test
```

Add `--output NEW_DIRECTORY` to expand the paired observations, all block
and omission results, sensitivity calculations, summaries and TSVs. The
default command reads the package without writing files. It checks the
schedule and both diagnostic outcomes, recomputes the estimates, verifies
integer fields exactly and allows rounding differences in floating point
fields (relative tolerance 1e-12, absolute 1e-14). The self-test rejects
ten alterations to records, admissions, ordering, clocks and worker state.

## Main divided by all

Within each block, divide the main sum of native durations by the all sum
on the same queries. The ratios below are geometric means of the six block
ratios. Above one favors all. The omission range drops one block at a time.
The last column counts controls on which all took longer, with strict
slowdowns above 1.5× in parentheses.

| Interface | Pass | Three targets | Omit one block | Three controls | Omit one block | Slower controls |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Embedded Rust IDs | First | 40.08364 | 38.62687–41.61360 | 0.93873 | 0.90644–0.97226 | 11/18 (4) |
| Embedded Rust IDs | Repeat | 67.01278 | 66.29176–67.67484 | 1.16453 | 1.10508–1.24666 | 2/18 (1) |
| Loopback HTTP | First | 33.79448 | 32.83458–34.82769 | 0.95608 | 0.94242–0.96491 | 12/18 (1) |
| Loopback HTTP | Repeat | 62.42124 | 61.91742–63.07249 | 1.14829 | 1.12840–1.16681 | 2/18 (0) |

Each of the four target comparisons won six blocks. All 18 pairs per
comparison were more than 1.5× faster. The largest first-pass control loss,
on `paths/10`, went from 1.915 to 7.023 ms in the embedded interface. The
repeat control loss above 1.5× was on `multiple_bgps/677`. Controls can
inherit changes in page residency and earlier work within a process.
These observations alone do not identify the cause.

### Attribution

The first three columns compare the trial with its flag absent against a
single enabled operator on its designated request. Main/unset compares the
two builds with the flag absent. Unset/all isolates the requested combined
setting on the three targets within the trial build.

| Interface | Pass | Chain on 216 | Power on 222 | Group on 213 | Main/unset | Unset/all |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Embedded Rust IDs | First | 2517.41761 | 43.80919 | 16.13153 | 1.00821 | 39.75739 |
| Embedded Rust IDs | Repeat | 4306.56124 | 95.91810 | 21.47228 | 1.00985 | 66.35930 |
| Loopback HTTP | First | 1199.50522 | 34.55292 | 14.88676 | 0.99756 | 33.87725 |
| Loopback HTTP | Repeat | 3602.05527 | 83.17847 | 20.52851 | 0.99436 | 62.77530 |

Different operators contribute at different scales. Dropping `paths/216`
still leaves main/all ratios of 24.22144 and 30.45264 for embedded first
and repeat passes, and 20.78044 and 28.69190 for HTTP. These are descriptive
subsets of the same selected cases.

### Whole-session resource use

Rates count 72 verified responses per interface and arm over six sessions
including both passes, startup, checking and teardown. The outer interval
also includes supervisor overhead. Peaks are maximum observed worker
cgroup charges including file pages. They cannot isolate operator heap use.

| Interface | Arm | Inner requests/s | Outer requests/s | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| Embedded Rust IDs | main | 0.05112 | 0.05108 | 10082.60 |
| Embedded Rust IDs | all | 1.47051 | 1.43471 | 4286.49 |
| Loopback HTTP | main | 0.05187 | 0.05182 | 10138.86 |
| Loopback HTTP | all | 1.43788 | 1.40072 | 4319.51 |

[Latency](tables/latency.tsv) reports nearest-rank p50, p95 and p99 for
all arms over 36 calls per interface and pass. Here p99 is the maximum.
[Throughput](tables/throughput.tsv) gives both session intervals and peaks.
[Comparisons](tables/comparisons.tsv) contains 576 comparisons over twelve
arm pairs, twelve case subsets, two interfaces and two passes.
[Regressions](tables/regressions.tsv) lists all 583 slower pairs out of
1,728, including 35 strictly above 1.5×. These pairs reuse calls across
comparisons. The strict flag tests twice the candidate duration against
three times the control duration with integer arithmetic.

## Scope and conditions

- The measured baseline commit was `d94f7a5afe4982f8903a14f231c12c4370e32341`.
  The trial was `6b474b5218b08c1a2e08d0c723745edd545eda6b`.
  [Experiment metadata](experiment.json) pins both source trees. Main
  used the baseline. Unset, chain, group, power and all used the trial.
  `TL_PATH_REDUCE` was absent on main and unset, and matched the arm name
  on the other four. Each session used a fresh worker.
- All arms ran on Linux within one boot, on one immutable mapped store
  with 1,253,567,798 triples in six files totaling 26,451,598,094 bytes.
  Eight logical CPUs were visible. Workers used four Rayon threads, a
  12 GiB cgroup without swap, a 6 GiB cache and a 1 GiB query budget.
  The query deadline was 60 seconds plus two seconds of supervisor grace.
  Startup had a 300-second limit. Response caps were 100,000 rows and
  32 MiB. There were no timed failures, retries or unissued calls.
- The targets were the three most expensive common matches in earlier
  sweeps. `paths/216` has a required first edge, `c2rpqs/222` has finite
  alternative multiplicity, and `paths/213` repeats middle-key probes.
  Controls were fixed by structural class and seeded digest order from
  previously verified, comparatively short requests. They were
  `multiple_bgps/677`, `paths/10` and `c2rpqs/117`. Selection on past
  cost limits generalization and permits regression toward the mean.
- The available V3 reference covered 1,249 of 2,658 query identities,
  leaving 1,409 without this reference. All six selected cases had V3
  coverage. Comparison checked typed result bags, including duplicates
  and unbound cells, and agreement with fingerprints from 22 earlier
  sweeps. The public replay checks recorded decisions. It cannot rerun
  the queries or independently verify the underlying answer contents.

## Order, clocks and diagnostics

[The schedule](schedule.json) has twelve diagnostic and 72 timing sessions.
The replay rebuilds the two six-row Williams squares for arm order and
query order using the ASCII seed `wd-path-reduce-152-r1`. Each label
occupies each position once, and each ordered pair of different labels
occurs once as neighbors within a row. Both orders are reversed for HTTP.
The interface that starts each block alternates.

The first pass, named `cold` in the records, follows eviction of the six
store files and a zero resident-page check before startup. Startup and
earlier calls can warm pages. The repeat pass reuses the same worker
and order without eviction. The embedded native interval includes parsing,
planning, execution and ID visitation. Typed export is checked separately.
The HTTP native interval spans a fresh loopback POST through the last
response byte. The two clocks remain separate.

[Timed calls](timing/calls.jsonl) retain native and surrounding wall
durations, CPU charges and worker peak readings, keyed by session slot,
pass and ordinal. [Session records](timing/sessions.jsonl) retain startup,
inner and outer durations, resident-page counts and high-water marks.
[All signed pairs](timing/pairs.jsonl.gz) include positions and previous
arms. [Block contrasts](timing/contrasts.jsonl.gz) include raw sums, all
six omission estimates, order splits and first queries. [Order sensitivity](timing/carry.jsonl.gz)
bounds multiplicative effects under four assumptions about positions and
predecessors. With unmatched exposure count `w` and factor cap `c`, the
bounds divide and multiply the ratio by `c^(w/6)`. These are sensitivity
checks under the stated model, without statistical confidence claims.

The independent [diagnostic gate](diagnostic/activation.jsonl) recorded 72
matches in twelve sessions and all twelve required admissions. Each target
admitted its operator with that flag alone and with all, on both interfaces.
The other 60 calls had no reducer event. Diagnostics have no native or wall
request timings. Timing records identify requested flags only. Per-call
dispatch tracing was disabled during measurement.

## Earlier blocked attempt

[An earlier receipt](earlier/receipt.json) covers a **different pair of
commits**. All 72 calls matched but the group operator declined on
`paths/213` in sessions 4, 6, 10 and 12. Only eight of twelve required
admissions succeeded, blocking timing. Each decline reported 7,694,991
prefixes, 346,582 tests and 347,035 groups. Prefixes plus tests fall
347,035 short of the 8,388,608 allowance. The missing end-request counts
and decline reason preclude attributing the failure to a specific limit.
The replay checks this failure separately. No blocked session contributes
to the later measurements.
