# Telescoping the global support error

This estimate uses the [binomial lower endpoint](atoms.md#lower-bound).
Write $k$ for a largest size, placed last. Use the same capacity
$L$, $r_i,s_i$ and binomial probabilities $B(r_i,s_i)$. Then

$$
 0\le \ln C(U,\mathbf k)-L-\sum_i\ln B(r_i,s_i)
 \le 2\ln(U/k)<2\ln p .
$$

Thus the entire role alphabet costs less than $2\log_2 p$ bits
of combinatorial uncertainty. There is no dependence on the
universe size in this last bound.

## Comparing atoms at the same target

Let $X$ be a sum of $N$ independent indicators, each success
probability at most $q$ where $r/N\le q<1$, $1\le r<N$.
Then

$$
 \Pr[X=r]\le B(r,N-r)\frac{1-r/N}{1-q}.
$$

Use the independent gates from the [atom proof](atoms.md#upper-mass-with-a-failure-floor)
to reduce to $\mathrm{Bin}(m,q)$ with $m\le N$. For $m<r$ the
mass vanishes. For $m=N$ it is at most $B(r,N-r)$ by maximizing
in $q$. In the remaining cases

$$
 (1-q)\Pr[\mathrm{Bin}(m,q)=r]
 =\frac{m+1-r}{m+1}\Pr[\mathrm{Bin}(m+1,q)=r]
 \le \frac{m+1-r}{m+1}B(r,m+1-r).
$$

This is at most $(1-r/N)B(r,N-r)$. Indeed the ratio of
$(1-r/n)B(r,n-r)$ at $n+1$ to its value at $n$ is

$$
 \frac{(1+1/(n-r))^{n-r+1}}{(1+1/n)^{n+1}}\ge1
$$

since $(1+1/x)^{x+1}$ decreases on $x>0$.

## Product over conditional atoms

At the [joint optimal tilt](atoms.md#upper-bound-at-the-joint-optimum)
each conditional probability of a success before the last
coordinate is at most $q_i=p_i/D_i$, where $p_i=D k_i/U$ and
$D_i=1-\prod_{j\ge i}(1-p_j)$. In particular
$k_i/U\le q_i<1$. With $N=U$ and $r=k_i$, the ratio paid over
the corresponding lower atom is at most

$$
 \frac{1-k_i/U}{1-q_i}
 =\frac{1-k_i/U}{1-p_i}\frac{D_i}{D_{i+1}}
 \le \frac{D_i}{D_{i+1}}.
$$

The product through the penultimate coordinate is bounded by
$D_1/D_p=U/k$. For the last one, first remove all forced successes.
There are $r_p+s_p$ remaining indicators. Their probabilities
of failure are at most $1-p_p$. By the fixed-point estimate in
the atom proof, $p_p\ge(k/U)r_p/(s_p+r_p)$. Thus use

$$
 N=s_p+r_p,\quad r=s_p,\quad
 q=1-(k/U)r_p/(s_p+r_p).
$$

This satisfies $q\ge r/N$. The last ratio is at most $U/k$ as
well, proving the upper bound. For two sets the lower endpoint
is exact. Indeed the first tilted law is binomial at its mean.
On the last coordinate there are $U-k_1$ forced successes and
$k_1$ independent trials of probability $\ell/k_1$, where
$\ell=k_1+k-U$. These two atoms give equality.

## Optional tighter factorial enclosure

Each log binomial atom is

$$
 \ln {r+s\choose r}+r\ln r+s\ln s-(r+s)\ln(r+s).
$$

To keep accumulated factorial errors small even for many
predicates, let $g_n=\ln(n!)-(n+1/2)\ln n+n$ and

$$
 b_n=\frac1{12n}-\frac1{360n^3},\qquad
 c_n=\frac1{1260n^5}.
$$

For $n\ge t\ge1$,

$$
 b_n-b_t+c_n-c_t\le g_n-g_t\le b_n-b_t.
$$

Starting from an exact factorial at $t=256$ bounds the
unrounded error by $1/(1260\cdot256^5)$ nats per factorial.
Using at most three such intervals per predicate with
$p\le2^{32}$ still costs less than $10^{-5}$ nats per role
alphabet, before rounding the numerical logarithms.

For proof set $\Delta z_j=z_j-z_{j+1}$ and $x=1/(2j+1)$.
Expanding in powers of $x$ gives

$$
 \Delta g_j=(j+1/2)\ln(1+1/j)-1
            =\sum_{h\ge1}\frac{x^{2h}}{2h+1}.
$$

For odd $d$ the coefficient of $x^{2h}$ in $\Delta(j^{-d})$
is $2^{d+1}{2h-1\choose d-1}$ when $2h\ge d+1$ and zero
otherwise, by substituting $j^{-1}=2x/(1-x)$ and
$(j+1)^{-1}=2x/(1+x)$.

The first two coefficients of $\Delta b_j$ match $\Delta g_j$.
At $h\ge3$ the coefficient of $\Delta b_j$ is
$1/3-(16/360){2h-1\choose2}<0$. Adding $\Delta c_j$ gives the
exact coefficient at $h=3$. At $h\ge4$ its positive contribution
$(64/1260){2h-1\choose4}$ dominates the subtracted term, by
comparing their ratio first at four and then as $h$ increases.
Thus $\Delta b_j\le\Delta g_j\le\Delta b_j+\Delta c_j$.
Sum these inequalities from $t$ through $n-1$.

## Integer checks

```sh
python3 -W error -B -m unittest test_telescoping
```

The [checks](test_telescoping.py) exercise 6,172 interior profiles
with two to six sets through $U=9$. As in the atom tests they
compare an exact integer count against the smaller capacity in a
rational enclosure. They also compare 29,900 binomial atoms with
the proposed bound using exact rational probabilities. The
factorial check encloses $\Delta g_j$ directly by the first four
terms and a geometric tail at 514 values, including $2^{64}$.
