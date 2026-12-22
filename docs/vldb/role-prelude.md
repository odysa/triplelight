# Delay preparation until a new minimum breaks encounter order

At the [first positive payment](role-startup.md), 624 ordinary
schedules use the same registration comparisons as a scan before
paying setup. Can those payments avoid setup altogether? This
experiment uses the encounter order already present in each
endpoint factor. It was designed after inspecting the startup
profiles. All counts are independent oracle projections.

```text
Ordinary    factor -> sorted maps -> probe every minimum
Deferred    factor -> try next original owner
                       match -> extend that cursor's prefix
                       miss  -> prepare once for this direction
                                restore prefixes -> ordinary probes
```

## A restricted prefix with a loss bound

Ignore the possibly missing class when numbering present owners
in their original encounter order. A missing class can never
receive a direct hit. Run the following rule per direction with
one shared preparation flag, initially false.

* Each unconverted cursor holds two counts. Its first $a$
  owners are reached and its first $b$ owners were reached on
  completed lists, $0\le b\le a$. Test a requested owner by
  encounter position. Below $b$ answer true, from $b$ through
  $a-1$ use the ordinary literal comparison, and elsewhere
  answer false. At list end set $b=a$. The fold consumer
  can walk this prefix and charge $a$ entries.
* Keep advancing the direct cut on every delivery. Only a
  minimum can issue a new registration. If all $m$ owners
  are reached do nothing further. Otherwise compare the
  minimum with the owner at position $a$. On equality pay
  the same record charge, then increment $a$. On any other
  outcome keep the comparison direction and switch before
  finishing this event.
* On switching, prepare the sorted maps once for this factor.
  Restore registers as below. Finish the failing lookup with
  the unchanged ordered search, reusing the one comparison
  if its rank is visited. Subsequent events use the
  [two-mask implementation](role-finger-state.md).

A direct answer depends on the last **literal**, while the
probe boundary depends on the last **minimum**. An intervening
alias may advance only the former. Retain the same literal
cut as the ordinary register throughout.

Let $r_i$ denote the sorted rank at original present position $i$.
Upon conversion take the union of bits $r_i$ for $i<a$ as $S$.
Those for $b\le i<a$ form the recent set $R$. Set $p=0$ for
$a=b$ and $p=1+r_{a-1}$ otherwise. Restore
$Q=R\cup([0,p)\setminus S)$. These assignments use at most
$a$ accesses to the rank map, retaining the most recent rank
during the scan.

**Proof.** Before switching, each arriving minimum either
registers the next distinct owner or finds all owners reached.
Every first registration is a genuine positive arrival. By
increasing order, no unseen rank newly delivered in this list
can already be below the saved minimum position. Consequently
every successful comparison would also have issued the same
rank under Finger. All registered owners in the current list
form the suffix from $b$ to $a-1$. If an owner remains unseen,
the last successful rank determines the exact ordered position,
or the position is zero after an end. If every owner is reached
the position no longer affects $Q$. Aliases do not move the
position. Thus the restored bits agree with the original probe
and direct states before deciding the failing minimum. This
proves equality of results, folds, budgets and later probes.
The prefix itself changes lookup comparisons.

Keep weighted payments, promoted terms and free star corrections
in factor order. If a registration hits a hard limit before
switching, leave both counts unchanged and use the original
refusal. At a switching event the representations before and
after conversion describe identical earlier evidence. Retain
the conversion on a retry or reconstruct the old counts before
replaying. Count setup and failed work as actually performed.
The price guarantee assumes a single preparation and a single
completed delivery of each event. Replaying abandoned work
would require separately charging retries.

### Tight comparison charge

Fix one direction with the original [binary insertion](role-lineup.md).
Each successful prefix comparison costs one. The original search
would compare at least once on a new issue. With every owner
reached the search would cost zero and so does the prefix.
There is just one switching miss per direction. It adds one
comparison if the original path lacks that owner, and none
if the original comparison can be reused. Thus at **every**
payment boundary the total is at most the original comparison
count plus one per activated direction, including setup. If
never activated, the full setup charge is absent. This bound
is tight for the rule. Encounter minima 6, 4, 2 in that order
and receive leader 1. The first comparison with 6 is useless
to the ordinary path that stops at 2. With the one-credit
adaptive setup, add at most one more per prepared factor, or
one total for shared setup credit.

