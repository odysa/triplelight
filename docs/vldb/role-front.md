# Sharing the current list cut with direct evidence

This [registered price packet](../../bench/results/role-prefix-panels/borrowed.json)
predicts the `borrowed` guard at all 2,208 [previously fixed cuts](role-implicit.md).
The guard reads the last delivered ID from the active list. The two
evidence masks still distinguish earlier lists from the current one.
The row also recovers its lookahead using that same last ID.
The hash fallback keeps its original register and list format.

```text
Before  pending + optional next -> list pop -> hit -> last ID in every register
After   five-word list pause    -> list pop -> hit -> unchanged two-mask updates
                ^                         |
                +--- last ID on each pop -+------> recent-rank direct test
```

## A pause with no unavailable ID

The row merges increasing, distinct owner minima and a heap
of pending aliases. On resumption, open a span only for the
previous pending head, or continue an alias span at its saved
position. Push at most the next visible member. Then reuse
the lookahead head, if present, or request the next head once.
Keep this freshly fetched option in a local variable. A fresh
`Some(0)` is a valid first head even at the all-zero initial state.

At a pop store five words `(from,end,owner,last,next)`. The first
two are `usize`. All three IDs are `u64`. The all-zero initial
state has no pending action and no cached head.

| Pop | Saved range | Saved owner | Last |
|---|---|---|---|
| Head $h$ | $(1,1)$ | $h$ | $h$ |
| Alias $v$ at $i$ with $i+1<e$ | $(i+1,e)$ | Alias owner | $v$ |
| Alias $v$ at $i$ with $i+1=e$ | $(0,0)$ | Ignored | $v$ |

A strict range means a pending suffix, even if a later mask scan
will find it empty. Expand the two equality codes before invoking
any range operation. Increment $i$ only when $i<e$, so even the
largest representable end is safe. On a head pop there is no
cached head. On an alias pop any cached head $h$ obeys $v<h$
by the merge comparison. Write `next=h` when present and
`next=last` otherwise. Thus `next>last` recovers presence.
This works for the full ID domain and uses no heap alignment
assumption or illegal discriminant.

On each merge pop update both words before any suppression can
resume the loop. An alias may be the last in its span **and** the
last delivered positive event before suspension. Its ID must survive
even though its pending range is empty. For example, after reading
owner 0 with aliases 1 and 2 before owner 5, a suppressed 1 followed
by retained 2 leaves `(0,0,_,2,5)`. Retaining the owner instead
would incorrectly miss a target literal 2. If the visible mask hides
the suffix, the old deferred scan still runs on resume. Neither
the directory nor the compressed index supplies a replacement ID.

Induction gives the same state after every raw pop. The heap has
the same members and the next span scan, if any, starts at the same
index. It performs the same directory read on the same resumption.
The next decision therefore chooses the same head or alias. This
preserves raw pops and suppression decisions, including when many
suppressed members precede an end. During the internal loop `last`
is a **raw** pop, so it is unsafe to publish a direct test then.

## When the borrow is legal

For the selected guard let $S$ be the seen owner ranks and $Q$
the flags. At every completed cursor event a member of $S\cap Q$
was first delivered during the current list. Direct evidence for
target owner $j$ and literal $z$ satisfies

$$j\in S\ \wedge\ (j\notin Q\ \vee\ \mathrm{last}\ge z).$$

Every member of a reached owner has the same incident fiber on this
side. With strictly increasing IDs, passing its target literal in
the current list would already certify that literal in the unfiltered
list. A retained alias can cross this boundary while leaving both
masks unchanged. Earlier lists have already passed all their members.
Only a recent rank needs a comparison and then a live row is present.

* At opening both masks are empty. A fresh, unadvanced cursor may
  have no row.
* Return each retained pop through the ordinary register and
  discovery logic, including skipped leader probes and advances of
  the search boundary on misses. Only remove the register's copy
  of the literal.
* Pass the row's final ID to the direct test on a recent rank.
  Do not increase the comparison count when a rank is absent or
  belongs only to an earlier list. An implementation can obtain
  `Option<u64>` from `current.as_ref()` and unwrap only here.
* On a list end clear $Q$ before making the row unavailable.
  The exhausted-row fold reads $S$ exactly as before.
* Abort the whole search on a metered failure. It is unsafe to
  expose partially registered evidence or to resume without rolling
  back the entire uncommitted step. No handler may observe a
  half-finished suppression loop.

