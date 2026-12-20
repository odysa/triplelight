//! A batched intersection kernel for leapfrog's last level in an oriented
//! triangle. For a seed (a,b), visit N(a) ∩ N(b) in increasing c order.
//! Preserve the ordinary trie traversal's order. Dense unary constraints become
//! bit tests on matching IDs. Seed storage is bounded at 16 MiB and each
//! bitmap at 8 MiB. Budgeted queries keep the original seek-based plan.
use super::{
    Bgp, LF_PAR_MIN, Perm, Probe, Slot, Snapshot, TermId, UNBOUND, checked_count, storage_failure,
};
use rayon::prelude::*;

/// Keep at most this many neighbor IDs per endpoint and worker. Hubs use
/// the general leapfrog traversal, which can skip long gaps by seeking.
const LIST_LIMIT: usize = 4096;
const SEED_LIMIT: u64 = 1 << 20;
const DOMAIN_BITS: u64 = 1 << 26;
const CHUNK: usize = 512;

#[derive(Clone, Copy)]
struct Edge {
    pat: usize,
    pred: TermId,
    rows: u64,
}

#[derive(Clone, Copy)]
struct Unary {
    perm: Perm,
    prefix: [TermId; 2],
    rows: u64,
}

struct Triangle {
    seed: Edge,
    left: Edge,
    right: Edge,
    filters: [Option<Unary>; 3],
    late_filter: Option<Unary>,
}

impl Triangle {
    fn plan(order: &[usize], plans: &[(Perm, [Slot; 3])], counts: &[u64]) -> Option<Self> {
        let &[a, b, c] = order else { return None };
        let mut edges = [None; 3];
        let mut filters = [None; 3];
        for (pat, (&(perm, key), &rows)) in plans.iter().zip(counts).enumerate() {
            match key {
                [Slot::Const(Some(pred)), Slot::Var(i), Slot::Var(j)]
                    if matches!(perm, Perm::Pso | Perm::Pos) =>
                {
                    let pos = [(a, b), (a, c), (b, c)]
                        .iter()
                        .position(|&pair| pair == (i, j))?;
                    if edges[pos].replace(Edge { pat, pred, rows }).is_some() {
                        return None;
                    }
                }
                [Slot::Const(Some(p)), Slot::Const(Some(q)), Slot::Var(i)] => {
                    let pos = order.iter().position(|&v| v == i)?;
                    if filters[pos]
                        .replace(Unary {
                            perm,
                            prefix: [p, q],
                            rows,
                        })
                        .is_some()
                    {
                        return None;
                    }
                }
                _ => return None,
            }
        }
        let [Some(seed), Some(left), Some(right)] = edges else {
            return None;
        };
        // Scan a smallest edge only when at least one trailing relation is
        // substantially larger. Avoid scans for highly selective filters.
        let small = left.rows.min(right.rows);
        if !(LF_PAR_MIN as u64..=SEED_LIMIT).contains(&seed.rows)
            || small < seed.rows
            || left.rows.max(right.rows) < seed.rows * 4
            || filters
                .iter()
                .zip([seed.rows, seed.rows, small])
                .any(|(u, n)| {
                    u.is_some_and(|f| {
                        f.rows > DOMAIN_BITS
                            || f.rows.saturating_mul(64) < n
                            || f.rows > n.saturating_mul(8)
                    })
                })
        {
            return None;
        }
        // With a selective seed endpoint, few pairs are likely to reach
        // the last level. Probe a large final label only on actual matches
        // instead of scanning more IDs than the smaller trailing relation.
        let late_filter = if filters[2].is_some_and(|u| u.rows > small)
            && filters[..2]
                .iter()
                .flatten()
                .any(|u| u.rows * 4 < seed.rows)
        {
            filters[2].take()
        } else {
            None
        };
        Some(Self {
            late_filter,
            seed,
            left,
            right,
            filters,
        })
    }
}

struct Domain {
    first: u64,
    words: Vec<u64>,
}

impl Domain {
    fn build<S: Snapshot + ?Sized>(
        snap: &S,
        unary: Option<Unary>,
        check: impl Fn(),
    ) -> Option<Self> {
        let mut set = Self {
            first: 0,
            words: Vec::new(),
        };
        let Some(filter) = unary else {
            return Some(set);
        };
        // Permit a compact bitmap even for infrequent labels interleaved
        // across a few million IDs. Larger spans must justify the space.
        let limit = (filter.rows * 128).clamp(1 << 22, DOMAIN_BITS);
        for batch in snap.scan(filter.perm, &filter.prefix) {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            for &id in &batch.cols[2] {
                if set.words.is_empty() {
                    set.first = id.0;
                }
                let bit = id.0.checked_sub(set.first)?;
                if bit >= limit {
                    return None;
                }
                let word = (bit / 64) as usize;
                if word >= set.words.len() {
                    set.words.resize((word + 1).next_power_of_two(), 0);
                }
                set.words[word] |= 1 << (bit % 64);
            }
        }
        (!set.words.is_empty()).then_some(set)
    }
    #[inline]
    fn contains(&self, id: TermId) -> bool {
        if self.words.is_empty() {
            return true;
        }
        let bit = id.0.wrapping_sub(self.first);
        bit < self.words.len() as u64 * 64
            && self.words[(bit / 64) as usize] & (1 << (bit % 64)) != 0
    }
}