### Conversion cost

Only the first issued registration can extend its owner's
prefix. Over the whole request, conversion accesses to the map
are bounded by the number of prefix registrations. An eager
implementation also visits each live header when that direction
activates. Retired cursors need no conversion. The price below
counts both terms at activation and assumes no change in the
number of charged direct records. The activation scan is extra
work even when it saves ID comparisons.

A lazy variant can convert only on first subsequent access to
the cursor. For a dedicated fused representation with physical
word width $w\in\{16,32,64,128\}$, encode the prefix by $S=0$
and $Q$ with its high bit one and lowest bit zero. The middle
$w-2$ bits suffice for two counts of $\lceil\log_2(w+1)\rceil$
bits. This marker is impossible under ordinary lookup. With
$S=0$, the skipped bits form a low prefix, so a high bit
requires a low bit. Keep the literal in its existing field.
The marker avoids a per-cursor tag but adds a check on access.
A shared readiness flag per factor is still needed. If an
empty slot occurs, a per-factor missing index supplies the
one-position correction to convert between encounter orders.
The physical cost of flags, the correction and header dispatch
is separate from ID comparisons. No change to worker allocation
or latency is claimed.

## Profile

The [separate scan](role_prelude.rs) replays the 46 original
inputs, reproducing the entire previous startup tape before
emitting the new fields. It checks every still-unconverted
prefix against the reached, recent, skipped and eligible bits.
The new [tape](../../bench/results/role-prefix-panels/prelude.json)
records, for forward then reverse, successful prefix registrations,
those still live at activation or termination, ordered comparisons
saved on success, the one-based global minimum ordinal of
activation or zero, its extra comparison, and live headers
examined at activation. It repeats the six fields for the
first-payment boundary, with zeros for no such payment. The
[checker](role_prelude.py) reconstructs direction order from
the actual activation ordinals and charges preparation in
that order.

| Boundary | Requests | No preparation | Activations | Headers scanned | Rank remaps | Unreused first misses |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary first | 1,248 | 624 | 936 | 936 | 48 | 0 |
| Ordinary final | 1,248 | 0 | 1,872 | 2,184 | 816 | 40 |
| Supplemental first | 800 | 274 | 738 | 738 | 30 | 90 |
| Supplemental final | 944 | 408 | 768 | 788 | 70 | 90 |

Across the ordinary requests 984 successful prefix registrations
occur before or at the first contribution. Each would already
have required a single ordered comparison. The gains at that
boundary therefore come entirely from deferring setup. Every
ordinary request eventually activates at least one map. Even
with reuse the complete work includes 40 extra comparisons
relative to binary setup on the active directions.

| Boundary | Original eager comparisons | Deferred binary | Deferred per-factor credit | Credit vs Linear, fewer / tied / more |
|---|---:|---:|---:|---:|
| Ordinary first | 12,743,976 | 12,685,640 | 12,666,332 | 312 / 624 / 312 |
| Ordinary final | 732,348,112 | 732,324,808 | 732,288,988 | 1,248 / 0 / 0 |
| Supplemental first | 5,035,158 | 5,003,796 | 4,928,688 | 374 / 346 / 80 |
| Supplemental final | 6,281,652 | 6,250,350 | 6,175,242 | 424 / 480 / 40 |

The deferred binary rule still costs **more** than the original
eager policy on 40 completed supplemental schedules. These
post hoc profiles compare logical counts only. They leave
the 16 wide controls on their existing fallback and do not
predict client response times.

## Replay

[Tests](test_role_prelude.py) restore all short legal encounter
prefixes, exercise alias updates, distinguish the two word formats,
check the sharp miss and inject an invalid switch.

```sh
python3 -B -m unittest docs.vldb.test_role_prelude
python3 -B -m docs.vldb.role_prelude
python3 -B -m docs.vldb.role_prelude "$ROW_ROOT" > prelude.json
cmp prelude.json bench/results/role-prefix-panels/prelude.json
```
