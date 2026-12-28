# What if a shared scan costs more than predicted?

A large component can turn a cheap-looking forward direction into a
costly one. Estimates can also overstate the expense, encouraging the
cache to install results it will not need. The theorem in [the priced
model](model.md) assumes the scan prices are known when allocating
credit. The following calculation allows arbitrary signed prediction
errors in the service offers. It also accounts for suboptimal covers.

Keep the same feasible sets, true fixed build prices, exact maintenance,
invalidations and balance rules. Use integer scale $L\ge1$ and predicted
prices for the online policy. The replay uses integral tariffs. Cap both
predicted and actual direct charges at their build prices. Let $U$
be the initial non-hits in one batch, $x$ its funding vector,
$X=x(U)$, and $R$ the *actual* rental expenditure on that batch.
$R$ excludes builds and maintenance. The only property of the allocation
needed below is $0\le x_i\le L B_i-c_i^0$ on those misses.
Write $F(T)$ for the minimum rental cost under actual, additive prices.
For any scale $s>0$ define the largest possible shortfall

$$
D_s=\max_{T\subseteq U}\bigl\{x(T)-s F(T)\bigr\}.
$$

**One extra cut.** Scale each actual scan price by $s$. Replace the
direct price on a request arc by $\min(x_i,s a_i)$. Then $D_s$ is $X$
minus the new minimum-cut value. To see this, subtract the maximum
above from $X$. The minimum over $T$ now buys an actual cover scaled by
$s$ on $T$ and pays $x_i$ for each excluded key. This is exactly a cover
with the additional option to pay $x_i$ on key $i$. The argument even
allows an excluded key to be incidentally covered. Paying extra to
exclude such a key cannot improve a minimum.

The shortfall is a *joint* correction. Checking $x_i\le sF(\{i\})$
separately is insufficient. For two requests with $x_1=x_2=2$ and
one shared scan costing 2 and all other offers costing at least 2,
the singleton inequalities hold at $s=1$,
while $D_1=2$.

**Certificate for the whole trace.** Let $\rho=Ld+d-1$. Starting empty,

$$
C \le \rho\,\mathrm{OPT}
        +\sum_t\left[R_t-X_t+\frac{\rho}{L}D_{L,t}\right].
$$

In the scaled potential argument the builds, balance changes and
conflicts are unchanged. Service with the comparator's final cache
held fixed costs at most $\rho x(U\setminus O)+L(R-X)$ amortized.
This follows by adding the actual $LR$ to the balance-change bound
$(\rho-L)x(U\setminus O)-Lx(U\cap O)$.
Dropping old comparator entries pays for their charges as before.
On the residual $T=U\setminus(O_0\cup O)$, use
$x(T)\le L F(T)+D_L$. The scaled maintenance and purchase comparisons
are unchanged. Divide by $L$ and sum. The signed term $R-X$ may be
negative. It accounts for actual cost including avoided rentals.
With true prices, maximum-flow funding and the policy's minimum rental
rule, the cut deficit vanishes and the signed term is nonpositive.
A deliberately suboptimal rental need not meet that last condition.

**Why both corrections matter.** Use one fresh request, a build and
direct price of 3, and scale 1. Keep the reverse price fixed at 6.

- Predict 1 for a forward scan and actually pay 100. The policy rents,
  funding only 1. The deficit is zero, yet the best offline cost is
  3. The realized bill captures the unanticipated charge.
- Predict 100 and let the actual forward scan be free. The policy funds
  and builds for 3. Its rental bill is zero, while offline can answer
  for free. The deficit of 3 accounts for excess credit.

Both examples assume the predicted cover is executed before prices
become known. Its paid cost must be recorded separately from the
predicted bill. The cut can be computed after execution.

The recomputation proof separately gives
$C\le\sum_t(R_t+2X_t/L)$, reducing 2 to 1 without maintenance.
If comparing to actual recomputation, use
$X_t\le F_t(U_t)+D_{1,t}\le F_t(\mathrm{all})+D_{1,t}$.

Computing $D_s$ needs prices for unchosen alternatives. Certified lower
bounds on those prices are safe because they only increase the deficit.
Use zero when no positive lower bound is available. For independent
closed intervals of possible prices this is the worst deficit since all
lower endpoints can be attained together.
When only paid bills are observable this bound can be loose. The formulas
still presume that one set of actual per-offer prices applies to all
subsets and to both policies. They do not apply unchanged if a traversal
silently changes cost with the demanded subset, if builds answer other
keys or if caches change service prices. There is no competitive ratio
independent of the price errors in this statement.
