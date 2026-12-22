# A single scalar at the two-posting boundary

With two fixed postings, h = d+3 and d ≥ 3, the optimal deterministic
causal worst-case price is **11/5**. Saturation costs up to
[20/9](runtime-batch-edge.md), and the strongest previously published
calculation in this series left a gap of 1/45. One deliberate
singleton closes it. This is a bound on request counts in the
[negative reservation game](runtime-batch-cap.md#model-and-information),
where each scan starts fresh, the learner cannot inspect an unchosen
owner's list and the comparison can see all lists and ready counts.
It says nothing about elapsed time, positive support or the best policy
on a real graph. No engine setting changes.

## Rule and proof

Saturate until the first batch start c where the learner has exactly
d available heap slots **before** clipping to ready owners. Take one
scalar there, then resume saturation. The comparison's allowance from
that point on is a scalar. The [registration and diagram](runtime-batch-scalar-plan.md)
show how that extra cut changes the boundary geometry.

Use the [interval charges](runtime-batch-edge.md#charging-a-shared-trigger-exactly-once).
An interval of the comparison T with v participants has cost 2+v.
With b assigned learner turns its charge is at most 2b+2v.
Each assigned true singleton saves one movement. For a one-owner
intersection at an edge, a double movement can instead be paid by
transferring the incoming one to the outside interval whose turn
caused it. At infinity the participant's startup serves as the
local unit and only the incoming movement can transfer. Other
startup charges match directly.

Any interval assigned at most two turns has ratio at most two before
receiving transfers. This covers all but the following cases.

**Earlier batches.** Every internal learner group strictly inside
one ends no later than c and has at least d+1 owners. A comparison
batch meeting three groups must use exactly (1,d+1,1) and all h
positions. Its internal group had allowance d+1, so subsequent
comparison batches are singletons. Earlier groups could use full
learner width when ready, so earlier comparison batches meet at
most two groups. Transfer from the two edges. For three assigned
turns and three participants the remaining charge is 10 against
five. Extra participants add at most two each. A late recipient
is a singleton with charge at most five against three. An early
recipient with two or more participants has ordinary ratio at most
two, and bill at least four. Pairing the two intervals therefore
costs at most 19/9 including the transfer. The same singleton
estimate covers an early recipient with one participant.

**Crossing c.** If there are at least two earlier intersections,
they already contain at least d+2 owners since every internal
earlier group has at least d+1. Only the true scalar can remain.
With just one earlier intersection the suffix has at most d+2
owners. A four-group crossing therefore has exactly the following
form.

```text
earlier suffix      scalar     full group    final prefix
      1                1           d             1
```

In any shorter crossing with three assigned turns the true scalar
saves one, giving at most 11 against five, plus two per extra
participant. No transfer is needed there.

The four-group crossing occupies all h positions. Every earlier
comparison batch meets at most two groups and every later one is a
singleton. As above transfer from both boundary intersections.
Including the true scalar, the remaining charge is at most
16−3 = 13 against six. Missing assigned groups only reduce this
bound since each additional assigned group would add at least
three per denominator unit, and each additional participant
without an assignment adds at most two. The late recipient costs
at most five against three. Pairing with an early recipient of
size at least two gives at most

```text
(13 + 8 + 1)/(6 + 4) = 11/5.
```

Each recipient gets at most one transfer since it shares just one
boundary group with the sending batch and only one turn in that
group can be charged to the receiving interval. A full earlier
triple already forces every later comparison batch to be a
singleton. The two exceptional cases cannot compete for a recipient.

**Matching lower bound.** In the
[first nonsingleton construction](runtime-batch-cap.md#forcing-the-first-nonsingleton)
take initial intersection width two. Taking h initial singletons
already gives 3h/(2+h) ≥ 11/5. Otherwise d+1 remaining owners need
at least two groups. With 3+z intersections in all, their singleton
count a satisfies

```text
a(d−1) ≤ (2+z)d−(d+1),     a ≤ 1+z+⌊z/(d−1)⌋.
```

The shifted charge is at least [4(3+z)−a]/(5+z). At z = 0
this is at least 11/5, and the numerator increases over 11 by at
least z[3−1/(d−1)] ≥ 11z/5. The lower limit holds against every
deterministic policy, including ones using completed scan feedback.

## Reproduction and failures

[The plan](runtime-batch-scalar-plan.md) was registered at
`e082915a2eab9f5fecf69c9b91fff3f809322bfd`. Keep two failures.

1. At `700865deac9fe73bbae8ed866dc2b39fd02d906f` a schedule
   assertion rejected the prescribed second width two. For h > 4
   it was feasible, but both rules actually chose h−2. The
   [271 initial records](../bench/results/runtime-accounting/flow/batch-scalar-incomplete.jsonl.gz)
   survive. A [correction](runtime-batch-scalar-plan.md#correction-after-an-aborted-first-generation)
   retained all original inputs as forced-width controls and
   added a separate post hoc width h−2.
2. At `7f3a00d9bbdae148f6f6fa4d060b390caa908b7a` the prefix
   check detected an additional null field on the four earlier
   canonical schedules. The [second archive](../bench/results/runtime-accounting/flow/batch-scalar-extra-field.jsonl.gz)
   survives in full. The verifier requires exact agreement with
   the first prefix and with the second archive after restoring
   only those redundant null fields on ordinary schedules.

The [generator](../bench/vldb/component_flow/batch_scalar_receipts.py)
at `d25447ae14fe7845fc2910f33e1555b043047267` produced
[3,093 ordered records](../bench/results/runtime-accounting/flow/batch-scalar.jsonl.gz).
Full regeneration matched the decompressed SHA-256
`88e7d75e7003197bd3ef24acba99e6dac5cd0d64265e7e748efb67fe85d32a86`.
The [summary](../bench/results/runtime-accounting/flow/batch-scalar-summary.json)
checks 51,480 interval bills, 16,365 ordered replies, 896 direct
scan bills and 180 aligned comparisons that all matched the optimum.

The single-scalar policy reduced work on all 44 shifted and 22
coupled attacks against saturation with k = 2. **It increased work
on every corresponding attack aimed at itself and on all 44
identical-owner controls.** The original 44 forced-width controls
gave 42 ties and two increases for the actual rules.

Across the 2,176 labels, 2,175 are now exact. The unresolved
case is h = 4, k = 3, d = 2. On the q = 16 coupled input aimed
at the singleton rule, it cost 6,167 against an optimum of 2,842,
exceeding 13/6. That rules out this particular extension. The
general interval remains [13/6,24/11].

```sh
python3 -B -m unittest bench.vldb.component_flow.test_batch_scalar
python3 -B -m bench.vldb.component_flow.batch_scalar_receipts replay
```

Use `batch_scalar_receipts write` with a fresh output directory to
produce a separate copy. All traces derive from generated keys and
the earlier archive digests.
