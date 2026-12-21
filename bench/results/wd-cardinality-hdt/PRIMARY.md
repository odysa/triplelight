# Direct controls and a separate diagnostic plan

The registered [acquisition](README.md) used code
`87d67a9ce3874828209de11dc568893ee2cfccea`. The primary run started
2026-12-21 23:11:02 UTC and stopped normally at 23:19:39 UTC. The raw
stage receipt has SHA-256
`95619ab19207c8c417af3204b0a7f3e39b6fa75340a3cb876f8160ff13397598`.

**The additional strict control gate failed.** We specified the
[screen](../../../docs/vldb/cardinality/screen.py) separately after the
original plan and before graph acquisition. Its pre-acquisition SHA-256 was
`bde312aebc0349f7e0570e1ff831c6ee9124d4c55d2078a760292f4081422461`.
It requires every syntactically supported member of the fourteen
preselected typed controls to return its independently established
cardinality. One eligible control timed out.

| Method | All assigned | Counts | Timeouts | Syntax refusals | Typed controls matched | Contradictory completed controls |
|---|---:|---:|---:|---:|---:|---:|
| Subject scan | 1,459 | 1,148 | 0 | 311 | 6 of 6 supported | 0 |
| Ordered extension | 55 | 50 | 4 | 1 | 12 of 13 supported | 0 |

The star syntax rejects 166 leaf joins, 142 joins across optional arms,
one repeated predicate variable and two unsupported algebra shapes.
The ordered extension rejects one nested optional control. The two
streams agree where both have an exact size. No earlier exact control
or row threshold contradicts either completed reading. A timeout cannot
supply either a zero or an exact match.

The subject scan checked all 1,253,567,798 mapped triples in numeric
order. The stage journal and resource file are local diagnostics from
a shared host. The latter is the outer `/usr/bin/time -l` report for
the entire Python invocation, including child processes. It is not a
Java heap measurement. The 768 MiB heap setting excludes HDT mappings
and other native memory. No cold-cache or system performance inference
follows from this invocation.

## Post-primary plan

The follow-up is chosen **after observing the refusals** and frozen
separately before its execution. It never edits or replaces a primary
record. Keep all four timeouts in their prior order, including the
previously typed control.

| Original case | Stratum | HDT searches attempted | Hits visited |
|---|---|---:|---:|
| multiple_bgps/17 | Typed control | 11,890,688 | 21,914,895 |
| opts/361 | Focus | 15,688,704 | 14,240,974 |
| multiple_bgps/604 | Focus | 11,002,880 | 11,061,544 |
| opts/349 | Focus | 16,406,528 | 19,025,262 |

The [diagnostic driver](../../../docs/vldb/cardinality/followup.py) checks
the original plan, measurements and complete syntax stream, then copies
two registered Java sources into a fresh disposable directory. It
multiplies the three per-query limits by six using exact checked literal
substitutions, leaving the algorithm untouched. The independent
diagnostic permits 120 seconds, 120 million searches and 900 million
visited hits per case. An outer 550 second wall ceiling includes startup.
The order, single active processor, 768 MiB heap, variant and graph
digests remain fixed. The four input lines have SHA-256
`2872d350975cf0ec65c9c0090aaeeb55c43956b01f7c2023c28450014eba6976`.
A prior read can warm file pages. This extension does not support a
comparison of timings.

The prior strict gate must still fail even if the diagnostic succeeds.
A separate combined control check must verify the exact original control,
require the other twelve supported residual controls and all six star
controls, check all overlapping exact claims and thresholds, and exclude
all timeouts from every exact-size reconciliation. Report the primary
and any additions separately.

```mermaid
flowchart TD
  S[Registered subject scan] --> G[Original strict control gate]
  J[Registered residual interpreter] --> G
  G --> F[Preserved primary timeout among controls]
  J --> R[Four original timeouts]
  R --> D[Separate extended-limit diagnostic]
  D --> C[Additional independent control check]
  F --> C
```

## Replay

Keep the [original setup](README.md). The following check intentionally
expects exit status 1 from the primary gate. Its full output must also
match exactly.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-hdt
shasum -a 256 -c "$r/primary.SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_followup
rc=0
python3 -B -m docs.vldb.cardinality.screen > "$SCRATCH/controls.json" || rc=$?
test "$rc" = 1
cmp "$SCRATCH/controls.json" "$r/controls.json"
umask 077
nice -n 10 python3 -B -m docs.vldb.cardinality.followup \
  "$WDBENCH" "$TOOL" "$HDT" "$INDEX" "$SCRATCH/diagnostic"
```