This argument assumes every published positive delivery advances
the literal cut for this guard. It does not justify modifying another
policy that trims a delivered hit without updating its direct clock.
Literal meetings, free identities, promoted target occurrences and
selection weights are unchanged.

## Layout probe

The [source extraction](role_front_layout.py) reads the declarations
directly from `973cb44a69d03efcf5f754e8e216c7eca057ed6d`. Run it in a
checkout containing that commit. It compiles declarations, with the
new row and register represented separately from the worker. There
is no allocator, query or comparison benchmark in this probe. On
`aarch64-apple-darwin` with rustc 1.100.0, the old next and pending
options occupy 16 and 32 bytes. The five-word state occupies 40
bytes at alignment eight. Both `Row` and `Option<Row>` go from
160 to 152. Confirm the actual worker types separately when
changing compiler, architecture, field layout or container.

| Largest axis | Register bytes before / after | Full cursor before / proposed | (Key, Cursor) before / proposed |
|---|---:|---:|---:|
| 0–32 | 16 / 8 | 384 / 368 | 400 / 384 |
| 33–64 | 24 / 16 | 392 / 376 | 408 / 392 |
| 65–128 | 40 / 32 | 408 / 392 | 424 / 408 |
| Over 128 | 16 / 16 | 432 / 432 | 448 / 448 |

The last row preserves the hash guard and the old pause. Its
16-byte register excludes the hash table. The middle band uses
two `u64` masks. The upper band uses two pairs of `u64` lanes to
avoid padding a register to a larger alignment. The first band
uses two `u32` masks. The enclosing values include inline
collection descriptors. No allocator size follows from live
values alone, and usable map capacity need not equal bucket count.

Forty bytes is sharp for the following *opaque field* interface
only. A continuation must recover all five fields without reading
another store. Give the owner, last and cached next independent
choices in disjoint increasing intervals of size $2^{60}$. Do the
same for the two strict span positions. These $2^{300}$ admissible
tuples need more than four words. This count assumes independent
fields in the abstract interface. A physical directory could use
much narrower offsets, or another store could reveal the owner.
It is no lower bound on the whole operator.

Two alternatives are outside the packet. First, the cursor's
`[usize;3]` order is constant for each of the two maps. Supplying
it from the call site on every advance, including one-way search,
removes a further 24 bytes in these declarations. Second, one could
change the wide fallback too. Replacing its list only, then also
borrowing the literal for the generation comparison, yields proposed
cursor widths of 424 and 416. The layout probe prints both
hypotheses after the three mask bands. Neither change is required
for the selected experiment.

## Prospective prices

Reuse the [frozen simultaneous cuts](role-small.md) with the
same dispatch widths including the absent class, selected
representatives, growth charges and discovery costs. Overlay the
**register alone** on the table and factor costs at each live count.
The second eight bytes from a shorter row are outside that existing
meter. Do not add independently maximized peaks or multiply these
prices by the number of iterations. The packet schema, schedules
and acceptance rules are the same as [Implicit](role-implicit.md),
including the permissible variation in unordered meeting probes.

| Inputs | Attempts | No start | Wide | Occupied lower | Usable lower | Selection-only peak lower |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary | 1,248 | 0 | 0 | 1,248 | 1,132 | 272 |
| Additional | 960 | 48 | 16 | 896 | 885 | 780 |

Compare each trial only with its own Implicit control. Expect all
other cases to tie. The predicted occupied differences sum to
51,328 bytes in the first group and 109,592 bytes in the second.
The usable differences sum to 50,400 and 109,504 bytes. These
totals add independent trials. No single process has that saving.
The optional wide-register model reported by the script is a
sensitivity calculation. It is excluded from the packet.

The [merge tests](test_role_front.py) enumerate every partition
of up to six sorted terms, with three treatments for each alias
(unread, suppressed and retained). Cases include zero and the
maximum unsigned ID. There are 6,691 list instances, 24,410
observable positive cuts, 3,992 of those on a final alias, and
143,378 target decisions. The reference sorts the owners and
retained members directly and separately predicts when each
compressed read may occur. These are model checks.

```sh
python3 -B -m unittest docs.vldb.test_role_front docs.vldb.test_role_implicit
python3 -B -m docs.vldb.role_front --generate > borrowed.json
cmp borrowed.json bench/results/role-prefix-panels/borrowed.json
python3 -B -m docs.vldb.role_front
python3 -B -m docs.vldb.role_front_layout > front_layout.rs
rustc +1.100.0 --edition 2021 -Dwarnings -o front_layout front_layout.rs
./front_layout
```
