# Price the compulsory pieces around a retained interval

The [earlier native result](packed-pressure-native-evaluation.md)
reached the fixed-call peak with simple replay sizing. Further
reductions in allocation volume required a high number of planner
comparisons. The minimum-descriptor one-buffer policy declined
both deliberately adverse openings. This analysis targets these two
weaknesses offline. All experiments use the same compressed source
geometry and synthetic workloads as before.

## Hypotheses and objective

Use an immutable contiguous request `L K R` and retain all complete
frames in `K`. Keep the physical cap `C`, no extra reads of retained
bytes, one array for temporary data and complete ordered submissions.
For a budget `b` at least the original minimum `m`, first minimize
submitted vector descriptors, then calls, then single-buffer capacity.
Measure the minimum local capacity under both conventions.

* **Separate** reserves the maximum temporary payload and the largest
  simultaneously needed view table separately. This is the contract of
  the prior one-buffer source.
* **Arena** reuses table bytes between calls. In a mixed submission the
  table starts at the aligned base and its temporary payload follows.
  A scalar submission may overwrite the same bytes after completion.
  The table remains live throughout every partial return. This is a
  different placement from the Rust worker. Include its extra heap
  request relative to a distinct caller table.

The known [boundary count result](packed-alignment-evaluation.md)
suggests that all descriptor-optimal, then call-optimal solutions
force the same piece counts on both outside regions. Try to use
their minimum possible residual widths and their stability over
capacity changes. Avoid repeating six directory traversals per
binary search step. Include explicit lower bounds, a direct case when
both outside call counts are at most one and unfavorable work cases.
Measure additional directory comparisons and jumps, including the
initial counts. Keep the same forward grouping when sizing replay
directly to its largest missing group as a simple control. Also
price the minimum replay allocation under the same missing calls.

Use `b=m` for the full demand and `b=m+1` as a separate sensitivity.
Never silently spend that extra call. Include smaller compulsory
demands at the same full-demand allowances. Do not assume the pressure
optimum is monotone under clipping once descriptor and call choices
change. Preserve every funding failure. Check a short retained-frame
case that cannot guarantee enough slack for an arena table.

## Verification and transfer

Verify the exact objective by enumerating contiguous partitions
on all one-to-four-frame sequences from `{19,59,91}`, all held
intervals, physical width breakpoints and allowances `m,m+1,m+2`.
Independently test attainment and infeasibility one byte below
each positive optimum in the larger transfer. Check the combined
control against every earlier minimum-descriptor opening and all
five replay windows of each synthetic case. Separately validate the
arena occupancy proof. Include cases in which an arena increases
requested heap or fails to improve the full-sequence maximum.

The WDBench transfer uses the pre-existing private directory receipts
and the earlier paid schedules, without store reads or a new query
run. Use all 5,684 distinct opening keys, weighted by their 54,870
occurrences. Reconstruct full and compulsory spans. Only the existing
matched hit identifies which interval to retain. Compare replay of
that same interval as a conditional calculation, separate from
observed request histories. Keep an anonymous local-width certificate
with no absolute positions or terms. Report separate unique and
occurrence-weighted totals. This dataset has already been analyzed
for other policies. Among the full keys, 4,477 are known to need at
most one outside group per side. None need four descriptors. Keep
the wider synthetic controls.

Pin the solver before full transfer. Use one low-priority Python
worker, at most 300 seconds per pass, at most 1 GiB scratch and
32 MiB total published evidence. Keep failed attempts and all
unfavorable controls. No timing claim, production code, new Rust
build, live data read or VM work is included.

* Alignment archive `0beb12630d3123263e8350f17da7d8c6bd1a08751ea6121545fe03d8938b86b9`
* Native sequence archive `a275ad4e1fab557b3a4f337db254ed383a2a582a8a4da9b60c9ffd602b73a851`
* Native solver geometry `ae305420dea3f2444c1ee90e855f1c9f5a67df3e890c7a0d21b65987fc0a0e0f`
