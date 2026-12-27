# Implementation and retention

## Bounded Rust path

With $2\le n<2^{32}$ and $64\le Q<2^{32}$, every tick ceiling is $\lceil z/\sqrt n\rceil$ for $0\le z\le nQ$. Precompute $K=1+\lfloor\sqrt{(2^{128}-1)/n}\rfloor=\lceil2^{64}/\sqrt n\rceil$. Since $z<2^{64}$, multiplication by $K/2^{64}$ adds less than one at the product. Thus $a=\lfloor zK/2^{64}\rfloor$ is the desired ceiling or one less. Increment only when $na^2<z^2$.

```rust
// Validate the domain above before construction.
let n = u128::from(copies);
let max = u64::from(copies) * u64::from(ticks);
let scale = (u128::MAX / n).isqrt() + 1;
let up = |z: u64| -> u64 {
    assert!(z <= max);
    let z = u128::from(z);
    let a = (z * scale) >> 64;
    (a + u128::from(n * a * a < z * z)) as u64
};
```

This fragment illustrates the checked calculation in [the Rust kernel](../../../crates/triplelight-exec/src/path/crj/search/postings/calibrated/deferred/clock.rs). Python and JavaScript independently check the formula. Both $K,z<2^{64}$, and $a\sqrt n\le z+\sqrt n\le n(Q+1)<2^{64}$, so the products fit u128. A square cap could instead use `div_ceil` by the exact integer square root. The kernel uses the uniform calculation.

Compute `threshold = up(nQ) - Q`. The private quote is `up(M + m + F).saturating_sub(F + C + p)`. Only this nonnegative target saturates. Keep threshold distance, child subtraction and all other arithmetic checked. Both operands fit u64 because $M+m\le(n-1)Q$ and $C+p\le P\le(n-1)Q$. An active position may have claimed zero. Recompute the quote when a parked head returns.

### Two-copy fixed quotas

The JS replay also exercises a separate cap-two variant. Put $T=\lceil Q/\sqrt2\rceil$. At depletion write $s\le l$ for the smaller and larger **unadjusted** complementary masses $Q-e_i$. Include the hypothetical second copy with $e_i=0$ if needed. Then $s+l=Q$. Assign $\lfloor Ts/Q\rfloor$ ticks to the smaller mass, choosing the first copy on a tie. Assign the remainder of $T$ to the other. Power-of-two $Q$ needs one widened multiply and a shift.

At activation remove $T-T'$ from unpaid quotas in first-exposure order, where $T'=\lceil(Q+F)/\sqrt2\rceil-F$. This fits since $A\le T'\le T$. Two deliveries force activation and payment $T'$. A single delivery only needs the nonnegative private lower bound. The smaller quota costs at most $(1/\sqrt2+1/Q)s$, the larger at most $(1/\sqrt2+3/Q)l$ since $l\ge Q/2$. Both obey the individual bound in `proof.md`. The same cap-two factor follows with smaller state.

## Exact original clock

`exact.py` retains the original schedule with canonical $x=(a+b\sqrt2)/(\sqrt2)^h$. Align by multiplying the numerator by $\sqrt2$ using $(a,b)\mapsto(2b,a)$ and shifts for pairs of powers. Normalize when $h>0$ and $a$ is even via $(a,b,h)\mapsto(b,a/2,h-1)$. Multiplication by $\beta=1/\sqrt2$ increments $h$. Multiplication by $d=1-\beta$ gives $(2b-a,a-b,h+1)$. For opposite signs compare $a^2$ with $2b^2$. A checked i64 fast path can widen unsigned absolute values to u128 before squaring. Check shifts, sign changes and alignment before narrowing. Promote to arbitrary precision on overflow. Do not switch policy after a comparison fails.

Use two amount slots per position. Before depletion store the remaining reserve and first copy's share. Afterwards store unpaid quotas $u_0,u_1$, even if the second is hypothetical. The distance to activation is $u_0+u_1-d$. If the discount $dF$ exhausts $u_0$, use $(0,d-dF)$. Otherwise subtract it from $u_0$. The forest requires two more amount slots.

### Upper bound on coefficients

Let $p$ count positions with positive service. At cap two there are at most $p$ reserve depletions, $p$ activations and $2p$ deliveries. Every step ends at one or more of these events. The only nonintegral factors along a dependency chain are one $\beta$ at depletion and one $d$ at activation per position. Thus $h\le1+2p$.

Bound the absolute value of every amount and its algebraic conjugate by $B$, initially 3. The candidate duration is bounded by $3B$ from the distance-to-activation formula. Payments and shares then fit $4B$, as do the two new quotas since $1+4/\sqrt2<4$. For an activation at current bound $B'$, the claim is at most $2B'$ in either embedding, and the discount is at most $2(1+1/\sqrt2)B'$. Updates fit $5B'$, including the second quota and parent subtraction. Count simultaneous activations separately.

Thus $B\le3\cdot4^{4p}5^p$. Aligned differences have numerator magnitude at most $2B(\sqrt2)^{1+2p}$ in both embeddings. Their integer coefficients obey the same bound by taking half the sum and scaled difference. A conservative limit is $12p+5$ signed bits per coefficient. Allow twice the width plus two for squared tests.

For the original all-cap rule use $r=\sqrt n$ instead of $\sqrt2$. A square cap only needs one rational numerator over $r^h$. The same $1+2p$ depth bound holds because all affected quotas form from final reserve shares, with no chained multiplication among siblings. Late zero-share arrivals cost a constant. Each discount multiplies a claimed sum once. The original first-exposure policy can retain pending copies in exposure order and walk them once at activation.

