//! Apply one positive dependency predicate to a product. The same
//! propagation accepts two input representations. The early join keeps
//! the factors separate until a pair is proved. The late filter retains
//! the order and multiplicity of a materialized input.
use crate::path::{
    Csr, Ctx, Endpoint, FastMap, FastSet, GraphPattern, P, Perm, Row, Slot, Snapshot, TermId,
    UNBOUND, Walk,
};
use crate::triple_term_free;
use std::sync::Arc;
mod arms;
use arms::{Pattern, RowSpace, Witnesses};
use std::sync::OnceLock;

mod propagation;
use propagation::Propagation;

#[derive(Clone, Copy, PartialEq)]
enum Input {
    Factors,
    Rows,
}

fn selected(input: Input) -> Option<bool> {
    static PROBE: OnceLock<Option<(Input, bool)>> = OnceLock::new();
    let (requested, trace) = (*PROBE.get_or_init(|| {
        if std::env::var_os("TL_CRJ").is_some() || std::env::var_os("TL_TICKET_CONTROL").is_some() {
            return None;
        }
        let requested = match std::env::var("TL_BRIDGE").as_deref() {
            Ok("bits-few") => Input::Factors,
            Ok("late-few") => Input::Rows,
            _ => return None,
        };
        Some((
            requested,
            std::env::var("TL_BRIDGE_TRACE").as_deref() == Ok("1"),
        ))
    }))?;
    (input == requested).then_some(trace)
}

fn flip(a: &[TermId], b: &[TermId]) -> bool {
    (b.len(), b) < (a.len(), a)
}

struct Split {
    anchor: Vec<Pattern>,
    arms: [Vec<Pattern>; 2],
}

// With the separator bound the remaining arm variables are disjoint.
// A prefix scan enforces repeated variables and the original seed bindings.
fn split(patterns: &[Pattern], masks: &[u128], [x, y]: [usize; 2]) -> Option<Split> {
    let all = masks.iter().fold(0u128, |a, b| a | b);
    let ends = (1u128 << x) | (1u128 << y);
    if all & ends != ends {
        return None;
    }
    let mut choices = all & !ends;
    while choices != 0 {
        let at = 1u128 << choices.trailing_zeros();
        choices &= choices - 1;
        let reach = |start: usize| {
            let mut group = 1u128 << start;
            loop {
                let was = group;
                for &p in masks {
                    if p & group != 0 {
                        group |= p & !at;
                    }
                }
                if was == group {
                    return group;
                }
            }
        };
        let [a, b] = [reach(x), reach(y)];
        if a & b != 0 {
            continue;
        }
        let mut connected = [false; 3];
        let mut parts: [Vec<Pattern>; 3] = Default::default();
        for (p, &mask) in patterns.iter().zip(masks) {
            let i = if mask & a != 0 {
                0
            } else if mask & b != 0 {
                1
            } else {
                2
            };
            connected[i] |= mask & at != 0;
            parts[i].push(*p);
        }
        if connected.iter().all(|b| *b) {
            let [left, right, anchor] = parts;
            return Some(Split {
                anchor,
                arms: [left, right],
            });
        }
    }
    None
}

struct Factor<'a> {
    ids: Vec<TermId>,
    groups: Vec<&'a [Row]>,
}

fn sort_endpoints<T>(items: &mut [T], id: impl Fn(&T) -> TermId, poll: &impl Fn()) {
    poll();
    let mut comparisons = 0usize;
    items.sort_unstable_by(|a, b| {
        comparisons += 1;
        if comparisons.is_multiple_of(2048) {
            poll();
        }
        id(a).cmp(&id(b))
    });
}

impl<'a> Factor<'a> {
    fn group(rows: &'a mut [Row], column: usize, poll: &impl Fn()) -> Option<Self> {
        sort_endpoints(rows, |row| row[column], poll);
        let mut result = Self {
            ids: Vec::new(),
            groups: Vec::new(),
        };
        // A single endpoint can own the entire bag. Poll on comparisons
        // so a long equal run can still be interrupted.
        let mut compared = 0usize;
        for members in rows.chunk_by(|a, b| {
            compared += 1;
            if compared.is_multiple_of(2048) {
                poll();
            }
            a[column] == b[column]
        }) {
            let id = members[0][column];
            if id == UNBOUND {
                return None;
            }
            result.ids.push(id);
            result.groups.push(members);
        }
        Some(result)
    }

