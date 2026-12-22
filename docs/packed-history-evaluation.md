# What a paid history can recover

In the [one-slot screen](packed-causal-evaluation.md), no choice
reduced source calls while saving more payload than it copied.
Waiting for prior sightings changes that result. **51 of 1,536**
registered delayed policies pass both conditions in **both orders**.
These are 18 distinct combinations of history length and paired
work counts. The signal is sensitive to acquisition cost. Charging
twice per copied byte and adding estimated ring traffic eliminates
all 51 joint successes.

**Later capacity check.** The original criteria above price retained
state, call reductions and a copy sensitivity. The subsequent
[direct-acquisition study](packed-credit-evaluation.md#where-the-ceiling-binds)
also charges vector descriptors while the lease is live. Four of the
138 positive corpus-order runs require 16,394 B at request nine against
a 16,384 B ceiling. These are policies 84–87 with a 64-request ring and
one prior sighting. None is among the 51 positives in both orders.
The original copy-based observations below remain unchanged.

No timings or default policy follow from this result. The evidence
is a causal replay of 170 forced source scans against a frozen
billion-scale directory. It does not measure which scans a live
optimizer would choose. Both orders are drawn from the same data
and were known at [registration](packed-history-protocol.md).

## Opportunity before considering a policy

All 170 groups belong to distinct queries. The smallest mandatory
posting comes from 95 different source keys. Of those keys, 65 appear
once, 16 twice, five three times, four four times, four six times
and one 18 times. An admission on the second visit needs a third
to earn any savings. Only 14 keys spanning 73 queries meet this
condition, leaving **45 potential hits** among all 2,658 queries.
An admission on visit three leaves 31. Some of those opportunities
exclude others because only one slot is available.

### Exact hit ceiling under relaxed resources

Let `D[t]` be the maximum hits through request `t`, ignoring payload
size and call limits. An opening is allowed by the sightings already
observed at that position. Each opening stores one key. Keeping it
through its `n`th occurrence, after capturing it on occurrence `m`,
earns `n − m` hits. Every nonempty optimal schedule either ends its
last hit earlier or has this form with some legal opening `i < t`.

```text
D[t] = max(D[t−1], n + max(D[i−1] − m))
```

The inner maximum ranges over legal earlier openings of the current
key only. Take it before inserting the current opening. Updating it
with `D[t−1] − n` permits no overlap between intervals. The recurrence
is linear in the number of requests given a map from key to the
current maximum. It prices an imaginary slot that can earn a full
hit on every subsequent use of the same key. No chronology-respecting
single-slot policy can exceed its count.

| Prior sightings required with unlimited history | Potential hits | Single-slot maximum in corpus order | Reverse maximum |
|---:|---:|---:|---:|
| 0 | 75 | 21 | 21 |
| 1 | 45 | 17 | 20 |
| 2 | 31 | 15 | 18 |

### Variable-width upper bounds

For a legal opening at `i`, write `q` for the lesser of its compulsory
width and its funded payload ceiling. For each subsequent request
of that key before the lease ends, let `v_j` be the lesser of `q`
and that request's compulsory width. No placement of length `x ≤ q`
can cover more than `min(x, v_j)` guaranteed bytes on that visit.
Allow complete, perfectly nested byte spans and arbitrary integral
cuts. Then the largest gross saving in this relaxation is `Σ v_j`.
The largest net saving after paying for the capture is
`Σ v_j − max v_j`. Indeed, increasing `x` up to the largest `v_j`
increases gross savings at least as quickly as the copy debit.
Beyond it the debit alone increases. With no future use, skip the
lease.

For each opening keep a running sum and maximum, and the best prefix
objectives before that opening. Update these on every subsequent
same-key event. Taking the best current total or the previous optimum
solves each relaxed objective independently in time linear in the
number of requests plus the number of same-key pairs. The witness
for the two objectives can differ. The bound allows alignments and
granularities that need not exist in the actual index. Small-instance
tests enumerate every disjoint lease chain and every possible integral
capture length.

## Charging a history

```mermaid
flowchart LR
    subgraph Earlier
        A[Current request] --> B[Miss permits immediate offer]
    end
    subgraph Registered
        C[Current request] --> D[Count exact prior starts in ring]
        D --> E{Affordable resident hit?}
        E -->|Yes| F[Reuse even if aged out]
        E -->|No| G{Prior count sufficient?}
        G -->|Yes| H[Offer at reduced ceiling]
        G -->|No| I[Hold old slot or release]
        H --> J[Apply original replacement and credit rules]
        I --> J
    end
```

For a history of `h` requests pay `8(h + 1)` B throughout the
schedule. Deduct it from both available owner funds and the total
slot ceiling. The same physical bytes satisfy both limits. This
leaves `ceiling − 176 − 8(h + 1)` B of maximum resident payload.
The original two counters remain charged while idle. The ring always
observes the current immutable posting's start before writing it,
including on misses and declined offers. A previous sighting gates
acquisition only. The ring never validates data.

All funded empty-slot bounds match the no-slot reference request by
request, at 220 calls total. Every policy stayed within every prefix.
The table shows the ideal single-slot hit maximum, best observed
hit count, and number of **192** choices that reduce both calls and
the one-for-one payload balance at that setting. Entries are ordered
corpus / reverse. A positive savings-minus-copy balance is required.

| History | Required | Ideal hits | Observed hits | Joint reductions |
|---:|---:|---:|---:|---:|
| 1 | 1 | 14 / 8 | 14 / 8 | 0 / 0 |
| 1 | 2 | 0 / 0 | 0 / 0 | 0 / 0 |
| 4 | 1 | 16 / 14 | 16 / 14 | 36 / 24 |
| 4 | 2 | 14 / 1 | 14 / 1 | 0 / 0 |
| 16 | 1 | 17 / 17 | 17 / 12 | 32 / 6 |
| 16 | 2 | 15 / 13 | 15 / 13 | 32 / 56 |
| 64 | 1 | 17 / 18 | 9 / 16 | 34 / 4 |
| 64 | 2 | 15 / 15 | 15 / 15 | 4 / 24 |

The original 128 KiB offline prefix witnesses also fit the original
bounded-copy rule. In corpus order that plan copies 452,417 B to
save 1,206,984 B. Its minimum remaining stock is 36,580 B. In reverse
it copies 476,169 B to save 1,108,513 B with a minimum of 51,004 B.
These figures reconstruct the old clairvoyant witness without any
history debit. They are a reference, outside the gated search.

## Paired evidence

Of 1,536 delayed choices per order, 138 in corpus order and 114 in
reverse achieve both gains. The 51 common successes include 26
bounded-copy choices. Every no-gate paid control fails this joint
test. The examples below were selected after seeing the results.
They show diminishing gains and reversals as well as successes.

| 64 KiB whole Last, no credit spending, open copies | Group calls | Saved B | Copied B | Hits | Unused fills |
|---|---:|---:|---:|---:|---:|
| Corpus, no history | 216 | 252,048 | 3,058,898 | 5 | 124 / 129 |
| Corpus, paid 16, no gate | 216 | 252,048 | 3,058,898 | 5 | 124 / 129 |
| Corpus, paid 16, two sightings | 214 | 338,987 | 311,148 | 6 | 2 / 6 |
| Reverse, no history | 216 | 252,048 | 3,058,866 | 5 | 124 / 129 |
| Reverse, paid 16, no gate | 216 | 252,048 | 3,058,866 | 5 | 124 / 129 |
| Reverse, paid 16, two sightings | 216 | 337,552 | 308,342 | 6 | 3 / 6 |

At the same ceiling a four-entry history with one required sighting,
bounded copies, edge Stay and call credit saves 224,925 B and copies
158,075 B in corpus order. In reverse it saves 170,211 B and copies
121,969 B. The call counts are 219 and 218. Those are the largest
minimum net gains across the two orders, 48,242 B before accounting
for the history's own traffic.

Against the matching charged policies without the gate, delaying
admission increases calls in 223 corpus comparisons and 307 reverse
comparisons. In 662 corpus and 792 reverse cases there is no hit.
One four-entry delay requiring two sightings eliminates all 458,774 B
of a corpus control's savings while still copying 55,302 B. A 64 KiB
whole Rent arm using 16 requests and one sighting gains 72,855 net
bytes in corpus order and loses 74,668 in reverse. Every comparison
and its original, unpaid counterpart is in the replay.

### Post hoc traffic sensitivity

The primary comparison counts each copy once. A second sensitivity
prices both input and output traffic of that copy. Separately add
`8[(h + 1) + 170(h + 3)]` B to initialize the ring, compare each
entry, write one start and read and write the cursor. These are
logical prices. They exclude cache-line effects, entry metadata,
decoder work and actual kernel traffic.

| Copy factor | Add ring traffic | Joint successes in both orders | Distinct work outcomes |
|---:|---|---:|---:|
| 1 | No | 51 | 18 |
| 1 | Yes | 44 | 14 |
| 2 | No | 4 | 1 |
| 2 | Yes | 0 | 0 |

Here distinct outcomes group by history length and the two triples
of calls, bytes saved and bytes copied. The stricter accounting
exposes acquisition as a remaining cost. It motivates a separate
test of direct placement into a retained buffer.

## Replay and failures

Source `593e76afe7e1e2da5876924fa58731ee787639e8` was public before
transfer. One low-priority Python 3.14.5 process on shared arm64
Darwin used the prior immutable sparse evidence. All 783,360 steps
completed. The [receipt](../bench/results/vldb-packed-source-fences/history.json.gz)
retains 1,515 distinct complete traces. The private cross-check
independently resolved 207,324 eligible edge extents, grouped from
the other end, and verified every transition. It found 1,570 and
835 hits respectively where a fresh admission would have failed the
sighting gate. An initial synthetic test expected such a hit on an
uncertain interior extent. Its split would cost two calls against
one, so the correct outcome is refusal. Tests retain that negative
and exercise actual aged hits on an exact span.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-source-fences/history.json.gz
python3 -B "$p/history_replay.py" "$a" > history-report.json
python3 -B "$p/history_sensitivity.py" history-report.json > sensitivity.json
shasum -a 256 "$a" history-report.json sensitivity.json
python3 -B -m unittest discover -s "$p" -p 'test_history*.py'
```

* Archive `67ff921ff0ff1185101109645965f86ea8275eddba05986d21d70e7790882f7e`
* Report `47b9a38a7ab12e55a5841822c60c29da2a462a7603210e6977ffc5cd69fd2d74`
* Sensitivity `200eb14c7c47476632f8fb8a2d406c2b1065313fdb7ff79d206919126d0f223d`

The [original inputs](../bench/results/wd-native-routing/README.md)
allow physical verification and recollection. Anonymous counters
alone cannot establish the private physical prices.

```sh
python3 -B "$p/history_check.py" "$WDBENCH" "$WDSTORE"
python3 -B "$p/history_study.py" "$WDBENCH" "$WDSTORE" new-history.json.gz
python3 -B "$p/history_replay.py" new-history.json.gz > new-report.json
cmp history-report.json new-report.json
```
