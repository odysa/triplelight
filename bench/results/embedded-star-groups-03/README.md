# Embedded grouped joins · overlapping output and changing scan order

This follows the [routing and dictionary study](../embedded-star-groups-02/).
The 29 [derived queries](../embedded-star-groups-01/roster.tsv) group by an IRI
and count independent arms. Each build used the same 1,253,567,798-triple
Wikidata graph on an Apple M1 Max, eight Rayon threads, a 128 MiB graph cache
and 1 MiB of tracked query workspace. All modes use the adaptive bridge route
and 1024-item parallel dictionary windows. Each full mode ran once in a
separate persistent process. The scheduler rotated the first process per
query, with one request executing at a time. Filesystem caches were uncontrolled.

## Results

| Build | Policy | Completed in 2 s | Successes/s | Peak RSS MiB | Peak tracked B |
|---|---|---:|---:|---:|---:|
| 1644 | synchronous | 24/29 | 1.252 | 227.42 | 395032 |
| 1644 | immediate | 25/29 | 1.503 | 230.66 | 411416 |
| 1645 | synchronous | 24/29 | 1.269 | 227.52 | 395032 |
| 1645 | immediate | 25/29 | 1.545 | 228.64 | 411416 |
| 1645 | delayed | 25/29 | 1.562 | 232.83 | 407432 |
| 1646 | original scan | 25/29 | 1.502 | 228.59 | 407432 |
| 1646 | fused scan | 25/29 | 1.451 | 228.98 | 407432 |
| 1646 | fused scan with chunk polling | 26/29 | 1.567 | 228.17 | 407432 |

Use within-build comparisons. The 1645 delayed consumer reduced total time
on the 24 common successes from 8918 to 6519 ms and gained 126. Peak RSS
increased by 5.31 MiB. The 1646 build holds that consumer fixed. Both new
scans finished 357, which timed out on the original scan. The per-candidate
polling variant also lost 126. On the 24 successes common to all three,
elapsed time **rose** from 7032 to 7382 and 7401 ms. Cases 151, 435 and
144 still timed out. These observations do not support default enablement.

## Recompute

Run `python3 bench/vldb/check_group_overlap.py` from the repository root.
It checks file digests, the expected trial roster, limits and ordered ID/count
digests against [1642](../embedded-star-groups-02/window1642.tsv). Each
diagnostic audit used a 60 s deadline and compared sorted IRI/count files
to independent HDT references, reproducing the [29 published hashes](../embedded-star-groups-01/decoded.sha256).
Timed consumers black-box the decoded IRI and hash ordered IDs and counts.
The offline checker cannot independently regenerate the HDT references.

Throughput divides successful completions by total engine time, including
timeouts and consumer drain. A successful answer after 2 s is marked late.
The rows field can include an unflushed tail at timeout. Decode nanoseconds
can overlap grouping. RSS repeats one process high-water mark across its
rows. Tracked peak bytes exclude graph and dictionary caches, thread stacks
and some temporary allocations. There was no tracked spill.

The [engineering handoff](../../../docs/vldb/group-overlap.md) describes
the operators. The memo panel is a capacity sweep. Full uses the entire
derived roster once. Cross reverses startup order and repeats a selected
subset three times. Repeat revisits five apparent regressions in 1646.
Paths is an earlier build with a direction swap alone. Guard compares three
projection strategies in the final chunk variant. Both use query 357.
All builds remain local. These files support analysis of the observations,
not an independent engine rebuild from main.

[Direction](direction.tsv) contains one traced 60 s diagnostic per scan
order on 357 using the paths binary. Each logical page is 16384 bytes.
The trace provides a work breakdown. Use the untraced panels for timing.