    fn orient(self, other: Self, products: &mut Products) -> (Self, Self, bool) {
        let swap = flip(&self.ids, &other.ids);
        products.keys(self.ids.len(), other.ids.len(), swap);
        if swap {
            (other, self, true)
        } else {
            (self, other, false)
        }
    }

    fn propagate(
        &self,
        other: &Self,
        graph: &Csr,
        work: &mut Propagation,
        poll: impl Fn(),
        mut accept: impl FnMut((usize, &[Row]), (usize, &[Row])) -> Option<()>,
    ) -> Option<()> {
        work.run(graph, &self.ids, &other.ids, poll, |i, j| {
            accept((i, self.groups[i]), (j, other.groups[j]))
        })
    }
}
#[derive(Default)]
struct Products {
    rectangles: usize,
    slots: usize,
    cells: usize,
    keys: [usize; 2],
    flipped: usize,
    hits: usize,
    rows: usize,
}

impl Products {
    fn accept_slots(&mut self, left: usize, right: usize) -> Option<()> {
        self.slots = self.slots.checked_add(left.checked_mul(right)?)?;
        (self.slots <= 1 << 19).then_some(())
    }

    fn keys(&mut self, a: usize, b: usize, swap: bool) {
        self.rectangles += 1;
        self.cells += a * b;
        self.keys[0] += a;
        self.keys[1] += b;
        self.flipped += usize::from(swap);
    }

    // accept_slots bounds the total Cartesian product across all partitions.
    // Each matching group is visited once within its partition.
    fn record_group(&mut self, left: usize, right: usize) -> usize {
        self.hits += 1;
        self.rows += left * right;
        self.rectangles
    }

