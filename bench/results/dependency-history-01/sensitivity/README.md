# Sensitivity of the dependency spelling comparison

**The registered criterion failed.** Meeting passed three of the four
primary cells. On repeat HTTP its direct / inverse time ratio was 1.1032,
above the 1.05 limit. This follow-up keeps every observation. The omissions,
alternative direction rules and proposed order below are exploratory.

## Replay from the public files

Run here with Python 3.12 or later and its standard library.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test
python3.12 -IBS -Werror replay.py --output regenerated
```

The last command also saves the verified tables in a new directory. The
default input is the [spelling study](../spelling/README.md) next to this
directory. Use `--spelling PATH` for a different location. The script
requires no executable from the study, private files or network access.

`packet.py` pins the uncompressed bytes of `calls.tsv.gz`, `checks.tsv.gz`,
`sessions.tsv`, `diagnostics.tsv` and `analysis.json.gz` in that packet.
It reconstructs the eight-arm assignment and request order, aligns all
121,344 calls with their status records and checks the six columns of
each measured call. `replay.py` recomputes the comparisons from those clocks,
checks them against the archived grade and compares all 16 tables here
byte for byte. The checks cover all original spelling choices, strict
losses and paired omissions. Displayed ratios have nine significant digits.
Decisions use integer products before rounding. The historical answer and
eligibility checks are described in the spelling study. This replay runs
no engine and makes no new measurements. Repeated requests, shared
panels and paired orders preclude an independent-sample interpretation.

## Registered results and losses

Each primary cell has 37 review panels, eight blocks and two spellings.
The direct ticket form `t` asks `?x p+ ?y`. The inverse `i` asks `?y ^p+ ?x`.
Both bind x then y. N is stock, M is meeting. Ratios below one mean the
numerator took less time. The three counts compare M with N for the same
panel, spelling and block, preserving ties across all 592 comparisons.

| Cell | M direct / inverse | M held | N held | M / N both | M faster | Tie | M slower | Pass |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Embedded first | 0.9648 | 1.0324 | 1.8994 | 0.6191 | 523 | 0 | 69 | yes |
| Embedded repeat | 0.9986 | 1.0130 | 2.0688 | 0.6123 | 516 | 0 | 76 | yes |
| HTTP first | 0.9705 | 0.9669 | 1.1448 | 0.8542 | 468 | 0 | 124 | yes |
| HTTP repeat | 1.1032 | 0.9111 | 1.1971 | 0.9415 | 456 | 0 | 136 | no |

Each ratio is the geometric mean of eight paired ratios of block totals.
All four cells must have M direct / inverse within [1/1.05, 1.05], M held
strictly below N held and M / N strictly below one. To predict a spelling
for one panel, withhold blocks b and 7−b together. Choose inverse when the
median direct-minus-inverse time on the other six blocks is positive,
direct otherwise. Held divides the total for the predicted slower form by
the total for the predicted faster form. A wrong prediction can lower it
below one. Both APIs repeat the same sequence on their second pass.

## One influential clock

In HTTP block 7, session 116, repeat position 213, M's direct call for
`review-20-add` took **10,404,083 ns** against 269,834 ns inverse. This
one duration accounted for 57.56% of the direct total and 39.93% of both
forms. Direct and inverse totals were 18,075,001 and 7,980,833 ns,
giving 2.2648. The other seven block ratios ranged from 0.9599 to 1.0199.
Training on blocks 1–6 selected direct for this panel, so the long call
increased the held denominator and **improved the held score**.

This is the only clock whose reduction alone could make the joint
criterion pass. The statement concerns positive integer durations with
all other clocks fixed. It makes no assumption about the cause of the
delay and assigns no replacement duration.

1. Reducing any clock outside M direct in this cell cannot lower the
   failed ratio. Write D and I for the eight direct and inverse totals.
   To meet the upper limit by reducing just block b, its new direct total
   can be at most `floor(21^8 × product(I) / (20^8 × product(D except b)))`.
   In blocks 0–6 the required cut exceeds 2.5 ms per block, larger than
   every individual direct call there. In block 7 it is 5,900,282 ns.
   Only the focal call is long enough.
2. For that call, the signed criterion holds for durations from 1 to
   4,503,801 ns. The strict M / N cost limit permits up to 26,546,194 ns.
   The analogous comparison to paired search would permit 810,237 ns.
3. Refit each spelling selector as the one duration varies. Its training
   median is nondecreasing, so each selector can switch at most once.
   Binary search finds the two switches at 278,251 and 282,294 ns.
   The 0/7 fold always chooses direct because it excludes this call.
   Within each interval only one selected block total changes, increasing
   the held denominator. The held comparison passes throughout. The
   full criterion would therefore pass exactly on the signed interval.
   The measured value lies outside it.

`tables/decrease.tsv` gives each required reduction. `tables/leverage.tsv` and
`tables/selectors.tsv` give the integer bounds and the four refitted decisions in
fold order 0/7, 1/6, 2/5, 3/4. D and I mean direct and inverse. A dash
in the last interval marks the absence of a finite upper endpoint.

## Omission and reversal

The entries count how many single omissions would leave each cell
passing. Each omission holds the same entries out of every policy and
spelling. The table uses the original six-block predictions. Refitting
after each omission gives the same pass counts here.

| Cell | Block | Opposed pair | Panel | Transition |
| --- | ---: | ---: | ---: | ---: |
| Embedded first | 7/8 | 3/4 | 36/37 | 28/29 |
| Embedded repeat | 8/8 | 4/4 | 37/37 | 29/29 |
| HTTP first | 7/8 | 3/4 | 37/37 | 29/29 |
| HTTP repeat | 1/8 | 1/4 | 1/37 | 1/29 |

On repeat HTTP, the sole passing omissions in those columns are block 7,
pair 0/7, `review-20-add` and transition 20. The corresponding signed
ratios are 0.9954, 0.9914, 0.9952 and 0.9952. Other cells are sensitive in
the opposite direction. Dropping pair 3/4 puts the embedded and HTTP
first passes below the lower signed limit at 0.9360 and 0.9393.

The original and reversed halves of repeat HTTP give 1.0073 and 1.2081.
M scheduled before and after N gives 1.0019 and 1.2147. The focal event
belongs to the second partition in each split. These splits cannot
identify a causal order effect.

## Does meeting lead the other policies?

P is paired search, H uses a heuristic, F and R search forward and
reverse, B searches independently and S uses saturated meeting. RF is
a retrospective direction rule using R on direct calls and F on inverse
calls. FR does the opposite. Both combine clocks from separate sessions.
Their costs omit any dispatch or switching overhead.

| M divided by comparator, both forms | Embedded first | Embedded repeat | HTTP first | HTTP repeat |
| --- | ---: | ---: | ---: | ---: |
| H | 0.958 | 0.962 | 0.967 | 1.040 |
| P | 0.969 | 0.976 | 1.015 | 1.059 |
| RF | 1.059 | 1.082 | 1.002 | 1.075 |

In repeat HTTP, M also costs 1.021 times F, 1.004 times R, 0.961 times B
and 1.030 times S. M wins 331 calls against P and loses 261. Against R
it wins 359, ties one and loses 232. Its average spelling costs 1.034
times the N spelling selected on held-out predictions. At the secondary
10% margin, both spelling totals fit on 122 of 148 held panel-folds for
M, 130 for P, 124 for RF and 27 for N. These comparisons use the
N-selected time as denominator.

After any one opposed-pair omission in repeat HTTP, M / P ranges from
1.0054 to 1.0899 and M / RF from 1.0094 to 1.1074. Direction merits a
direct comparison in a future run. Separate diagnostics record 2,973
seeks per spelling for RF versus 3,284 for M on review tickets. M uses
fewer rounds, 1,642 versus 2,973. Neither counter establishes elapsed
cost. On the repeat HTTP VALUES control v/w the M / RF time ratio is
0.9581. No claim of a universally best setting follows.

## Tails and chronology

Across 296 direct calls in repeat HTTP, M's nearest-rank p99 is
367,250 ns versus N's 423,125 ns. The original p99 comparison instead
uses **each block's maximum**, rank 37 of 37. Its paired geometric mean
is 1.275. The p95 ratio is 0.760. Both summaries retain the extreme.

The focal duration is 41.97 times the median of the seven matching clocks
in other blocks. Its first pass costs 276,917 ns. The slowest other policy
for the same block, pass and key costs 331,208 ns. The 16 neighbors have
median and maximum relative durations of 1.0485 and 1.4202. Normalize each
by the median of the matching key, API, pass and policy in other blocks.

Seventeen HTTP calls exceed 2 ms, spanning all eight policies. No second
policy exceeds 2 ms on the same block, pass and key. No embedded call
exceeds 2 ms. The following ranges were **chosen after observation**
from accumulated preceding HTTP query time in each session.

| Prior query time in ms | Calls | Over 2 ms | Over 5 ms |
| --- | ---: | ---: | ---: |
| [0,10) | 1,321 | 4 | 2 |
| [90,115) | 6,239 | 5 | 5 |
| [175,205) | 7,856 | 6 | 4 |
| Elsewhere | 45,256 | 2 | 0 |

The focal call starts after 179.757 accumulated ms. A P monitor request
in another session starts after 179.789 ms and takes 10.328 ms. These
sums include earlier delays and exclude gaps. The packet gives no absolute
request timestamps. HTTP covers connection creation through the response
body. The observations cannot distinguish a client, server, scheduler or
solver cause. A future test could record start offsets and component
times separately, keeping the full tails in the main result.

## Proposed blocking check

Existing reversals balance halves. In fixed historical quarters of
119, 118, 118 and 119 positions, 23 of 74 primary keys visit every quarter
twice. Twelve miss two quarters. The focal key is the only primary key
always in the middle two quarters.

`next_cycle.py` proposes four groups sized 119, 118, 119 and 118. Rotate
groups over four blocks, shuffle inside each and mirror the orders.
Quarter boundaries move by one position. Each key visits each quarter
twice and opposite spellings occupy opposite quarters. Replay checks four
seeds on the 474 public keys. This balances ordinal coverage. Elapsed
time exposure can still vary. No proposed order has been timed.

## Table guide

The [spelling definitions](../spelling/README.md) apply. A group key gives
family, spelling pair, API and pass in that order. Indices start at zero
except transition numbers. Times labeled ns are nanoseconds.

- `margins.tsv` replays all six original comparisons and four frozen
  fold omissions per policy and group. Lower, ties and higher compare the
  numerator with the denominator per observation. `pairs.tsv` retains all
  28 unordered comparisons per matched call across groups, with 423,999
  strict outcomes and 705 ties. The row orientation names the left policy.
- `arms.tsv` and `tails.tsv` cover review panels. Panel wins use the sign
  of the median paired difference of two-spelling totals across blocks.
  The `trained` policy chooses RF or FR per panel using the median difference
  of summed times in the six training blocks, choosing RF on ties. Its
  spelling selector uses the same six blocks under that chosen rule.
  The last three columns in `arms.tsv` compare M's mean spelling cost
  with each comparator's direct, inverse or own trained choice.
- `thresholds.tsv` and `deadlines.tsv` cover the four primary cells.
  Thresholds compare the larger of the two spelling sums over a held
  pair to the N-selected sum. `within_` includes equality and `at_`
  counts equality alone. Omitting one fold leaves 111 panel-folds.
  Deadlines use 296 panel-blocks per row and count both spellings,
  inverse alone, direct alone and neither within each inclusive budget.
- `blocks.tsv` focuses on HTTP repeat t/i. `influence.tsv` covers all
  primary cells with frozen and refitted held scores. A pair alone leaves
  no refit sample. Opposed-pair tags give the smaller block number.
  Alternative cost comparisons always retain original predictions.
- `sessions.tsv` gives each pass. `events.tsv` retains every duration
  over 1 ms and all HTTP clocks for the focal key. Neighbor windows extend
  up to eight requests each way in the same pass. `phase.tsv` counts
  exposures in 5 ms intervals. `coverage.tsv` checks historical quarters.
  `work.tsv` sums untimed diagnostic counters and reports maximum peak
  bytes per spelling. Stock has no such counters.