For that implementation charge seven arithmetic operations per event for two threshold distances, two pairs of updates and the incoming sum. Add three per activation for claim transfer and discount, and four per possible copy for ordinary quota and cut. At most $(n+2)p$ events occur. Hence $L=16(n+2)p$ bounds value-producing additions, subtractions and multiplications by $\beta,d$. Each at most doubles the current bound in either embedding. The coefficient magnitudes of aligned comparisons fit $2(1+r)2^Lr^{1+2p}$. Branch-only comparisons do not contribute to dependency depth.

### Exact precision stress

Use disjoint oriented stars with one private entrance edge and its list end before each terminal. Pay the distinct entrance positions synchronously on both sides. Two copies can reach a common terminal through different entrance roots. A fresh opposing guard with a longer path can be parked after receiving partial reserve service.

Start with two terminal reserves tied for one unit. Repeat one against a fresh opposite terminal. This copy claims its overlap $F_0=1$. The fresh terminal retains $F_1=1-w$, where $w=\sqrt2-1$. Finish its reserve against a fresh guard so it records that entire remainder as an overlap. Repeat the terminal via its sibling entrance against a fresh opposite terminal and alternate roles. Guards stay inactive. The recurrence is
$$
 F_{j+1}=d(1+F_j),\qquad F_j=w+2d^{j+1}=w+\frac{w^{j+1}}{(\sqrt2)^{j-1}}\quad(j\ge1).
$$
The constant coefficient of $w^{j+1}$ is odd. For $j\ge2$ the other aligned term has even constant coefficient. The reduced denominator exponent is exactly $j-1$. The conjugate of the numerator grows on the order of $(1+\sqrt2)^{j+1}$. The guard remainders can force straightforward per-cell materialization to retain quadratically many coefficient bits with future resumptions. This does not establish a lower bound for compressed expression sharing.

Using binary64 with $d=1-\sqrt2/2$ in that recurrence, V8 gave a false equality at $j=29$ and reversed the sign at $j=30$. The true gap stays positive. `check.py` executes 128 exact steps and branches at steps 29 and 30. Pair the partially paid terminal with a fresh full-overlap repeat, whose delivery time is exactly $w$. Only the repeat is ready at that instant. The true reserve has a strictly positive remainder. A false tie would purchase both postings.

For square $n=r^2$, a full reserve followed by one undiscounted repeat seeds $F_1=(r-1)/r$. After finishing each fresh terminal against a guard, $n-r$ more copies each pay $1/r$ and trigger activation. Of the remaining $r-1$ possible copies, $\lfloor(r-1)F_j\rfloor$ can deliver free. The next uses a fractional private payment against a fresh terminal. Consequently
$$
 F_{j+1}=(r-1+\operatorname{frac}((r-1)F_j))/r .
$$
Writing $F_j=a_j/r^j$ gives $a_{j+1}\equiv(r-1)a_j\bmod r$. Numerators stay coprime to $r$, so denominators grow as $r^j$, including for cap four. The same transitions occur on integer grids large enough to represent the demonstrated payments exactly.

## What the adapter retains

The [batch adapter](../../../crates/triplelight-exec/src/path/crj/search/postings/calibrated/deferred.rs) addresses a shared bank by a stable 32-bit ordinal. It allocates a cell on the first exposure, including exposure without payment. At most one head can be parked at each root. The kernel stores a scope tag in each position and head. The position also has an identity, copy counter, amount slots, ownership and role state. The adapter separately stores the expanded vertex and preceding term, reply, paid flag and ordinal. A delivered end and an unread position have different representations. No row or heap address is used as a key.

The reported `bid_bytes` is the capacity of the position bank, both per-root vectors, and both lookup tables at batch close. `peak_bytes` additionally accounts for other charged state and transient growth. Neither includes all resident process memory. A cap refusal aborts the attempt, with no partial paid ledger reported. The width-one branch uses the existing linear ledger and no position bank.

## Alternative packing estimates

These are layout budgets for possible future representations. They exclude the Python runtime, allocator, graph answers, queues, visited sets, request records and index capacity slack.

| Per-position fields in bytes | Bounded general | Bounded cap two | Original cap two |
|---|---:|---:|---:|
| Vertex and predecessor, u64 each | 16 | 16 | 16 |
| Parent index and flags including role and start marker | 8 | 8 | 8 |
| Incoming sum and outgoing weight | 8 | 8 | 40–48 |
| Scheduling amounts | 24 | 8 | 40–48 |
| Total | **56** | **40** | **104–120** |

Reuse the general mass slot for the reserve before depletion. After activation reuse the incoming sum slot for $F$. Activation and outgoing ownership have separate bits. A bounded pending head needs another 12 B for position index, share and private payment. A fixed cap-two slot bit can accompany its cursor index. An explicit 32-bit copy counter takes the general packed array from 56 to 60 B, typically 64 with alignment. A separate u32 open-addressed index at 40–80% load costs 5–10 B per stored position. The exact fast path assumes two i64 coefficients and a u32 exponent per number, with widening and arbitrary precision charged separately. The lower estimate uses separate field arrays.

Retain stable parent indices until all dependents retire. A tombstone must still communicate activation to later claimants. An arena using a reserved u32 sentinel must reject exhaustion before index wrap. The Python reference allocates on first exposure, so include any zero-work positions parked before service when counting slots. A lazy implementation can defer materialization to first positive payment if it preserves exposure order and copy-cap accounting on the cursor. No byte figures here are process RSS measurements.
