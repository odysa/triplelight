# Smaller candidate columns did not reliably speed up cycle queries

For `?x (:p|:q)+ ?x` the answer is a set of cycle members. The experiment asks whether a search can operate directly on compressed candidate IDs, keep fewer bytes live and still return complete results faster.

**Compression reduced the search arrays on 12 of 22 graph and query pairs. In 36 of the 48 timings for those pairs, the compressed version was slower.** It won only one of eight aggregate comparisons with the indexed raw-ID control. All three new variants answered every low-memory challenge. Compression brought no additional completions over those controls. The results support keeping it experimental.

![Array sizes and paired native time ratios for all 22 graph and query pairs](tradeoff.svg)

## The comparisons

L keeps raw IDs and compact cycle state. I adds a hierarchy of unvisited ranks. T packs IDs into blocks and reuses that hierarchy to enumerate results. **I/T** is the registered primary comparison. It includes collection, access and output changes. S is clean stock, U is the patched executable with the switch absent, and A is the earlier adaptive layout.

Each entry is the geometric mean of 18 matched ratios of summed native times over eleven selected queries. The numerator is the first arm. Above one favors the second arm. The last column counts blocks in which T beat I.

| Graph | API | Pass | I/T | L/I | A/T | S/T | U/T | S/U | T wins |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Small | HTTP | First | 1.115 | 0.874 | 0.967 | 1.312 | 1.241 | 1.057 | 12 |
| Small | HTTP | Repeat | 0.960 | 1.071 | 1.067 | 1.415 | 1.395 | 1.014 | 6 |
| Small | Rust IDs | First | 0.960 | 1.013 | 0.994 | 3.731 | 3.796 | 0.983 | 10 |
| Small | Rust IDs | Repeat | 0.906 | 1.105 | 0.949 | 5.305 | 5.679 | 0.934 | 4 |
| Expanded | HTTP | First | 0.924 | 1.049 | 0.944 | 2.549 | 2.524 | 1.010 | 7 |
| Expanded | HTTP | Repeat | 0.979 | 1.014 | 0.937 | 2.742 | 2.699 | 1.016 | 7 |
| Expanded | Rust IDs | First | 0.876 | 1.066 | 0.866 | 7.184 | 7.237 | 0.993 | 1 |
| Expanded | Rust IDs | Repeat | 0.775 | 1.083 | 0.794 | 7.998 | 8.040 | 0.995 | 0 |

On expanded Rust repeats, T beat stock by a factor of 7.998 yet lost to I in every block. I handled 10,398 serial queries/s with p99 of 388 µs. T handled 8,069 with p99 of 526 µs. The stock comparison alone would obscure that regression.

## What completed

All 17,892 calls ran in 828 workers. The independent checker found 17,716 matches and 176 budget refusals, with no mismatches, timeouts or blocked calls. Only the 14,256 ordinary timed calls enter ratios. The two timed graphs have 835 and 6,547 triples. These exploratory measurements used a Mac with active OS background services and uncontrolled file caches. They give no basis for production, cold-cache or billion-scale claims.

[Mechanism and budget witnesses](MECHANISM.md) explain why a smaller ID column can actually increase reserved search bytes. [Methods and replay](REPLAY.md) cover the nine configurations, error bodies, clock boundaries and the retained evidence.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror test_replay.py
python3.12 -IBS -Werror verify.py --full
```

Use CPython 3.12 or 3.14 and its standard library. Compare the manifest with a trusted copy first.
