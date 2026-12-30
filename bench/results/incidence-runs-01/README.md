# Reusing a posting across a complete OPTIONAL join

Two original WDBench SELECTs returned 13,999,904 and 16,250,854 rows. Holding the join plan and graph fixed, a cursor that retains the current posting and advances from its last position cut first-call query time from **22.48–22.66 s to 3.49–3.98 s** across four matched worker pairs. All 16 timed answers matched. The cursor worker used more peak RSS in three of the four pairs.

This is an embedded Rust experiment on one experimental build. It measures a change to how the reader locates a posting. It gives no estimate of an upgrade from public main.

[Every call](calls.tsv) · [Eight paired comparisons](paired.tsv) · [Screen and answer receipts](evidence/panel.json) · [Worker events](evidence/workers.txt) · [Resources](evidence/resources.json)

## What changed

A jointly nullable group can produce several bindings for one subject or a single padded binding. Before allocating the output, the projector counts the product of surviving role degrees at each qualifying subject. A second walk fills the complete result. Repeated uses of a physical posting can share the lookup while each variable keeps its own choices. For a missing member the entire group stays unbound.

Both timed configurations use this same `share` projector. A leaves `TL_SEGMENT_RUNS` unset. B sets it to `finger`. B retains a posting's range across a seek, a degree check and a visit. It also remembers the last lower bound and uses exponential search followed by binary refinement for advancing keys. It handles backward motion with a fresh search. Comparing A with B measures **retention and search together**.

The logical work stays fixed. On `opts/185` the diagnostic A and B runs each made 27,585,512 seeks and 27,585,255 counts, and visited 14,001,860 leaf IDs. On `opts/186` they each made 27,606,642 seeks and 27,606,339 counts, and visited 14,022,702 leaf IDs. These count operator calls and returned IDs. Internal comparisons and bytes decoded were not counted.

## Paired measurements

Each cell under A and B gives seconds in the query engine. Ratios divide A by B using the unrounded nanoseconds in [the paired table](paired.tsv). AB and BA give launch order. Each worker retained one snapshot across its first and repeat calls. The second block also reversed the case order.

| Case | Block | Order | First A | First B | A/B | Repeat A | Repeat B | A/B |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| 185 | 1 | AB | 22.665 | 3.980 | 5.695 | 22.060 | 3.419 | 6.452 |
| 185 | 2 | BA | 22.647 | 3.977 | 5.695 | 22.169 | 3.422 | 6.478 |
| 186 | 1 | BA | 22.572 | 3.486 | 6.475 | 22.955 | 2.897 | 7.925 |
| 186 | 2 | AB | 22.476 | 3.843 | 5.849 | 21.815 | 2.876 | 7.585 |

`query_ns` spans `query_with` through the materialized IDs. The nested `ids_ns` includes passing each row slice to Rust's `black_box`. This added 13.44–16.27 ms in timed calls. The timed A/B ratios through ID consumption ranged from 5.68 to 7.89. Neither clock includes snapshot startup, emission to the verifier, independent comparison, RDF serialization or HTTP. Emission took a separate 0.77–1.25 s per timed request. The worker released the previous output and waited for its independent comparison before repeating.

Each pair consists of two fresh workers. Their process high-water RSS covers startup, both requests and transfer. The differences B minus A in the table's row order were **−0.56, +111.79, +25.03 and +137.10 MB**, using decimal MB. These figures repeat on both calls in [the ledger](calls.tsv). The largest timed worker reached 860,225,536 bytes. Two blocks cannot establish a tail distribution. Input checks and prior workers could warm OS pages. A first call here measures a fresh process, with no cache eviction.

## All 40 assignments

The run and its independent receipt audit both returned **1** for incomplete coverage. All requests were attempted. The 24 instrumented screens produced 19 matches and five query memory refusals. The prespecified `share` screens for both timed cases and cursor settings passed, allowing all 16 uninstrumented requests to proceed. Every completed answer matched. A refusal has no answer time.

| Failed job | Case | Projector | Cursor setting | Refused bytes | Worker peak RSS, bytes |
|---:|---:|---|---|---:|---:|
| 9 | 185 | off | finger | 1,231,743,744 | 1,756,053,504 |
| 11 | 185 | off | reuse | 1,231,743,744 | 1,755,168,768 |
| 15 | 185 | off | unset | 1,231,743,744 | 1,756,774,400 |
| 16 | 186 | off | unset | 1,231,743,744 | 1,756,692,480 |
| 21 | 187 | off | unset | 1,119,767,040 | 1,420,607,488 |

The ordinary evaluator (`off`) completed `opts/373`. It used bag comparison within each subject, and the other 34 successes used ordered comparison. No ordinary run emitted a cursor-open event. The configured cursor setting alone cannot establish use. Each refusal exited with code 2 before emitting a frame. The charged peak was zero on those five diagnostics, despite their substantial RSS. The 1 GiB executor budget applies only to charged work.

The screens crossed five projector modes with three cursor settings on 185. `direct` uses independent role probes, `gap` caches successors, `alias` reuses physical sources and `share` combines the latter two. The cursor-only control `reuse` retains the group without the advancing search. The `share` diagnostics on 185 took 22.71 s unset, 9.67 s with reuse and 3.95 s with finger. The single traced observations do not isolate each contribution in the timed study. Cases 186, 187 and 373 each screened ordinary execution and both timed settings. Cases 187 and 373 received no paired timing runs.

## Rechecking the result

Run `PYTHON=python3.12 sh verify.sh` here with Python 3.11 or later and either `sha256sum` or `shasum`. A successful local audit validates the recorded incomplete outcome. The [verification notes](VERIFICATION.md) give source identities, bag semantics, resource controls and replay limitations. The [verifier](verify.py) regenerates the two public tables and requires the exact original manifest hash.
