# Four WDBench path cases under a 1 GiB query budget

Each numerator counts typed matches. Every assigned request stays in its denominator.
**M** denotes a query memory limit. All three audits had complete evidence. Exit 3 is
the expected upstream status for a structurally complete audit with query failures.
All six requested positive traces were accepted. See the [trial design](README.md).

| Phase | Expected audit exit | Workers | Matches / assigned | Accepted traces |
|---|---:|---:|---:|---:|
| pilot | 0 | 2 | 2/2 | 2 |
| diagnostic | 3 | 32 | 28/32 · 4 M | 4 |
| timed | 3 | 128 | 224/256 · 32 M | 0 |

## Timed completion

S runs stock. U runs the patched binary without a selector. P and C request packed
and compact state on that same binary. Assignment totals count two APIs and two passes
in four blocks. Repeats use the original worker. T is a single query, repeated 16 times
per arm. A, B and D are three controls, each repeated 16 times per arm.

| Timed assignments | S stock | U unset | P packed | C compact |
|---|---:|---:|---:|---:|
| Target T | 0/16 · 16 M | 0/16 · 16 M | 16/16 | 16/16 |
| Controls | 48/48 | 48/48 | 48/48 | 48/48 |

| Case · API · pass | S stock | U unset | P packed | C compact |
|---|---:|---:|---:|---:|
| T · Rust IDs · cold | 0/4 · 4 M | 0/4 · 4 M | 4/4 | 4/4 |
| T · Rust IDs · repeat | 0/4 · 4 M | 0/4 · 4 M | 4/4 | 4/4 |
| T · HTTP · cold | 0/4 · 4 M | 0/4 · 4 M | 4/4 | 4/4 |
| T · HTTP · repeat | 0/4 · 4 M | 0/4 · 4 M | 4/4 | 4/4 |
| A · Rust IDs · cold | 4/4 | 4/4 | 4/4 | 4/4 |
| A · Rust IDs · repeat | 4/4 | 4/4 | 4/4 | 4/4 |
| A · HTTP · cold | 4/4 | 4/4 | 4/4 | 4/4 |
| A · HTTP · repeat | 4/4 | 4/4 | 4/4 | 4/4 |
| B · Rust IDs · cold | 4/4 | 4/4 | 4/4 | 4/4 |
| B · Rust IDs · repeat | 4/4 | 4/4 | 4/4 | 4/4 |
| B · HTTP · cold | 4/4 | 4/4 | 4/4 | 4/4 |
| B · HTTP · repeat | 4/4 | 4/4 | 4/4 | 4/4 |
| D · Rust IDs · cold | 4/4 | 4/4 | 4/4 | 4/4 |
| D · Rust IDs · repeat | 4/4 | 4/4 | 4/4 | 4/4 |
| D · HTTP · cold | 4/4 | 4/4 | 4/4 | 4/4 |
| D · HTTP · repeat | 4/4 | 4/4 | 4/4 | 4/4 |

For T each entry counts paired blocks with both correct, numerator only, denominator
only and neither. A query rejection receives no time credit. The presentation keeps
T completion-only, including the two successful arms. All clocks remain in the data.

| T · API · pass | U/S | P/S | C/S | P/U | C/U | C/P |
|---|---:|---:|---:|---:|---:|---:|
| T · Rust IDs · cold | 0 / 0 / 0 / 4 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 4 / 0 / 0 / 0 |
| T · Rust IDs · repeat | 0 / 0 / 0 / 4 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 4 / 0 / 0 / 0 |
| T · HTTP · cold | 0 / 0 / 0 / 4 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 4 / 0 / 0 / 0 |
| T · HTTP · repeat | 0 / 0 / 0 / 4 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 | 4 / 0 / 0 / 0 |

## Scratch accounting on T

Each candidate incurs an 8-byte entry and either 28 or 20 bytes of strongly connected
component (SCC) state. The subtotal includes both charges. Its fraction of 1 GiB does
not measure all live allocations. The shared-endpoint oracle projects away edges to
unshared leaves, so its projected domain cannot bound the executor's candidate count.

The pilot requested compact state only. The diagnostic also ran S and U on T. Both
returned memory limits on both APIs without a union event. None of the 24 diagnostic
control calls emitted a union event. Trace-free timing cannot confirm activation.
Seek columns give instrumented counts. They do not measure physical reads.

| Trace on T | Candidates | SCC B | Subtotal B | Budget | Count / fill / edge / order seeks |
|---|---:|---:|---:|---:|---:|
| pilot · HTTP · C | 179616 | 3592320 | 5029248 | 0.47% | 570131 / 570131 / 718011 / 235 |
| pilot · Rust IDs · C | 179616 | 3592320 | 5029248 | 0.47% | 570131 / 570131 / 718011 / 235 |
| diagnostic · HTTP · C | 179616 | 3592320 | 5029248 | 0.47% | 570131 / 570131 / 718011 / 235 |
| diagnostic · HTTP · P | 179616 | 5029248 | 6466176 | 0.60% | 570131 / 570131 / 717598 / 235 |
| diagnostic · Rust IDs · P | 179616 | 5029248 | 6466176 | 0.60% | 570131 / 570131 / 717598 / 235 |
| diagnostic · Rust IDs · C | 179616 | 3592320 | 5029248 | 0.47% | 570131 / 570131 / 718011 / 235 |