    fn finish(self, trace: bool, reverse: bool, work: &Propagation) {
        if trace {
            let (visits, blocks) = work.counts();
            eprintln!(
                "BRIDGE190 Bits Few {} {} {} {} {} {} {} {} {} {} 0 {}",
                u8::from(reverse),
                self.rectangles,
                self.slots,
                self.keys[0],
                self.keys[1],
                self.cells,
                self.flipped,
                self.hits,
                self.rows,
                visits,
                blocks
            );
        }
    }
}
// The only overlap is the identical seed. The merge is independent of
// physical traversal direction, even if the projection drops witnesses.
fn product(
    space: &mut RowSpace,
    rows: &mut Vec<Row>,
    a: &[Row],
    b: &[Row],
    poll: impl Fn(),
) -> Option<()> {
    for u in a {
        for v in b {
            if rows.len().is_multiple_of(1024) {
                poll()
            }
            let row = space.push(rows, u)?;
            for (dst, &src) in row.iter_mut().zip(v) {
                if *dst == UNBOUND {
                    *dst = src;
                } else {
                    debug_assert!(src == UNBOUND || *dst == src);
                }
            }
        }
    }
    Some(())
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    // Both orientations share the usual graph and CSR eligibility checks.
    fn factor_graph(&self, id: TermId, reverse: bool) -> Option<Arc<Csr>> {
        if self.count(Perm::Pso, &[id]) > 100_000 {
            return None;
        }
        self.csr(id, reverse, true)
    }

    // Return the producer's tracing choice only when the arm is enabled.
    pub(crate) fn factor_projection(&self) -> Option<bool> {
        selected(Input::Factors).filter(|_| self.csr.borrow().enabled)
    }

    pub(crate) fn materialize_factors(
        &self,
        left: &GraphPattern,
        right: &GraphPattern,
    ) -> Option<Vec<Row>> {
        let mut rows = Vec::new();
        let mut space = RowSpace::default();
        self.visit_bridge(left, right, |_, (_, a), (_, b)| {
            // Decline a known oversized product before copying any of it.
            // RowSpace also enforces the limit on retained spare capacity.
            let next = rows.len().checked_add(a.len().checked_mul(b.len())?)?;
            if self.row_bytes().checked_mul(next as u64)? > arms::WITNESS_BYTES as u64 {
                return None;
            }
            product(&mut space, &mut rows, a, b, || self.check())
        })?;
        Some(rows)
    }

    // The sink receives a partition number and two indexed witness groups.
    // It must discard all private output if the producer declines.
    pub(crate) fn visit_bridge(
        &self,
        left: &GraphPattern,
        right: &GraphPattern,
        emit: impl FnMut(usize, (usize, &[Row]), (usize, &[Row])) -> Option<()>,
    ) -> Option<()> {
        let trace = selected(Input::Factors)?;
        if self.vars.len() > 128
            || !self.csr.borrow().enabled
            || self.force_wide_tables
            || self.budget.is_some()
            || self.data.get().is_some()
        {
            return None;
        }
        let GraphPattern::Bgp { patterns } = left else {
            return None;
        };
        let GraphPattern::Path {
            subject,
            path,
            object,
        } = right
        else {
            return None;
        };
        if !(3..=8).contains(&patterns.len()) || !triple_term_free(patterns) {
            return None;
        }
        let (Endpoint::Column(x), Endpoint::Column(y)) =
            (self.endpoint(subject)?, self.endpoint(object)?)
        else {
            return None;
        };
        if x == y {
            return None;
        }
        let Walk {
            predicate: Some(id),
            reverse,
            zero: false,
            once: false,
        } = Walk::from_path(&self.resolve_path(path), false)?
        else {
            return None;
        };
        let compiled: Vec<_> = patterns.iter().map(|p| self.slots(p)).collect();
        let mut masks = Vec::with_capacity(patterns.len());
        for slots in &compiled {
            // Keep every variable incidence, including the predicate.
            // A missing constant is handled by ordinary BGP evaluation.
            masks.push(slots.iter().fold(0u128, |mask, slot| match slot {
                Slot::Var(col) => mask | (1u128 << *col),
                _ => mask,
            }));
        }
        let plan = split(&compiled, &masks, [x, y])?;
        let mut work = Witnesses::new(self.snap, || self.check());
        let seeds = work.read(&plan.anchor, self.empty_row(), 96)?;
        let partitions = seeds.into_iter().map(|seed| {
            let u = work.read(&plan.arms[0], seed.clone(), 1 << 19)?;
            if u.is_empty() {
                return Some([u, Vec::new()]);
            }
            let v = work.read(&plan.arms[1], seed, (1 << 19) / u.len())?;
            Some([u, v])
        });
        Relation {
            columns: [x, y],
            reverse,
            trace,
        }
        .expand(
            partitions,
            |rev| self.factor_graph(id, rev),
            || self.check(),
            emit,
        )
    }
}

// Matched late control. Restore the identical physical order and run
// the same propagation kernel after the ordinary input has been built.
// One word per goal holds the verdicts; no pair hash table is needed.

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(in crate::path) fn late_control(
        &self,
        s: Endpoint,
        p: &P,
        o: Endpoint,
        rows: &mut Vec<Row>,
    ) -> Option<()> {
        let trace = selected(Input::Rows)?;
        if !self.csr.borrow().enabled
            || rows.is_empty()
            || rows.len() > (1 << 19)
            || self.budget.is_some()
            || self.data.get().is_some()
        {
            return None;
        }
        let (Endpoint::Column(x), Endpoint::Column(y)) = (s, o) else {
            return None;
        };
        if x == y {
            return None;
        }
        let Walk {
            predicate: Some(id),
            reverse,
            zero: false,
            once: false,
        } = Walk::from_path(p, false)?
        else {
            return None;
        };
        Relation {
            columns: [x, y],
            reverse,
            trace,
        }
        .retain(rows, |rev| self.factor_graph(id, rev), || self.check())
    }
}

