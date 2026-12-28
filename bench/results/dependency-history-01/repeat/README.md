# Do the direction results repeat?

Both studies ran again on the same 30 dependency states. The spelling test missed its joint target again. This time its two HTTP spellings were close in total time, but meeting did slightly worse than stock on **held-out direction choice** in the first pass. The stock ratio was already close to one, leaving little room to improve on this measure.

| Review cell | Stock direct / inverse | Meeting direct / inverse | Stock held | Meeting held | Meeting / stock, both forms | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Embedded first | 1.8073 | 0.9544 | 1.8015 | 1.0412 | 0.6258 | Pass |
| Embedded repeat | 1.9814 | 0.9714 | 1.9814 | 0.9634 | 0.6047 | Pass |
| HTTP first | 1.0139 | 1.0215 | 1.0009 | 1.0067 | 0.7826 | Fail |
| HTTP repeat | 1.1914 | 1.0029 | 1.1603 | 0.9782 | 0.8893 | Pass |

The [original spelling study](../spelling/) defines the ratios and pairs of held-out blocks. All four cells must meet all three requirements. Meeting must stay within a factor of 1.05 between directions, reduce the held ratio and reduce time across both forms. The original run failed on repeat HTTP direction balance. The failure changed places. Selecting one passing observation from each run would invalidate the comparison.

The [first study](../first/) again passed two of nine comparisons, both for saturated meeting against stock. They concern supplied bindings and direct tickets. The inverse ticket comparison failed. The [primary comparisons](primary.tsv) include counts of slower calls, panels and blocks. See [all spelling conditions](gates.tsv) for the related study. The two [first](first-throughput.tsv) and [spelling](spelling-throughput.tsv) throughput tables separate query execution from session time. Results for embedded IDs and HTTP answer different questions. All observations use the same small dependency history, with the same schedule as before. Neither replay supplies another independent workload.

## Scope and reproduction

Both executables came from the tree at [21bdaff](https://github.com/odysa/triplelight/commit/21bdaff90aadda0d3c76e6be420c0e9c1ad6a151). Their SHA-256 digests appear in each profile. The host was an Apple M1 Max with ten logical CPUs and 64 GiB RAM, running macOS with Rust 1.100.0 and Python 3.12.12. Both studies used one boot, serial requests and the existing interleaved schedules. The host was on AC. Background filesystem and display services were active at the start and end. Free space fell from about 11 to 10 GiB. These samples cannot identify individual timing disturbances. Neither first passes nor store copies establish a cold cache.

The generator and Apache Jena 5.4 checks ran again before timing. All 237 first-study and 474 spelling queries agreed on 4,623 and 9,246 ordered typed rows respectively. Acquisition checked all 30,336 calls in 64 first-study sessions and all 121,344 calls in 128 spelling sessions. No call failed or timed out. The exports carry the recorded outcomes. The offline replay checks schedules, counters, clock arithmetic and the four tables above. It relies on acquisition for response validation. No response body is included.

Run `bash check.sh` in the parent directory. To inspect all derived tables, follow the new-run examples under [first](../first/) and [spelling](../spelling/) using these exports. Expand `spelling/calls.tsv.gz` to `calls.tsv` in a separate copy before running the spelling scorer. The [methods](../methods/) describe fresh acquisition.