Rust IDs diagnostics for C used 1,436,928 fewer reserved SCC bytes than P and recorded 413 additional edge seeks.

HTTP diagnostics for C used 1,436,928 fewer reserved SCC bytes than P and recorded 413 additional edge seeks.

## Process peaks on T

The ranges cover four workers per row, including failures. Each worker serves both passes
and contributes one peak. RSS belongs to that process. The separate 12 GiB cgroup includes
the collector and file cache. The query budget can reject a request below that limit.

| Timed API · arm | Worker RSS MiB | Cgroup peak MiB |
|---|---:|---:|
| Rust IDs · S | 3,720.68–3,720.82 | 4,841.51–4,844.36 |
| Rust IDs · U | 3,720.42–3,720.68 | 4,841.67–4,846.07 |
| Rust IDs · P | 1,768.88–1,769.14 | 3,038.77–3,040.00 |
| Rust IDs · C | 1,766.98–1,767.36 | 3,037.08–3,038.27 |
| HTTP · S | 3,742.52–3,742.91 | 4,862.41–4,866.28 |
| HTTP · U | 3,742.50–3,743.05 | 4,862.71–4,863.88 |
| HTTP · P | 1,774.74–1,775.13 | 3,043.40–3,044.19 |
| HTTP · C | 1,772.80–1,773.13 | 3,040.84–3,042.20 |

## Paired latency on singleton controls

Each entry gives the geometric mean of four within-block time ratios and the number of
blocks where the numerator was slower. Above one means more time. A comparison requires
all four matches on both arms for that case, API and pass. Comparisons reuse clocks.
The denominator is the second arm. No timeout or memory rejection receives an imputed time.

Cold describes the page survey before opening. Readiness can warm pages before the
first request. Repeat runs on the same worker. Rust IDs excludes typed export. HTTP
includes a new connection and response drain. Wall time includes the helper exchange
and excludes opening, grading and archival.

| Native · case · API · pass | U/S | P/S | C/S | P/U | C/U | C/P |
|---|---:|---:|---:|---:|---:|---:|
| A · Rust IDs · cold | 0.94459 (1/4) | 0.96349 (0/4) | 0.95808 (2/4) | 1.02001 (3/4) | 1.01428 (2/4) | 0.99439 (2/4) |
| A · Rust IDs · repeat | 0.96779 (0/4) | 0.95304 (0/4) | 0.95325 (2/4) | 0.98476 (2/4) | 0.98498 (2/4) | 1.00022 (2/4) |
| A · HTTP · cold | 0.97548 (2/4) | 0.94265 (1/4) | 0.95440 (1/4) | 0.96634 (2/4) | 0.97839 (2/4) | 1.01247 (2/4) |
| A · HTTP · repeat | 0.98357 (1/4) | 1.09273 (3/4) | 1.02663 (2/4) | 1.11098 (4/4) | 1.04378 (3/4) | 0.93952 (1/4) |
| B · Rust IDs · cold | 0.93446 (2/4) | 0.91485 (1/4) | 0.90710 (0/4) | 0.97902 (2/4) | 0.97073 (1/4) | 0.99153 (2/4) |
| B · Rust IDs · repeat | 0.97649 (2/4) | 0.95782 (1/4) | 0.98304 (1/4) | 0.98088 (1/4) | 1.00671 (2/4) | 1.02634 (4/4) |
| B · HTTP · cold | 0.97255 (1/4) | 0.97130 (2/4) | 0.94597 (0/4) | 0.99871 (3/4) | 0.97267 (1/4) | 0.97392 (1/4) |
| B · HTTP · repeat | 1.03951 (4/4) | 1.03705 (3/4) | 1.03702 (2/4) | 0.99763 (2/4) | 0.99760 (1/4) | 0.99997 (2/4) |
| D · Rust IDs · cold | 0.96573 (1/4) | 0.96019 (1/4) | 0.99983 (3/4) | 0.99426 (2/4) | 1.03530 (3/4) | 1.04128 (2/4) |
| D · Rust IDs · repeat | 0.94340 (1/4) | 0.91827 (0/4) | 1.00278 (2/4) | 0.97337 (1/4) | 1.06294 (3/4) | 1.09202 (4/4) |
| D · HTTP · cold | 0.98942 (1/4) | 1.11652 (3/4) | 1.02007 (3/4) | 1.12846 (3/4) | 1.03098 (3/4) | 0.91362 (0/4) |
| D · HTTP · repeat | 0.95405 (2/4) | 0.98767 (3/4) | 0.97837 (2/4) | 1.03525 (1/4) | 1.02549 (1/4) | 0.99058 (1/4) |

