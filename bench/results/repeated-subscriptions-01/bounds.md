# Demand-only refinements

All variables use the [reset tariff](LIMITS.md). Repetition is counted
across distinct batches, after coalescing within each batch.

## One edition with arbitrary neighbors

Let S and T be its entering and leaving caches, L its local cost excluding
fees, P the set of repeated keys and U the once-only keys. A key might
occur in neither set. Write A(S) for the sum, over batches, of the
minimum tariff to cover just those members of S appearing for the first
time in this edition at that batch. Then

    C_i ≤ L + A(S) + |S ∩ P| − |(T ∩ U) ∖ S|.

To reset, drop all incoming contents. Supplement each batch's original
service by the indicated cover of incoming first requests. Restart
missing stays only if they lead to another local use. This costs at most
one install per incoming repeated key. Each outgoing once-only key
absent on entry needed a write that can now be deleted. The replacement
never needs more cache slots. This argument covers empty editions and
words spanning an entire edition without being touched.

A useful lower bound permits independent initial caches for every
edition after the first. Let H_i be the minimum, over at most K freely
chosen initial keys, of their count plus the local optimum with that
initial cache and free terminal disposal. The true entering cache is
one option, so O ≥ C_1 + Σ_{i>1} H_i. The artificial seeds need no
predecessors or graph values. For N active keys, all-first-use rental
A = A(P ∪ U), and largest scan dimension W = max(h,w), one has

    H_i ≥ max(ceil(C_i/3), C_i−2K, N + ceil(max(0,N−K)/W), A−K).

With j seeds the seeded cost is at least both j and C_i−2j by the
reset argument. Each first request needs a seed or rental. For N−j
unseeded keys at least ceil(max(0,N−j)/W) additional units pay the
one-unit overhead of covering offers. Supplementing the first requests
of the seeds with directs would also cost at most 2j, of which j has
already been charged. These bounds explain why summing individual
integer ceilings can improve the ratio bound for small C.

## Mixed repetitions in identical editions

Assume m ≥ 2, identical ordered demands and identical prices. Dirty sets
can vary freely. Write X and Y for the total counts of repeated and
once-only keys crossing boundaries, respectively. Let J count starts
of runs of consecutive crossings by once-only keys, counting each
key separately. Every run lasts at most m−1 cuts, so (m−1)J ≥ Y.

Each run start requires a once-only install. Those in edition one can
be deleted from its schedule without affecting any local request.
All other run starts cost at least as much as their installs. Thus

    O ≥ C + X + Y + J.

The local reset inequality, direct pricing of first uses and removal
of all crossing fees give

    G ≤ 2X + Y − J.

In detail, the first-use supplements cost at most 2(X+Y), restarts
at most X, deleted run starts save J, and removed fees save X+Y.

Hence G ≤ 2X + (m−2)Y/(m−1). Fill at most K slots per cut, giving
priority to at most a = min(K,r) repeated keys, then to at most
q = min(K−a,s) once-only keys. This proves G ≤ 2(m−1)a + (m−2)q.
Also O−C ≥ X + mY/(m−1), so

    mG ≤ (m−2)(O−C) + (m+2)X,
    2(m−1)O ≥ (m+2)((m−1)C−X).

Using X ≤ (m−1)a gives 2O ≥ (m+2)(C−a). For the mixed equality
example, C = 3r + 2s. When r+s ≤ K, holding every word after first
service costs (m+2)(r+s), meeting this lower bound and the additive
upper bound simultaneously.

## Crediting shared service

The following additional estimates charge scans jointly even when
the reset supplement contains several keys. At cut i, let E_i contain
all repeated keys eligible to cross and s_i count eligible once-only
keys. Use all repeated and once-only keys if changes are unknown.
The first-use cover A is computed on the next edition. Put

    d_i = min(2K, A(E_i)),       u_i = ceil(d_i/2),
    v_i = min(K−u_i, s_i),      D = Σ d_i,  U = Σ u_i,  V = Σ v_i.

Here D and U are local notation for sums. With x_i and y_i the actual
repeated and once-only counts across that cut, put f_i = min(2x_i,d_i).
The cost A of the crossing repeated keys is at most f_i by direct service
and monotonicity. Charge incoming once-only keys directly. This gives

    G ≤ Σ f_i + Y − J.

In particular the following simultaneous inequalities hold.

    G ≤ D + floor((m−2)V/(m−1)),
    2O ≥ (m+1)C − D + U,
    2(m−1)O ≥ (m−1)(m+2)C − mD + (m−2)U.

For the first inequality put α = (m−2)/(m−1). At each cut,
f_i + α y_i is at most d_i + α v_i. For integer x_i up to u_i,
each extra repeated slot gains at least one unit until d_i is reached,
while losing at most α in the once-only allowance. Additional repeated
slots give no gain. Sum and round down. For the second inequality
subtract O−C ≥ X+Y+J from the gap bound and use f_i−x_i ≤ d_i−u_i.
For the third subtract (m−2)(O−C) from mG, cancel Y via (m−1)J ≥ Y,
and use m f_i − (m−2)x_i ≤ m d_i − (m−2)u_i, again maximized at u_i.

In two identical editions, the first estimate simply reads
G ≤ min(2K, A(E_1)). Requesting all K keys together twice per
edition on a single clean row attains G = K+1 for K ≥ 1.
