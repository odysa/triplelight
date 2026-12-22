# Exact stable keys for merging sorted packets

The [registered training panel](../../results/separable/check.md)
exposed many decoded but unconsumed heads on seven-row requests.
The packet boundaries themselves already break certain ties.
This gives an independently switchable refinement of the same
images, compatible with all three wire versions.

```text
Before     packet slice → full decoded row → priority queue → emit
After      packet slice → one or two IDs + canonical packet ordinal
                                            ↓
                                      priority queue
                                            ↓
                              unpack the winning suffix → emit
```

## A shortest universal prefix

Suppose all source tuples are distinct, and their packets are
disjoint canonical intervals. Each packet enumerates in a
requested priority. Each active packet has exactly one pending
candidate. Choose the shortest prefix of that priority whose
remaining roles are in canonical relative order. Compare these
prefixes lexicographically, then the original packet ordinals.
Return the winning tuple and advance just its packet.

**Lemma.** This yields the same order as full keys. Within a
tie, the remaining requested order agrees with canonical order,
since every known leading role is equal. For distinct packets,
their canonical intervals are disjoint and totally ordered.
Thus packet ordinal resolves the tie even if the candidates are
deep inside their packets. Within one packet the enumerator
already resolves it. The argument applies after any prefix of
outputs and with any filtered subsequence preserving packet order.

The prefix is shortest for unrestricted tuples among comparison
rules using an initial requested prefix and canonical packet
ordinal. If the unexamined roles have an inversion, take two
singleton packets agreeing on every role except this inverted
pair. Give the canonically earlier role values 0 and 1 and the
other role values 1 and 0. Canonical ordering chooses the wrong
packet. Known constants, restrictive domains or richer ordering
metadata may reduce the required information.

| Requested order | Compared IDs | Remaining priority |
|---|---|---|
| SPO | None | SPO |
| SOP | S,O | P |
| PSO | P | S,O |
| POS | P,O | S |
| OSP | O | S,P |
| OPS | O,P | S |

The reader still concatenates directly whenever the unfixed
roles are canonically ordered. It uses the table otherwise.

## No additional nominal image reads

For a single-ID key, obtain the primary ID at the packet's
requested rank directly from that role's sorted lane. The
primary run has the same boundaries in both tie orders. The
winning row's actual leaf can therefore differ inside the run
but references **the same packed ID**. On a win descend to the
leaf once and unpack only the remaining roles.

For a two-ID key, navigate to the leaf once at offer time.
Unpack the two IDs and retain a byte identifying the final
role's lane position. On a win unpack just that position. Even
a single packet covering the whole 64-leaf page fits. Both
approaches use the same range and page-header data as full keys.

For any fixed stopping point, the same candidates enter the
queue in both executions by the lemma. Every emitted candidate
costs exactly the old nominal reads, including crossing bytes
of a packed value. A candidate pending at stop saves the
unread suffix and, for single-ID keys, its navigation commands.
Neither case increases image reads. The projected implementation
therefore has these pointwise properties.

* It reconstructs exactly one full row per output.
* It performs exactly the same number of priority offers and
  cached header insertions.
* Total nominal image reads cannot increase. On completion of
  all slices the totals are equal.

The claims use the [byte and work definitions](separable-wire.md).
A zero-width column can make saved reads zero. Neither pointer
comparisons, heap growth, allocator size nor instruction cost
is bounded by the image-read proof. Early stop still seeds
every nonempty packet. A very fragmented relation can pay
linear pending state and linear first-output work.

## Activation and tests

Call `Relation::stable_heads()` on a constructed or reopened
relation. The setting is local to the object and leaves the
image unchanged. The independent checker accepts
`check-stable SPO IMAGE`. Plain `check` and the default
contract use full keys. The checker reports compiled sizes for
the three queue entries and one cached page descriptor. On
the development build, those sizes are 40, 32, 24 and 208 bytes.
For M active packets across P contributing pages the logical
peak immediately after seeding is M times the chosen entry size
plus P descriptors. Vector capacity slack and process overhead
are additional.

Fourteen unit tests now include constructed inversions and a
many-packet differential test across six policies, every order,
empty and nonempty prefixes, finite and unbounded ranges and
four stopping points. It checks actual rows, pointwise counter
inequalities and equality on completion. The shared default
harness passes 262 datasets. Reproduction from the standalone
worker directory uses an unchanged image in both commands.

```sh
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
    study/separable.rs -o /tmp/sep-heads
/tmp/sep-heads check "$SPO" "$IMAGE"
/tmp/sep-heads check-stable "$SPO" "$IMAGE"
```
