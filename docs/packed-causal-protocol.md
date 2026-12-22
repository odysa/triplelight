# Registered causal compressed-cache replay

The [placement proof](packed-placement-evaluation.md) uses complete
future information even with a prefix constraint. This follow-up
asks how much of that opportunity can be recovered using only the
current forced request and constant resident state. The 170 events,
both orders and offline optima are already known. The comparison
covers no held-out workload or timing.

## State and baseline

One online invocation receives one current source key, enclosing
interval, posting extent, per-frame widths and credit bounds. It
cannot inspect a future event, frequency table, previous rank list
or identities from the evaluator. Use one initially empty slot, a
call credit counter initially zero and a copy allowance initially
equal to the maximum payload. Counters use two 64-bit words.
An empty controller pays 16 B on every scan. An occupied controller
pays 176 B plus exact payload including those words. Replacement
drops the old entry before debiting the new one.

Compare with ordinary no-resident grouping charged at 16 B.
Separately verify whether the same per-request bounds hold at zero
controller charge. Never claim equivalence when these differ.
Use the prior conservative grouping bound on full posting `U` and
the minimum demand `E` for lower baseline and credited payload.
The empty action is exactly the 16 B reference, with zero difference.
Keep target and decoder costs unchanged.

## Decision

1. Always use an existing same-key fragment if a positive overlap
   with `E` is proven and the call rule permits it. Relay exactly
   those complete compressed frames present in the current scan,
   using unchanged validation and logical clipping. Do not replace
   a used entry during that same request.
2. On a miss, retain the old entry only if carrying it causes no
   immediate call excess. An unrelated request gets no benefit.
3. Consider a new whole `E` or any frame-aligned prefix or suffix
   of `E`, depending on the arm. Require enough copy allowance and
   credit for the fill. Also require enough credit to use it on
   one hypothetical immediate repeat of this same request. This
   test makes no assumption about whether a repeat will happen.
   Prefer largest payload, then fewer combined fill and repeat
   calls, then earlier start.
4. If only an old or new option is eligible, use it. If both qualify,
   compare four choices. `last` replaces, `stay` keeps, `large`
   keeps if the resident payload is at least as large as the offer,
   and `rent` keeps when its remaining score matches or exceeds that
   offer. On capture set score to payload length. Add realized
   savings on each hit up to the slot's maximum payload. On a rent
   decision to keep, subtract the incoming offer's payload. If
   neither qualifies, take the empty reference action.
5. In `free`, never spend an earlier call saving. In `bank`,
   allow a positive call excess only against already earned credit.
   Accumulate unused conservative reductions with saturation.
   In `bounded`, debit every acquisition against the copy allowance.
   Replenish it only by realized guaranteed savings, up to the
   slot's maximum payload. In `open`, record all copies without
   that gate.

## Scope

Cross ceilings of 4, 8, 16, 32, 64 and 128 KiB with both orders,
whole versus edge choices, the four replacement policies, two call
rules and two copy settings. Keep all 384 sequences of 170 calls.
Report per-prefix credit, positive hits, copy volumes, captures without
reuse, calls and guaranteed bytes. Keep all regressions, equivalence
classes and infeasible objectives. No time or speed claims.

Provide a prefix proof for both counters, a local bound on declined
opportunities under Rent, and an indistinguishable-prefix lower
bound for controllers without future information. Test tiny adversarial
and irregular inputs. Validate the frozen physical replay independently.
The two orderings have the same key population. Keep their outcomes
separate. No policy selection or threshold adjustment after capture.

Bind to `placements.json.gz` SHA-256
`d9f45c2f1f5c1fd934cb31f4c98d107c0ffe8fa23a8d5e84f1af04a16909474b`.
Use one low-priority local process and only the prior immutable rank
receipts. Freeze source before transfer. Limit collection to 600 seconds
and 32 MiB of public evidence before compression. Keep failures. Publish
logical transitions without private keys, physical offsets or corpus
identifiers.
