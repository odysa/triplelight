# Forgetting a decoder after the live cursors go wide

The [permanent-code obstruction](role-admission.md) uses the fact
that old admissions survive until the request ends. Consider a reader
that can reset the shared decoder after converting **all** currently
narrow cursors. Existing wide cursors stay wide until retirement.
Retired cursors never return under the same identity. New cursors
can start narrow. The reader has no outlier budget and no knowledge
of the horizon.

```text
Before   bound fails -> remaining unencodable arrivals go wide
After    test next charge and forced extensions before admission
          -> bound fails -> convert live narrow cursors with old decoder
                          -> clear prices and decoder
                          -> new cursors can start narrow again
```

Use the same positive observation and fixed cursor weight model.
A reset is the only operation that allows forgetting earlier admissions.
Let $K$ be the largest simultaneous weight of live cursors, including
a cursor currently being opened. The comparator still pays the
minimum total weight $B$ of cursors failing one **static** affine
decoder over the whole request. Allowing the comparator to change
decoders at every retirement could reduce its cost.

## Upper bounds

Put $q=w+2$, where $w$ is the code width. Run the
[known-budget filter](role-admission.md) in each epoch using a
fixed trial allowance $b>0$. Before a normal widening would take
the local total above $qb$, or when a forced extension cannot fit,
reset instead. Include the triggering cursor in the conversion and
retain its incoming literal in wide form. Do not submit that arrival
again. Ignore subsequent observations of cursors that already went
wide. A reset clears the price basis, code, and running local total.

A failed epoch proves that its own optimum exceeds $b$. Otherwise
the known-budget proof on the observed prefix, including the
trigger, would guarantee both a feasible forced extension and total
cost at most $qb$. The cursor identities in these prefix proofs
are disjoint across epochs. Every cursor in a proof is either
retired or wide before the next epoch. Restricting the global
comparator to any one proof gives a feasible static decoder for
that proof. Thus the sum of the trial allowances over failed epochs
is at most $B$.

Each failed epoch costs at most $qb+K$, including the conversion.
The final epoch costs at most $qb$ even when its promise is false.
Consequently

$$
 W\le (q+K/b)B+qb .
$$

The theorem applies to the actual $K$ even if it was unknown when
$b$ was chosen. Given a live weight limit $K>0$, set $b=K/(R-q)$
for a desired multiplier $R>q$. This gives

$$
 W\le R B+\frac{q K}{R-q}.
$$

At $R=2q$ the additive allowance is one full live weight limit.

**No supplied live bound.** Start with trial budget zero. At the
end of failed epoch $j$, let $K_j$ be the highest live weight
observed so far, with $K_0=0$. For the following epoch use
$b_{j+1}=K_j/q$. Failed epoch $j$ costs at most
$2q b_j+(K_j-K_{j-1})$. Summing and adding at most $K$ in the
last epoch gives $W\le 2qB+2K$. All zero-budget extensions are
attempted before declaring the first failure.

A decoder reset can be implemented without losing prior IDs.
The [reference](role_epochs.py) returns the conversion list and the
decoder for the old coordinates. A caller must decode all ordered
lists before releasing this decoder or exposing a result. On
allocation failure it can abandon the attempt and replay its
original demand. The model charges one fixed cost per widened
cursor. It does not price the bytes of a late migration or the
working space required by replay.

## Why an additive allowance is needed

Assume $1\le w<64$ and a guarantee $W\le R B+A$ with $R\ge w$.
For randomized policies take expected cost against each fixed input.
For deterministic policies,

$$
 A\ge \frac{wK}{R+w}.
$$

For randomized policies,

$$
 A\ge \frac{K}{4(R/w+\alpha)} \ge \frac{wK}{4R+w},
 \qquad
 \alpha=\frac{\lfloor w^2/4\rfloor}{w^2}.
$$

These lower bounds and the upper bound hold with arbitrary positive
real weights. The randomized claim uses a finite, oblivious input
distribution and no adaptive observation of random choices.

### A persistent prefix

Choose $w+2$ affinely independent labels. Let $K'=K-\varepsilon$
for $0<\varepsilon<K$. Open one persistent cursor on an anchor with
cost $K'-wt$, then $w$ more persistent cursors on different labels
with cost $t$ each. Use $0<wt<K'$. Each receives its single literal
immediately. All remain live. The prefix has optimum zero.

For each nonanchor label $i$ there is a continuation. Repeat
cycles of all $w+1$ labels other than $i$, including the previously
unused label. Use temporary cursors of cost $\varepsilon$,
one at a time with immediate retirement. Take at least
$\lceil K'/\varepsilon\rceil$ cycles. The comparator excludes
$i$ and pays at most $t$. If the initial cursor of $i$ was still
narrow at the prefix end, the total cost on this continuation is
at least $K'$. Either a later reset charges all remaining initial
cursors, or each cycle must pay at least once. Without a reset
the old admission of $i$ prevents admitting all the other labels.
Earlier partial payments do not weaken the reset charge.

A deterministic policy that leaves every nonanchor wide has
already paid $wt$. Otherwise use a continuation excluding a
remaining one. Taking $t=K'/(R+w)$ gives
$A\ge\min(wt,K'-Rt)=wK'/(R+w)$.

### A distribution independent of the policy

Choose $0<u<1$ and $t=uK'/w$. Stop after the prefix with
probability $1-u$, otherwise choose a continuation uniformly.
For fixed prefix randomness, let $z$ be the fraction of nonanchor
cursors still narrow. The policy has already paid at least
$u(1-z)K'$ and with probability $uz$ the total must instead
reach at least $K'$. Thus the lower bound on expected cost,
in units of $K'$, is

$$
 (1-uz)u(1-z)+uz=u-u^2 z(1-z) \ge u-u^2\alpha .
$$

The last inequality uses $wz$ integral. The expected comparator
cost is at most $u^2 K'/w$. Set $u=1/(2(R/w+\alpha))$ to obtain
the claimed bound for $K'$. Both lower bounds follow by taking
$\varepsilon$ down to zero. In particular the model permits a
finite competitive guarantee with a live-state allowance even
though permanent admissions without resets admit no finite one.

## Checks

```sh
python3 -B -m unittest docs.vldb.test_role_epochs
python3 -B -c 'from docs.vldb.test_role_epochs import enumerate_streams; print(enumerate_streams())'
```

The [audit](test_role_epochs.py) independently enumerates static
comparator images, recomputes each failed epoch's certificate and
decodes every old prefix at conversion. Across 24,576 small
schedules it observes 14,352 resets. In 1,008 schedules at least
two occur. Further checks vary interleavings, rational costs and
the unknown-bound rule on 512 seeded streams. Exact arithmetic
checks the lower-bound distribution at every possible number of
surviving labels for all widths from one to 63.
