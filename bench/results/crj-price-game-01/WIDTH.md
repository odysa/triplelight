# A finite-size refinement at width three

Use the conventions of [the positive tree](positive/README.md). For any nonzero instance let $P$ be a scalar-optimal lottery and $Q$ a plan attaining the middle-cap optimum $v$. If $P$ has at least $s$ singly visited oriented posting cells in expectation, then

$$
\mu/\lambda \le 9/8 - s/(8\lambda v).
$$

Take $s=0$ unconditionally. In a finite DAG take $s=1$. Pick any nonempty orientation of a nonzero plan and its earliest active root in topological order for that orientation. Another active root on that side cannot reach it. The first posting probe there has a unique owner, even if it returns end of list. Opposite orientations use disjoint cells. Thus the tree limit is a strict supremum on DAGs.

**Proof.** Take $s$ to be the expected number of singletons under $P$, or any smaller nonnegative number. Put $\delta=s/(\lambda v)$. We have $s\le\mathbb E_P[U]\le\lambda u\le\lambda v$, so $\delta\le1$ even for a support-only guarantee.

Write $h=\min(2u/v-\delta,e/v)$. Since $V=2U-\#\{m=1\}$ and $V\le E$, the expected middle-cap ratio of $P$ is at most $\lambda h$. If $h\le1$ we are done. Otherwise $\delta<1$ since $u\le v$. On $Q$, $U_Q+E_Q\le2v$ by checking the three possible multiplicities. Thus

$$
1\le U_Q/u\le\frac{2(2-h)}{h+\delta}=D,\qquad
E_Q/e\le\frac{4-h-\delta}{2h}\le D .
$$

The first inequality implies $4-3h-\delta\ge0$, so the last follows by expanding $(h-\delta)(4-3h-\delta)\ge0$. Relative to $\lambda$, $P$ has endpoint excess zero and middle excess at most $h-1$. $Q$ has middle excess at most zero and endpoint excess at most $D-1$. Mix $P$ with probability $(D-1)/(h+D-2)$. For $z=(h-1)/(2-h)$ the largest excess is bounded by

$$
\frac{(h-1)(D-1)}{h+D-2}
=\frac{(h-1)(4-3h-\delta)}{(2-h)(2-h-\delta)}
=z-\frac{2z^2}{1-\delta(1+z)}
\le z-\frac{2z^2}{1-\delta}
\le\frac{1-\delta}{8}.
$$

All denominators are positive since $1<h\le(4-\delta)/3$ and $\delta<1$. The final inequality completes a square. This proves the claim.
