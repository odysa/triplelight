# A narrow budget interval for tied gap orientations

The [registration](../../study/fixtures/lane-panel.md) at
`031e7ec198ce605b0b2cfb4a65bbd0eed56d11e1` precedes all
294 synthetic launches. All 146 admitted images answered correctly.
148 attempts refused the resident allowance, with no image.
The [raw ledger](lanes.jsonl) has SHA-256
`2ae97ec79345157f064441a845d91d52d6351b05a74d95a0e782004783ec8bbc`.
Each accepted wire reconstructed byte for byte and the independent
forecast and transfer prices matched. This concerns just the slot
bijection. There are no time, machine I/O or complete RDF size claims.

```text
Before   31 length-33 cycles → four shared cycles → one direction per gap

At 1632  split only the first family → five cycles → opposite gap choices
At 1776  four cycles → two successor arrays → either direction immediately
```

On 1,023 slots and 400 subsequent calls, the following figures count
logical array bytes inspected. Uniform is the cheapest affordable
uniform direction on subsequent calls, including hindsight. Mixed
is the variable split selected by the original profile. All considers
uniform, mixed and two-direction alternatives. Caps are resident
vectors and exclude a fixed 32-byte header.

| Case | Cap | Uniform | Mixed | All | Selected |
| --- | ---: | ---: | ---: | ---: | --- |
| Partial | 1,355 | 45,600 | refused | 45,600 | Posting |
| Partial | 1,356 | 45,600 | 48,800 | 45,600 | Posting |
| Partial | 1,631 | 45,600 | 48,800 | 45,600 | Posting |
| Partial | 1,632 | 45,600 | 16,000 | 16,000 | Mixed |
| Partial | 1,776 | 45,600 | 16,000 | 9,600 | Dual |
| Roles exchanged | 1,632 | 45,600 | 86,400 | 86,400 | Mixed |
| Different family | 1,632 | 45,600 | 48,800 | 48,800 | Mixed |

The one-byte increase to 1,632 makes a new cut feasible. The worker
preserved every shared interval except for the repeated boundary
between two adjacent 33-cycles in the first family.
Consequently 132 representatives become 165. Of those, 16 switch
orientation. The predicted routing advantage survives the new
positions when roles persist and reverses when they exchange.
The next family receives all ordinary directions because it was
absent from training. Its calls still pay the additional 8-byte tag.

At 1,632 the mixed choice charged 2,784 bytes of planner scratch,
1,060 of builder scratch plus the index, and 201,648 verification
reads. The coarsest posting control charged 2,128, 776 and 184,512
respectively. Including raw inputs and both wire and index buffers
where simultaneous, their vector bounds are 15,572 and 14,972 bytes.
The mixed worker inspected 8,168 source bytes at discovery, 12,276
input bytes at pricing and 660 source bytes in traceback. Planning
also included 79 conflict tests, 132 gap prices, 16 local relaxations
and eight cross-chain extensions. The 29,600 transfer-read advantage
exceeds just the incremental validation charge of 17,136. Unpriced
CPU, scratch traffic, opening and setup preclude a net saving claim.

On the 64-lane case at 136 bytes, the best single-payload choice
spent 15,360 transfer bytes versus 43,520 for a uniform direction.
The 128-byte duplicate spent only 5,120. With exchanged roles the
selected single payload spent 92,160. This is the [arithmetic
dominance result](../../study/fixtures/lane-partitions.md#two-physical-directions-as-a-control)
in action. On the random permutation and cyclic shift the single
optimizer chose the ordinary orientation and lost to the opposite
uniform choice on subsequent traffic. The mixed-period input favored
the other uniform orientation and also lost to hindsight.

### A further limitation

A post hoc accounting example narrows the 1,632-byte result. Keep
the coarsest posting image at 1,332 bytes. Duplicate the inverse of
only the one *entire* active cycle, chosen by the profile. A rank
bitmap on 132 representatives takes 36 bytes and the 33 predecessor
fields take 132, totaling 1,500. Direct queries still read 24 bytes.
Inverse hits read 36 each, including 20 for the shared interval,
12 for the rank lookup and four for the predecessor. This would cost
12,000 bytes for the 400 balanced requests on that family in either
role assignment. A miss pays eight extra for its membership test.
This is an analytic example outside the registered policy set.
It uses a partial replica and was never built or timed. It shows
why the single-payload result cannot be generalized to all indexes
at this budget.

### Replay

The [complete table](lanes.txt) retains all cases. The three choice
columns show decoder initial, arithmetic width (zero for a directory),
resident bytes and transfer reads. A dash is a cap refusal.
Run from the radical directory.

```sh
python3 -B study/fixtures/lane_panel.py results/staircase/lanes.jsonl \
  | cmp - results/staircase/lanes.txt
```
