# Subject grammar, first training run

[The protocol](../../../../../docs/unified-radical.md) and driver were
committed in 7a591bde54cb198036cb67b7ad0a791ccf6a2644. The original
[ledger](balanced-1m.gz) retains all process results and samples. The
[summary](balanced-1m.json) is generated directly from the ledger.

**Shared-host structural diagnostics.** All 48 processes completed and
each of 288 complete ordered scans on reopened images agreed with a
separately sorted input. Sampled answer sums also matched across all
three indexes. There were 42 synthetic processes and six structural-only
real observations. The synthetic controls use two mirrored starts. Small
timing samples and contention limit conclusions.

## Synthetic sets with one million triples

Columns give grammar token and production counts, serialized bytes per
triple for all three layouts, and median time in milliseconds to build
the balanced grammar from sorted IDs. The last two layouts are restarted
front-coded independent permutations. No term dictionary is included.

| Graph | Tokens | Productions | Grammar | Three | Six | Grammar build ms |
|---|---:|---:|---:|---:|---:|---:|
| identical | 16 | 1 | 0.00024 | 7.992 | 15.985 | 12.6 |
| cluster | 152,496 | 64,212 | 1.90602 | 9.049 | 18.055 | 31.3 |
| stripe | 1,000,000 | 62,500 | 5.24523 | 10.770 | 20.636 | 78.6 |
| five | 504,832 | 31,552 | 3.65358 | 9.542 | 18.845 | 52.2 |
| hub | 875,002 | 62,501 | 10.09596 | 13.860 | 27.841 | 122.0 |
| random | 1,000,000 | 62,500 | 9.90646 | 15.392 | 31.035 | 118.1 |
| wide | 1,000,000 | 62,500 | 15.40646 | 16.898 | 34.426 | 118.5 |

The identical-star case is an extreme. One rule covers 62,500 consecutive
subjects, giving a 243-byte index. Moving from clusters to stripes changes
token count by a factor of 6.56 while preserving the shared labels'
frequencies. No choice of ordered binary grouping can recover the stripes.
The random case shares no labels. Its space advantage over three front-coded
copies comes from the packed representation and navigation choices alone.
Wide IDs cost another 5.5 bytes per triple.

The grammar's costs can outweigh its storage reduction. On random data
its median build took 118 ms against 91 ms for three orders. Its full
PSO scan took 269 ms against 8.5 ms for six orders. The heap inserts a
position per returned row and may need hundreds of thousands of initial
streams. For clusters, forward access took a median 1,562 ns against
542 ns for either permutation control. In contrast, counting the
intersection of two reverse probes took a median 708 ns against 5,354 ns
for three orders. The largest whole-process peak for the grammar was
about 225 MiB, including the oracle. See the summary for all counters,
timing quantiles, first and repeat process outputs and cases that regress.

## Structural observations on training dumps

The supplied GO-basic subset has 71,496 triples. The citation graph has
352,807. Both use the same term IDs, dictionary bytes and duplicate
semantics as their supplied native store. Native totals count the
production manifest. The prototype adds only the unchanged dictionary
to its own complete image and lacks production transaction facilities.
Source and dictionary hashes are in the ledger. No real timing comparison
is made here.

| Graph | Tokens / triples | Grammar image B/t | Charged transpose B/t | Grammar + dictionary B/t | Native total B/t |
|---|---:|---:|---:|---:|---:|
| GO-basic subset | 0.92917 | 8.5863 | 2.7407 | 11.6568 | 15.4046 |
| Citations | 0.99290 | 4.5884 | 2.0349 | 5.0284 | 10.2387 |

Token reduction accounts for at most 7.08% and 0.71% of the original
edge count respectively. The byte savings cannot be attributed to
factoring from these comparisons. The next experiment needs a matched
flat layout with the same packed label catalog and no factoring.

Three two-arm aggregate calls produce total multiplicities 22,635 and
34,686,525. The grammar reconstructed zero full triples, but its logical
read meter recorded 17,866,104 and 8,542,776 bytes. The three-order
control reconstructed 214,488 and 1,058,421 triples and charged 2,946,129
and 4,336,248 logical bytes. The counters use different physical units
within each encoding and include repeated accesses. A low row count
does not imply low byte traffic.

```sh
cd bench/vldb/unified/radical
python3 -B ledger.py results/balanced-1m.gz | cmp - results/balanced-1m.json
```

## Matched grouping ablation

The second [ledger](local-1m.gz) and [summary](local-1m.json) cover the
same 48 processes and 288 ordered scans at revision
b07065fb0f1e300efeaaf1852676896c540b292b. All finished and agreed.
All layouts use the same dictionary, ID order, packed label catalog,
bidirectional posting maps and query code. Flat suppresses sharing.
Balanced intersects siblings. Local selects ordered trees within fixed
windows of up to 32 subjects. Selection and grouping are included in
each build. No layout reorders the triples to improve clustering.

| Graph | Flat B/t | Balanced B/t | Local B/t | Build ms flat / balanced / local |
|---|---:|---:|---:|---:|
| identical | 2.65653 | 0.00024 | 0.00024 | 65.5 / 16.5 / 22.8 |
| cluster | 5.24523 | 1.90602 | 1.84455 | 76.1 / 34.2 / 50.3 |
| stripe | 5.24523 | 5.24523 | 5.24523 | 75.8 / 86.3 / 97.8 |
| five | 5.85647 | 3.65358 | 2.29531 | 68.0 / 64.1 / 116.8 |
| hub | 10.37720 | 10.09596 | 10.09596 | 118.7 / 113.3 / 119.5 |
| random | 9.90646 | 9.90646 | 9.90646 | 116.7 / 119.5 / 129.6 |
| wide | 15.40646 | 15.40646 | 15.40646 | 108.4 / 122.2 / 127.7 |
| GO-basic subset | 7.19698 | 8.58626 | 8.37153 | structural only |
| Citations | 4.42831 | 4.58844 | 4.57606 | structural only |

Bytes per triple exclude the identical dictionary. Each synthetic build
time is the median across two process starts on a shared host.
The short runs of five subjects are the best case for changing grouping.
Local reduces 504,832 tokens to 226,176 while building 82% more slowly
than balanced. The random graph pays for grouping with no benefit.

**Both real layouts are smaller with sharing disabled.** Local reduces
the GO-basic token count from 71,496 to 62,025 and the citation count from
352,807 to 347,040. Introducing non-singleton groups makes their boundaries
and parent links explicit. The extra bytes outweigh the drop in token
count. The flat layout plus dictionary costs 10.26751 and 4.86822 B/t,
respectively. Minimizing token count alone is a poor storage objective
on these graphs.

```sh
cd bench/vldb/unified/radical
python3 -B ledger.py results/local-1m.gz | cmp - results/local-1m.json
```
