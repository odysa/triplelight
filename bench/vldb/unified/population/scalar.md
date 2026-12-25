# An atom near the mean of an integer log-concave law

Here is a complementary bound for the [scalar coefficient](occupancy.md#variance-and-numerical-guard).
It uses the same variance and displacement intervals. For
integer-valued $X$ of finite support, with log-concave masses on
an interval, put $V=\operatorname{Var}X$, $h=\Pr[X=t]>0$,
and $\delta=|\mathbb E X-t|$ for any integer $t$. Then

$$
 h^2\le\frac{1+2\delta}{1+2V+2\delta^2}
      \le\frac{1+2\delta}{1+2V}.
$$

At integer mean this tightens the upper atom bound there.
For poorly centered trial tilts one may intersect both estimates.
The exact-mean formula tends to equality for symmetric two-sided
geometric laws with long finite truncations.

## Tail proof

Write $T_i=\Pr[X\ge t+i]$ and $R=T_1$.
The ratios $T_{i+1}/T_i$ decrease for $i\ge0$ wherever defined.
Indeed $T_i/\Pr[X=t+i]$ is one plus a sum of products of
successive adjacent mass ratios. Each product can only decrease
as $i$ increases, including at the finite endpoint. Thus every
tail ratio is at most $R/(h+R)$. Write
$H_R=\mathbb E[(X-t)_+]=\sum_{i\ge1} T_i$. Summing the geometric
bound twice gives

$$
 H_R\le R(1+R/h),\qquad
 \mathbb E[(X-t)_+^2]
 =H_R+2\sum_{i\ge1}\sum_{j>i}T_j
 \le H_R(1+2R/h).
$$

Apply the same argument on the left with $L=\Pr[X<t]$ and
$H_L=\mathbb E[(t-X)_+]$. Since $L+R=1-h$ and
$|H_R-H_L|=\delta$,

$$
 \min(H_R,H_L)\le (1-h^2)/(4h),\qquad
 V+\delta^2\le \frac{2}{h}\min(H_R,H_L)+\delta(2/h-1).
$$

Multiplication by $2h^2$ gives the claimed result using
$h(2-h)\le1$. For the symmetric geometric example each tail
ratio is constant, $L=R$ and $\delta=0$, making every bound
an equality in the untruncated limit.

If $v$ is a lower bound on variance and $d$ an upper bound on
the displacement at the chosen tilt, a valid lower bound for
$-\ln h$ is therefore

$$
 \max\{0,\ (\ln(1+2v)-\ln(1+2d))/2\}.
$$

Use a common scale for both integer bounds and the additive one.
Together with the entropy estimate this gives width at most
$\frac12\ln 9$ nats at exact mean, before numerical rounding,
since $18(V+1/12)/(1+2V)\le9$.

## Bounds without a computed variance

There is also a uniform check at the true minimizing tilt for
scalar occupancy with $a$ required rows, $f$ optional rows and
$b$ cells in each. Let $M=(a+f)b$, $a<n<M$, $r=n-a$, $s=M-n$.
At mean $n$ the variance obeys

$$
 \frac{rs}{2(r+s)}\le V\le\min(n,2r,s).
$$

For a positive-conditioned binomial row of mean $m$, success
probability $p$ and $q=1-p$, condition on the position of the
first success. If $N$ trials remain the count is
$1+\mathrm{Bin}(N,p)$. The law of $N$ has increasing weights
on $0,\ldots,b-1$, so $m\ge1+(b-1)p/2$ and the conditional
variance argument gives $V_i\ge (m-1)q$. Also

$$
 V_i=m(1+(b-1)p-m)\le\min(m,2(m-1),mq).
$$

Indeed $m\ge bp$, and for $m\le2$ the first-success inequality
bounds the parenthesis by $m-1$. For $b\ge2$,

$$
 b-m=\frac{bq(1-q^{b-1})}{1-q^b}\le2(b-1)q,
 \qquad
 \frac{mq}{b-m}=\frac{p}{1-q^{b-1}}\le1 .
$$

For $b=1$ the required row is constant. Ordinary binomials
of mean $m$ have variance $mq\le\min(m,b-m)$. Summing the
bounds gives $V\ge rq$ and $s\le2(M-a)q$ and proves both
sides. Combining the atom and entropy estimates yields

$$
 \tfrac12\ln\left(1+\frac{rs}{r+s}\right)
 \le -\ln h
 \le \tfrac12\ln\left(18(\min(n,2r,s)+1/12)\right).
$$

The difference is at most $\frac12\ln54$ since
$\min(2r,s)\le3rs/(r+s)$. Apply these bounds only to an
enclosure of the optimal log capacity. The earlier atom formula
allows any positive trial tilt.

## Verification

```sh
python3 -W error -B -m unittest test_scalar
```

The [integer checks](test_scalar.py) exercise all 3,129 atom
positions of 654 log-concave shapes with at most six support
points and weights one through five, 40 truncated symmetric
geometric laws, and an explicit non-log-concave failure. Direct
coefficient multiplication gives 192 scalar shapes. Nine tilts
each exercise 34,560 possible target atoms and independently
check the variance inequality at the actual mean. Finally a
40-bit bisection on the success probability brackets each of
3,462 interior exact-mean atoms using rational bounds. Each entire
interval satisfies the variance-free atom inequalities above.
