# How many gap prices does a certificate need?

A two-gap inequality can expose a retention conflict that ordinary
pricing and separate gap tests miss. The [earlier example](../subscription-prices-01/family/README.md)
uses prices 1/2 and 1/4. Here we allow **every** nonnegative pair whose
sum is at most one, together with the earlier single-gap hulls and
joint half-integral tests. Even this relaxation leaves a gap.

On a synthetic contiguous stream with 64 slots and four blocks the
bound is **2337/7** and the exact bill is **335**. Even rounding the
bound up leaves one unit unexplained. A second price choice, 1/2 and
3/4, closes the gap when applied once in each block. Every optimum
carries 62 words across every block boundary. Missing even one of
these transfers costs at least three extra units.

[The proof](PROOF.md) gives an exact trade-off. For n blocks with
K=2+2r slots, adding s arbitrary two-gap rows can raise the lower bound
by at most 2 min(s,n)/7. The displayed rows attain it. With a fixed
normalization the same formula holds for a real budget on the sum of
the multipliers. This lets us distinguish a shortage of rows from a
poor choice of weights.

| Slots | Blocks | Batches | No retention | Initial bound | Integral optimum |
|---:|---:|---:|---:|---:|---:|
| 4 | 2 | 42 | 152 | 661/7 | 95 |
| 64 | 2 | 98 | 1,412 | 1711/7 | 245 |
| 64 | 4 | 196 | 2,824 | 2337/7 | 335 |

At fixed capacity the gap divided by the optimal bill tends to
2/315, about 0.635%, as the number of blocks grows. For n >= r the
fraction is at least 1/175. These are small logical tariff differences. The result isolates a certificate limitation
on a designed family. It gives no evidence about latency or how often
a live workload exhibits it.

## Reproduce

Use Python 3.12 or 3.14 and the standard library. From this directory run

~~~sh
shasum -a 256 -c SHA256SUMS
PYTHON=python3.12 sh replay.sh
PYTHON=python3.14 sh replay.sh
~~~

Each replay verifies the stored certificates, regenerates them into
a temporary directory, and compares all outputs byte for byte.
Keep assertions enabled. No graph, solver, engine or network is used.

| Evidence | Purpose |
|---|---|
| [Certificates](certificates.jsonl) and [generator](generate.py) | Synthetic event columns, consecutive batch sizes, selected stays and row shifts |
| [Verifier](verify.py) and [tariff model](model.py) | Reconstruct service, writes, gap loads, marginal identities and the five price vertices |
| [Column scan](bounds.py) and [report](report.json) | Verify the entire lower-bound sequence for all subsets of the displayed rows, and the minimum loss if any bridge is broken |
| [Adversarial tests](tests.py) and [results](checks.txt) | Independent four-slot optimum by resident sets, corrupted witnesses, signed tables and failed candidate points |
| [Denominator checks](denominators.py) and [results](denominators.txt) | Exact small rational grids and physical tie constructions |

The four-block report gives the sequence 2337, 2339, 2341, 2343,
2345 in sevenths. The main checker scans each block with both
choices and accounts for the exact maximum bridge contribution. An
independent calculation without splitting the columns checks all 16
subsets. This second check runs through four blocks. The local proof
also runs on a five-block control without subset enumeration.

The negative controls retain two proposed points that fail to isolate
the fifth vertex. Concentrating spanning requests in two singletons
already violates the (1/2,1/4) row. Using only one mixed pair in the
second proposal violates the (1/2,1/2) row. Both violations are 1/4.
[tests.py](tests.py) includes their exact masses.

## Packet format

Each JSON line describes one edition, starting empty. Each entry in
events emits 65 rows of the named column. The lengths array partitions
the concatenated stream. F columns are shared. Other column names
end in a zero-based block number. The joins array gives the last
batch of each nonfinal block.

Number requests from zero after coalescing by first occurrence within
each batch. A stay ID is its source request index. Each support list is
an addition to the common fixed IDs. The seven positions of each list,
including repetitions, are equally likely. The last primary assignment
is the integral witness.

Each block's gaps are the physical positions of logical gaps 1,3,4,5.
An ID in early, fillers or choices identifies the group at its destination
batch and column. In quarter units, early adds shift two for H. Fillers
add shift two to L and the six triangle rows. Each choice adds shift
one to just its own triangle row. The rhs array specifies H, L and
the common triangle right side. Replay recomputes every offset and
rounded bound from the local tables.

## Denominators and limitations

[The price proof](PRICES.md) finds five vertices for two ordered gaps.
For more gaps, the sharp common denominator bound in the abstract
interval model is 2^m for m priced gaps. At three gaps an abstract
point at K=64 needs eighths, and another defeats the eighth grid
because it needs thirds. The physical data model admits the higher
dimensional arrangement vertices. Necessity of denominators beyond
four for actual contiguous rosters remains open.

The connected bill example admits equal two-thirds prices as well.
A **different** contiguous point requires quarters for separation.
The bill gap therefore does not prove that quarters are necessary
to optimize a tariff. The construction uses shared hot columns,
one edition and perfect knowledge of the future. Removing the shared
columns can disconnect it. Results concern the
[logical tariff](../repeated-subscriptions-01/MODEL.md) on generated
inputs, with no claims about historical frequencies, solver speed,
SPARQL answers, or general completeness of first-round pricing.
