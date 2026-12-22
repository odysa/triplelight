# Two waiting lengths close the last four-owner price

At **h = 4, k = 3, d = 2**, the deterministic causal minimax
ratio is **24/11**. Taking the largest ready batch attains this
[upper bound](runtime-batch-edge.md). The previous
[13/6 lower bound and failed scalar trial](runtime-batch-scalar.md)
left a gap of 1/66. The construction below uses two distinct lengths
for waiting lists. Any deterministic policy that tries to avoid one
expensive pair of scans by waiting eventually pays enough for
another feasible comparison.

This closes the 2,176-label census under the
[negative reservation contract](runtime-batch-cap.md#model-and-information).
The proof compares unit costs of full-exposure seeks against an
offline optimum with the same scan primitives. It allows arbitrary
earlier scan feedback, known fixed postings and no access to
uncommitted primary lists or future expansions. Randomized policies,
real graph runtimes and positive witnesses remain outside the claim.

## Which owners interact?

Use the [registered schedule](runtime-batch-stair-plan.md).
In the earlier two-event construction the two interleaved owners
occupied the last two positions in the second wider group. Put
them **first and last** instead. Empty internal positions separate
the comparisons. Even a width-four group can expose the same
coupling as a width-two group.

```text
learner       [ … donor donor ]   S₁ … Sₛ   [ p ··· o ]  up to two at a time
comparison         [ earlier block(s) ………… p ] ··· [ o and three more ]
                                                empty owners run alone
```

Take 32 owners, 16 bytes per retained owner, eight per head,
B = 512 and Δ = 16. At each position i expose F(i) = i+4 through
o, revealing all remaining owners at o+1. In an all-wait stop
reveal all immediately after the last waiter. The construction
uses at most 26 active positions. Both sides can take four owners
whenever offered before the final reveal. Afterwards the learner
has two lanes and the comparison a scalar.

Use q initial keys per early singleton, and D = 2q², Y = 3q²,
Z = 4q². Adopt the [interleaved pulses](runtime-batch-sponsor.md)
xᵣ = 4r, yᵣ = xᵣ+2, zᵣ = xᵣ+4. Fixed postings contain keys 2 and
6 modulo eight respectively through 8Z+6, with the second repeated.
Thus g(xᵣ) = g(yᵣ) = xᵣ+6 and g(zᵣ) = xᵣ+10. Each primary list
is unsupported. A sequence of length L uses the first L indices
of its assigned parity. Count one startup per owner separately.

## Constructing an input for a given rule

Simulate any deterministic rule, assigning each new batch only
after it commits. Initially a singleton gets keys 8i for
0 ≤ i < q. Stop after four consecutive initial singletons.
They cost 16q against 7q for a single four-owner comparison.
Otherwise t ≤ 3 such choices precede a wider group.

The wider group's last two owners alternate even x,z pairs for
D pulses, omitting the first x. This costs 5D−1. Their separate
singleton comparisons cost 2D each, since each gets D/2 pulses
and even the first z alone costs one turn. With an aligned x,y
owner present in the same comparison the donors instead need just
one movement per pulse between them. A comparison may also take
only the last donor, contributing D/2 movements, with the other
charged separately.

Assign the next s consecutive singleton choices even x,y lists,
length Y for the first and Z thereafter, each costing four per
pulse. Stop at 13 such choices. If another wider group appears,
let p and o be its first and last positions. Give p even x,y
and o odd x,y at the common length L, equal to D, Y or Z for
s = 0, 1 or ≥ 2 respectively. They cost 10L−1 together. Every
internal owner has an empty list.

For the three positions after o, a learner group covering one
gets odd x,z pairs on one owner. A group covering two alternates
those pairs between them. Omit the first x in either case.
The list length is L pulses. A lone owner pays 4L and the pair
5L−1. If a learner group runs past the target, assign empty
outer lists. The choices use only committed widths. There is
no dependence on later decisions in earlier revealed keys,
counts or expansions. This yields one fixed input per rule.

## Comparing bills

Group o with those three positions. A learner partition of those
three into two groups gives total cost 19L−2 for p, o and the
suffix, against 6L for the comparison at o plus p's contribution
to its own comparison. Three learner singletons add 3L+1 to the
learner and L to the comparison, increasing the leading scaled
margin by 9L.

For the earlier portion, end a comparison at p, taking that
owner, the waiting owners and a suffix of the donors. Work
backward in blocks of four, possibly shortening the earliest
block. Give every excluded donor its own singleton comparison.
Unused positions elsewhere run alone. All groups are feasible
by F. The comparison at each even block pays one fixed sweep
per pulse in its longest x,y sequence. Each waiting owner and p
uses one movement per own pulse, and each donor pair fits under
the same x trigger because D ≤ Y ≤ Z.

Write A for learner work and C for the displayed comparison.
Ignore startup, the first t singletons and constant pulse-end
deductions for this table. The turns column counts even-side
turns including excluded donors, so C adds three times that
column to D, the sum of waiting lengths, L and the 6L odd bill.

| s | Donors used in the aligned blocks | Even turns | 11A−24C |
|---:|---:|---:|---:|
| 0 | 2 | D | 0 |
| 1 | 2 | Y | 31D−11Y |
| 2 | 1 | D/2+Z | 20Y−11Z−5D |
| 3 | 0 | D+Z | 20Y+9Z−41D |
| 4 | 2 | Y+Z | 31D−52Y+29Z |
| 5 | 2 | 2Z | 31D+20Y−23Z |
| 6 | 1 | D/2+2Z | −5D+20Y−3Z |

For example with two waits the aligned block contains the last
donor, both waiters and p. Its cost is D/2+Y+5Z. Add 2D for the
other donor and 6Z for the target. The learner costs 5D+4Y+23Z
to leading order, giving the stated margin.

For s = 7,…,12 repeat the row for s−4, adding one complete
four-wait block of length Z. This adds 8Z to the margin. At 13
waits group both donors with the first waiter and use three
complete blocks on the remaining twelve. The resulting margin
is 31D−52Y+24Z.

With the chosen lengths, divide by q². The margins from zero
through six waits are 0, 29, 6, 14, 22, 30 and 38. The stop at
13 contributes two. The same displayed comparisons with Y = Z
cannot work throughout. Three waits require Y ≥ 41D/29 whereas
four require Y ≤ 31D/23. This obstruction concerns these specific
comparisons only.

Startups and the initial singleton prefix contribute O(1+q)
uniformly against all the wider replies. Their comparisons cost
Ω(q²). The four-initial-singleton stop separately tends to
16/7 > 24/11. Letting q grow gives a worst-case price of at least
24/11. The optimum can only cost less than the displayed comparison.

## Verification and finite losses

Registration `872ee39b8c89ba65a834901da2249396126978f5` preceded the
[generator](../bench/vldb/component_flow/batch_stair_receipts.py)
at `b74b64350a475dc236695509e961a7666f024eb9`.
The [ordered records](../bench/results/runtime-accounting/flow/batch-stair.jsonl.gz)
have decompressed SHA-256
`fa2c5e4d3cbaa6b45bc72410f6d980a8e209207b5d88b2b2ae61fb2ed5a8c026`.
The [summary](../bench/results/runtime-accounting/flow/batch-stair-summary.json)
retains all 2,176 earlier labels, three finite scales, two
successful choices of pulse lengths and two unsuccessful controls.

The 7,059 examples include 4,680 groups with interior empty owners
and 2,808 extensions past the target's end. Each scale checked
22,741 distinct observation histories. Three direct bills per
input agreed with the cursor simulation and dynamic program.
The comparison tied the optimum on 2,538 inputs and cost more on
4,521. At q = 1 all 2,353 learner bills were below 24/11 times the
optimum. At q = 2 and q = 4 the corresponding counts were 2,257
and 679. These finite prices retain startup effects.

```sh
python3 -B -m unittest bench.vldb.component_flow.test_batch_stair
python3 -B -m bench.vldb.component_flow.batch_stair_receipts replay
```

The second command regenerates all finite bills and checks each
line. Use `batch_stair_receipts write` with a fresh output
directory to generate an independent copy.