| Request wall · case · API · pass | U/S | P/S | C/S | P/U | C/U | C/P |
|---|---:|---:|---:|---:|---:|---:|
| A · Rust IDs · cold | 0.95112 (1/4) | 0.96869 (0/4) | 0.96512 (2/4) | 1.01846 (3/4) | 1.01471 (2/4) | 0.99632 (2/4) |
| A · Rust IDs · repeat | 0.96781 (0/4) | 0.95314 (0/4) | 0.95353 (2/4) | 0.98484 (2/4) | 0.98525 (2/4) | 1.00041 (2/4) |
| A · HTTP · cold | 0.97545 (2/4) | 0.94277 (1/4) | 0.95460 (1/4) | 0.96650 (2/4) | 0.97862 (2/4) | 1.01254 (2/4) |
| A · HTTP · repeat | 0.98339 (1/4) | 1.09228 (3/4) | 1.02619 (2/4) | 1.11073 (4/4) | 1.04353 (3/4) | 0.93950 (1/4) |
| B · Rust IDs · cold | 0.93470 (2/4) | 0.91562 (1/4) | 0.90884 (0/4) | 0.97958 (2/4) | 0.97233 (1/4) | 0.99260 (2/4) |
| B · Rust IDs · repeat | 0.97657 (2/4) | 0.95788 (1/4) | 0.98299 (1/4) | 0.98086 (1/4) | 1.00657 (2/4) | 1.02621 (4/4) |
| B · HTTP · cold | 0.97259 (1/4) | 0.97127 (2/4) | 0.94599 (0/4) | 0.99865 (3/4) | 0.97265 (1/4) | 0.97397 (1/4) |
| B · HTTP · repeat | 1.03967 (4/4) | 1.03716 (3/4) | 1.03700 (2/4) | 0.99759 (2/4) | 0.99744 (1/4) | 0.99984 (2/4) |
| D · Rust IDs · cold | 0.96881 (1/4) | 0.95866 (1/4) | 0.99961 (3/4) | 0.98952 (2/4) | 1.03179 (3/4) | 1.04272 (2/4) |
| D · Rust IDs · repeat | 0.94313 (1/4) | 0.91806 (0/4) | 1.00256 (2/4) | 0.97342 (1/4) | 1.06301 (3/4) | 1.09204 (4/4) |
| D · HTTP · cold | 0.98938 (1/4) | 1.11647 (3/4) | 1.02002 (3/4) | 1.12846 (3/4) | 1.03097 (3/4) | 0.91361 (0/4) |
| D · HTTP · repeat | 0.95394 (2/4) | 0.98754 (3/4) | 0.97829 (2/4) | 1.03522 (1/4) | 1.02552 (1/4) | 0.99063 (1/4) |

## Slower pairs

A setting is one control, API and pass. Counts cover all eligible settings and their
four paired blocks, without averaging times across settings. Worst block gives the
largest individual time ratio and its one-based block number. These extrema are
observations from this panel. Four blocks cannot support tail inference.

| Native | Slower settings | Slower blocks | Worst setting | Worst block |
|---|---:|---:|---:|---:|
| U/S | 1/12 | 18/48 | 1.03951 · B · HTTP · repeat | 1.14510 · D · HTTP · repeat · 3 |
| P/S | 3/12 | 18/48 | 1.11652 · D · HTTP · cold | 1.27797 · A · HTTP · repeat · 1 |
| C/S | 4/12 | 20/48 | 1.03702 · B · HTTP · repeat | 1.17335 · D · Rust IDs · repeat · 2 |
| P/U | 4/12 | 26/48 | 1.12846 · D · HTTP · cold | 1.28933 · D · HTTP · cold · 2 |
| C/U | 7/12 | 24/48 | 1.06294 · D · Rust IDs · repeat | 1.36029 · D · HTTP · repeat · 2 |
| C/P | 5/12 | 23/48 | 1.09202 · D · Rust IDs · repeat | 1.27275 · D · Rust IDs · repeat · 2 |

| Request wall | Slower settings | Slower blocks | Worst setting | Worst block |
|---|---:|---:|---:|---:|
| U/S | 1/12 | 18/48 | 1.03967 · B · HTTP · repeat | 1.14458 · D · HTTP · repeat · 3 |
| P/S | 3/12 | 18/48 | 1.11647 · D · HTTP · cold | 1.27738 · A · HTTP · repeat · 1 |
| C/S | 4/12 | 20/48 | 1.03700 · B · HTTP · repeat | 1.17313 · D · Rust IDs · repeat · 2 |
| P/U | 4/12 | 26/48 | 1.12846 · D · HTTP · cold | 1.28935 · D · HTTP · cold · 2 |
| C/U | 7/12 | 24/48 | 1.06301 · D · Rust IDs · repeat | 1.36032 · D · HTTP · repeat · 2 |
| C/P | 5/12 | 23/48 | 1.09204 · D · Rust IDs · repeat | 1.27263 · D · Rust IDs · repeat · 2 |