/// Join one positive path to either arm bags or an existing bag.
/// Both forms choose their own orientation and load the same relation on
/// first use. The planner never owns the scratch, indexes or transpose.
struct Relation {
    columns: [usize; 2],
    reverse: bool,
    trace: bool,
}
impl Relation {
    fn expand(
        self,
        partitions: impl Iterator<Item = Option<[Vec<Row>; 2]>>,
        load: impl Fn(bool) -> Option<Arc<Csr>>,
        poll: impl Fn(),
        mut emit: impl FnMut(usize, (usize, &[Row]), (usize, &[Row])) -> Option<()>,
    ) -> Option<()> {
        let Self {
            columns: [x, y],
            reverse,
            trace,
        } = self;
        let mut products = Products::default();
        let mut work = Propagation::default();
        let mut graphs = [None, None];

        for part in partitions {
            let [mut u, mut v] = part?;
            if u.is_empty() || v.is_empty() {
                continue;
            }
            products.accept_slots(u.len(), v.len())?;
            let (sources, targets, swapped) = Factor::group(&mut u, x, &poll)?
                .orient(Factor::group(&mut v, y, &poll)?, &mut products);
            let rev = reverse ^ swapped;
            let slot = &mut graphs[usize::from(rev)];
            if slot.is_none() {
                *slot = Some(load(rev)?);
            }
            let graph = slot.as_deref()?;
            sources.propagate(&targets, graph, &mut work, &poll, |a, b| {
                let partition = products.record_group(a.1.len(), b.1.len());
                emit(partition, a, b)
            })?;
        }
        poll();
        products.finish(trace, reverse, &work);
        Some(())
    }

    fn retain(
        self,
        rows: &mut Vec<Row>,
        load: impl FnOnce(bool) -> Option<Arc<Csr>>,
        poll: impl Fn(),
    ) -> Option<()> {
        let Self {
            columns: [x, y],
            reverse,
            trace,
        } = self;
        let axis = |i: usize| {
            let mut distinct = FastSet::default();
            for (k, r) in rows.iter().enumerate() {
                if k.is_multiple_of(2048) {
                    poll()
                }
                if r[i] == UNBOUND {
                    return None;
                }
                distinct.insert(r[i]);
            }
            let mut ids = Vec::new();
            ids.try_reserve_exact(distinct.len()).ok()?;
            for (k, id) in distinct.into_iter().enumerate() {
                if k.is_multiple_of(2048) {
                    poll();
                }
                ids.push(id);
            }
            sort_endpoints(&mut ids, |&id| id, &poll);
            Some(ids)
        };
        let a = axis(x)?;
        let b = axis(y)?;
        if a.len().min(b.len()) > 128 {
            return None;
        }
        let turn = flip(&a, &b);
        let (roots, goals, u, v) = if turn { (&b, &a, y, x) } else { (&a, &b, x, y) };
        let mut by_root = FastMap::default();
        let mut by_goal = FastMap::default();
        by_goal.try_reserve(goals.len()).ok()?;
        for (i, g) in roots.iter().enumerate() {
            by_root.insert(*g, 1u128 << i);
        }
        for (j, g) in goals.iter().enumerate() {
            if j.is_multiple_of(2048) {
                poll();
            }
            by_goal.insert(*g, j);
        }
        let graph = load(reverse ^ turn)?;
        let mut yes = vec![0u128; goals.len()];
        let mut work = Propagation::default();
        work.run(&graph, roots, goals, &poll, |i, j| {
            yes[j] |= 1u128 << i;
            Some(())
        })?;
        let slots = rows.len();
        let mut n = 0usize;
        rows.retain(|r| {
            if n.is_multiple_of(2048) {
                poll()
            }
            n += 1;
            yes[by_goal[&r[v]]] & by_root[&r[u]] != 0
        });
        poll();
        if trace {
            let (visits, blocks) = work.counts();
            eprintln!(
                "LATE190 Late Few {} {} {} {} {} {} {} {} {} 0 {}",
                u8::from(reverse),
                slots,
                a.len(),
                b.len(),
                a.len() * b.len(),
                u8::from(turn),
                yes.iter().map(|v| v.count_ones()).sum::<u32>(),
                rows.len(),
                visits,
                blocks
            );
        }
        Some(())
    }
}

#[cfg(test)]
mod tests;