/// The last neighborhood loaded from one relation. A failed admission for
/// a high-degree endpoint is also remembered, avoiding repeated scans.
#[derive(Default)]
struct Neighbors {
    last: Option<(TermId, bool)>,
    ids: Vec<TermId>,
}

impl Neighbors {
    fn load(
        &mut self,
        probes: &mut [Box<dyn Probe + '_>],
        edge: Edge,
        id: TermId,
    ) -> Option<&[TermId]> {
        if let Some((prev, ok)) = self.last
            && prev == id
        {
            return ok.then_some(&self.ids);
        }
        let probe = &mut probes[edge.pat];
        let prefix = [edge.pred, id];
        let fits = probe
            .collect_tail(&prefix, LIST_LIMIT, &mut self.ids)
            .unwrap_or_else(|e| storage_failure(e));
        self.last = Some((id, fits));
        fits.then_some(&self.ids)
    }
}

fn intersect(mut a: &[TermId], mut b: &[TermId], mut emit: impl FnMut(TermId)) {
    while let (Some(&x), Some(&y)) = (a.first(), b.first()) {
        if x == y {
            emit(x);
            a = &a[1..];
            b = &b[1..];
        } else if x < y {
            a = if a.len() > b.len() * 8 {
                &a[a.partition_point(|&v| v < y)..]
            } else {
                &a[1..]
            };
        } else {
            b = if b.len() > a.len() * 8 {
                &b[b.partition_point(|&v| v < x)..]
            } else {
                &b[1..]
            };
        }
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// `row` is absent for COUNT, which never allocates output rows.
    pub(super) fn triangle(
        &self,
        order: &[usize],
        plans: &[(Perm, [Slot; 3])],
        counts: &[u64],
        row: Option<&[TermId]>,
    ) -> Option<(Vec<TermId>, u64)> {
        if self.budget.is_some() {
            return None;
        }
        let plan = Triangle::plan(order, plans, counts)?;
        self.check();
        let filter = |i| Domain::build(self.snap, plan.filters[i], || self.check());
        let (seeds, domain) = rayon::join(
            || {
                let a = filter(0)?;
                let b = filter(1)?;
                let mut seeds = Vec::with_capacity(plan.seed.rows as usize);
                for batch in self.snap.scan(plans[plan.seed.pat].0, &[plan.seed.pred]) {
                    self.check();
                    let batch = batch.unwrap_or_else(|e| storage_failure(e));
                    for (&x, &y) in batch.cols[1].iter().zip(&batch.cols[2]) {
                        if a.contains(x) && b.contains(y) {
                            seeds.push((x, y));
                        }
                    }
                }
                Some(seeds)
            },
            || filter(2),
        );
        let (seeds, domain) = (seeds?, domain?);
        let parts: Vec<_> = seeds
            .par_chunks(CHUNK)
            .map(|pairs| {
                let mut probes = self.make_probes(plans);
                let mut late = plan.late_filter.map(|u| (u, self.snap.probe(u.perm)));
                let mut current = row.map_or_else(|| vec![UNBOUND; self.w], |r| r.to_vec());
                let (mut left, mut right) = (Neighbors::default(), Neighbors::default());
                let mut out = Vec::new();
                let mut count = 0;
                for (i, &(a, b)) in pairs.iter().enumerate() {
                    self.check();
                    current[order[0]] = a;
                    current[order[1]] = b;
                    if let Some(xs) = left.load(&mut probes, plan.left, a) {
                        if xs.is_empty() {
                            continue;
                        }
                        let mut emit = |c| {
                            let keep = match &mut late {
                                Some((u, probe)) => {
                                    probe
                                        .seek(&u.prefix, c)
                                        .unwrap_or_else(|e| storage_failure(e))
                                        == Some(c)
                                }
                                None => domain.contains(c),
                            };
                            if !keep {
                                return;
                            }
                            if row.is_some() {
                                current[order[2]] = c;
                                out.extend_from_slice(&current);
                            } else {
                                count = checked_count(count, 1);
                            }
                        };
                        // Consecutive pairs can share one short right list.
                        // A failed admission (a hub) still allows a fused probe.
                        let reuse = match right.last {
                            Some((prev, fits)) if prev == b => fits,
                            _ => pairs.get(i + 1).is_some_and(|&(_, next)| next == b),
                        };
                        if !reuse
                            && probes[plan.right.pat]
                                .intersect_tail(&[plan.right.pred, b], xs, &mut emit)
                                .unwrap_or_else(|e| storage_failure(e))
                        {
                            continue;
                        }
                        if let Some(ys) = right.load(&mut probes, plan.right, b) {
                            intersect(xs, ys, emit);
                            continue;
                        }
                    }
                    current[order[2]] = UNBOUND;
                    if row.is_some() {
                        self.lf_depth::<false>(
                            plans,
                            counts,
                            order,
                            2,
                            &mut current,
                            &mut probes,
                            &mut out,
                            &super::Expansion::new(None, 0),
                        );
                    } else {
                        count = checked_count(
                            count,
                            self.lf_count_depth(plans, counts, order, 2, &mut current, &mut probes),
                        );
                    }
                }
                (out, count)
            })
            .collect();
        let mut ids = Vec::with_capacity(parts.iter().map(|p| p.0.len()).sum());
        let mut n = 0;
        for (part, c) in parts {
            self.check();
            ids.extend_from_slice(&part);
            n = checked_count(n, c);
        }
        Some((ids, n))
    }
}
