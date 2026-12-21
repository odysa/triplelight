# Contact index memory pressure

Receipt SHA-256 `a7313e7c5563366ecda6103ccd4b95236c1a52a5a2fb24fd80dea7a82d0a298c`.

All 640 attempts are present. Completed requests match the typed integer
and ordered work checks. Each case uses one verified shared V6 store across both builds.

| Version | Surface | MiB | Attempts | Correct | Timeout | Completed via streaming |
| --- | --- | --- | --- | --- | --- | --- |
| links | http | 1 | 48 | 48 | 0 | 8 |
| links | http | 24 | 32 | 8 | 24 | 0 |
| links | http | 128 | 80 | 80 | 0 | 0 |
| links | ids | 1 | 48 | 48 | 0 | 8 |
| links | ids | 24 | 32 | 8 | 24 | 0 |
| links | ids | 128 | 80 | 80 | 0 | 0 |
| ranges | http | 1 | 48 | 48 | 0 | 0 |
| ranges | http | 24 | 32 | 32 | 0 | 0 |
| ranges | http | 128 | 80 | 80 | 0 | 0 |
| ranges | ids | 1 | 48 | 48 | 0 | 0 |
| ranges | ids | 24 | 32 | 32 | 0 | 0 |
| ranges | ids | 128 | 80 | 80 | 0 | 0 |

Matched observations include 272 with both answers,
0 with only links, 48 with only ranges
and 0 with neither. For completed pairs, the numbers of edges and events agree.

48 of 48 timeouts lack a completed dispatch record.
No work counter is inferred for them.

## Full budget, control reader

Each row reports one execution's work and the highest charge in bytes per version.
Unequal index charges are shown in row then column order. The links version
allocates one ordinal per column plus a second map. The ranges version uses
the cheaper of a run list and individual links and reuses label ordinals.

| Case | COUNT | OPT | Events | Explicit | Links index | Ranges index | Links peak | Ranges peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tall | 610 | 35 | 35 | 0 | 0 | 0 | 14656 | 14656 |
| wide | 637 | 35 | 35 | 0 | 0 | 0 | 14656 | 14656 |
| square | 95634 | 254 | 254 | 0 | 0 | 0 | 88576 | 88576 |
| empty | 95256 | 254 | 254 | 0 | 0 | 0 | 88576 | 88576 |
| mixed | 1 | 5 | 10 | 0 | 0 | 0 | 5536 | 5536 |
| one-row | 95256 | 256 | 258 | 127 | 12704 | 548 / 584 | 100768 | 88648 |
| one-cell | 96768 | 505 | 758 | 1 | 12704 | 584 | 107936 | 95232 |
| trap | 201 | 205 | 410 | 1 | 608 | 540 | 47168 | 47076 |
| outlier | 16129 | 380 | 506 | 126 | 12704 | 548 / 584 | 107936 | 95232 |
| detour | 16129 | 256 | 258 | 127 | 12704 | 548 / 584 | 100768 | 88648 |
| long | 655350 | 32772 | 32772 | 0 | 0 | 0 | 11276096 | 11276096 |
| billion | 6442156035 | 65536 | 65536 | 0 | 0 | 0 | 22153728 | 22153728 |
| billion-row | 6441959433 | 65538 | 65540 | 32768 | 3146240 | 548 / 584 | 26217472 | 23071232 |
| billion-cell | 6442450938 | 131069 | 196604 | 1 | 3146240 | 584 | 27003904 | 23857664 |
| billion-outlier | 1073741824 | 98303 | 131070 | 32767 | 3146240 | 548 / 584 | 27003904 | 23857664 |
| billion-detour | 1073741824 | 65538 | 65540 | 32768 | 3146240 | 548 / 584 | 26741760 | 23595520 |
| cap-row | 8629200 | 2402 | 2404 | 1200 | 115712 | 548 / 584 | 1027584 | 928256 |
| cap-runs | 1431600 | 2414 | 2428 | 8400 | 115712 | 884 / 548 | 1027584 | 928256 |
| billion-runs | 1073512448 | 65550 | 65564 | 229376 | 3146240 | 884 / 548 | 26217472 | 23071232 |

## Lower budget, both surfaces and sweeps

The correct columns count completions out of eight. Explicit cells are per completed request.
A dash indicates no completed observation. Every other attempt timed out.

| Case | Reader | MiB | Links correct | Links explicit | Ranges correct | Ranges explicit |
| --- | --- | --- | --- | --- | --- | --- |
| tall | control | 1 | 8 | 0 | 8 | 0 |
| wide | control | 1 | 8 | 0 | 8 | 0 |
| square | control | 1 | 8 | 0 | 8 | 0 |
| empty | control | 1 | 8 | 0 | 8 | 0 |
| mixed | control | 1 | 8 | 0 | 8 | 0 |
| one-row | control | 1 | 8 | 127 | 8 | 127 |
| one-cell | control | 1 | 8 | 1 | 8 | 1 |
| trap | control | 1 | 8 | 1 | 8 | 1 |
| outlier | control | 1 | 8 | 126 | 8 | 126 |
| detour | control | 1 | 8 | 127 | 8 | 127 |
| long | control | 24 | 8 | 0 | 8 | 0 |
| billion | control | 24 | 8 | 0 | 8 | 0 |
| billion-row | control | 24 | 0 | — | 8 | 32768 |
| billion-cell | control | 24 | 0 | — | 8 | 1 |
| billion-cell | project-carry | 24 | 0 | — | 8 | 1 |
| billion-outlier | control | 24 | 0 | — | 8 | 32767 |
| billion-detour | control | 24 | 0 | — | 8 | 32768 |
| cap-row | control | 1 | 8 | 1440000 | 8 | 1200 |
| cap-runs | control | 1 | 8 | 1440000 | 8 | 8400 |
| billion-runs | control | 24 | 0 | — | 8 | 229376 |
