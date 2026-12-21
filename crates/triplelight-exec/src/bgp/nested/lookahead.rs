//! Recover the greedy suffix from its original first bindings. Filtering
//! before a choice is safe only if the *unfiltered* sample can be proved.
use super::{Bgp, HashSet, Slot, Snapshot, TermId, Trace};
use crate::{Reservation, UNBOUND, model::Perm, storage::StorageError, storage_failure};

// Only the first match at each depth matters. A short failed branch can
// backtrack, but an uncertain or long search leaves normal planning intact.
const MAX_TAIL: usize = 8;
const MAX_WIDTH: usize = 64;
const MAX_PROBES: usize = 256;
const SCRATCH: u64 = 4096;

// The witness traversal only enumerates prefix rows. It delegates every
// choice to the caller and cannot mutate the executor's bindings.
type Pick<'a> = dyn Fn(&[usize], &HashSet<usize>, &[TermId]) -> usize + 'a;

struct Preview<'a, S: ?Sized> {
    graph: &'a S,
    pats: &'a [[Slot; 3]],
    check: &'a dyn Fn(),
    pick: &'a Pick<'a>,
    row: [TermId; MAX_WIDTH],
    bound: HashSet<usize>,
    order: [usize; MAX_TAIL],
    len: usize,
    decided: usize,
    probes: usize,
}

impl<S: Snapshot + ?Sized> Preview<'_, S> {
    fn prove<'r>(
        graph: &S,
        pats: &[[Slot; 3]],
        first: usize,
        remaining: &mut [usize],
        rows: impl Iterator<Item = &'r [TermId]>,
        bound: &HashSet<usize>,
        check: impl Fn(),
        pick: impl Fn(&[usize], &HashSet<usize>, &[TermId]) -> usize,
    ) -> Option<usize> {
        let mut state = Preview {
            graph,
            pats,
            check: &check,
            pick: &pick,
            row: [UNBOUND; MAX_WIDTH],
            bound: HashSet::with_capacity(MAX_WIDTH),
            order: [0; MAX_TAIL],
            len: remaining.len(),
            decided: 0,
            probes: 0,
        };
        state.bound.extend(bound);
        state.order[..state.len].copy_from_slice(remaining);
        for row in rows {
            state.row[..row.len()].copy_from_slice(row);
            if state.search(first, 0)? {
                remaining.copy_from_slice(&state.order[..state.len]);
                return Some(state.probes);
            }
        }
        None
    }

    fn charge(&mut self) -> Option<()> {
        (self.check)();
        if self.probes == MAX_PROBES {
            return None;
        }
        self.probes += 1;
        Some(())
    }

    // The first complete row at depth d fixes choice d for every branch.
    // Later dead ends may require revisiting an earlier prefix, but can
    // never undo a choice. A rotation preserves tie order among the rest.
    fn matched(&mut self, depth: usize) -> Option<bool> {
        if depth == self.decided {
            let suffix = &mut self.order[depth..self.len];
            let k = (self.pick)(suffix, &self.bound, &self.row);
            suffix[..=k].rotate_right(1);
            self.decided += 1;
            if self.decided + 1 == self.len {
                return Some(true);
            }
        }
        self.search(self.order[depth], depth + 1)
    }

    // Some(false) exhausts this branch, None declines the entire proof.
    // PSO/POS tail order equals the ordinary extension order when one
    // endpoint is free. Fully bound patterns retain or drop a single row.
    fn search(&mut self, pi: usize, depth: usize) -> Option<bool> {
        let [s, Slot::Const(Some(p)), o] = self.pats[pi] else {
            return None;
        };
        let value = |slot| match slot {
            Slot::Const(id) => id,
            Slot::Var(v) => (self.row[v] != UNBOUND).then_some(self.row[v]),
        };
        let (free, perm, prefix) = match (value(s), value(o)) {
            (Some(a), Some(b)) => {
                self.charge()?;
                return if self
                    .graph
                    .count(Perm::Spo, &[a, p, b])
                    .unwrap_or_else(|e| storage_failure(e))
                    == 0
                {
                    Some(false)
                } else {
                    self.matched(depth)
                };
            }
            (Some(a), None) => (o, Perm::Pso, [p, a]),
            (None, Some(b)) => (s, Perm::Pos, [p, b]),
            _ => return None,
        };
        let Slot::Var(v) = free else {
            return None;
        };
        self.bound.insert(v);
        let mut next = UNBOUND;
        loop {
            self.charge()?;
            let Some(id) = self
                .graph
                .seek(perm, &prefix, next)
                .unwrap_or_else(|e| storage_failure(e))
            else {
                break;
            };
            if id == UNBOUND || id < next {
                storage_failure(StorageError::other("invalid greedy witness order"));
            }
            self.row[v] = id;
            if self.matched(depth)? {
                return Some(true);
            }
            let Some(after) = id.0.checked_add(1) else {
                break;
            };
            next = TermId(after);
        }
        self.bound.remove(&v);
        self.row[v] = UNBOUND;
        Some(false)
    }
}

impl<'a, S: Snapshot + ?Sized> Bgp<'a, S> {
    /// The outer option admits the streaming operator. The inner guard
    /// keeps input slack charged until its original prefix buffer drops.
    pub(super) fn pin_selection(
        &self,
        pats: &[[Slot; 3]],
        first: usize,
        remaining: &mut [usize],
        rows: &Vec<TermId>,
        bound: &HashSet<usize>,
        key: usize,
        trace: Option<&mut Trace>,
    ) -> Option<Option<Reservation<'a>>> {
        if !(2..=MAX_TAIL).contains(&remaining.len()) || self.w > MAX_WIDTH || bound.contains(&key)
        {
            return None;
        }
        let [s, Slot::Const(Some(_)), o] = pats[first] else {
            return None;
        };
        let other = if s == Slot::Var(key) {
            o
        } else if o == Slot::Var(key) {
            s
        } else {
            return None;
        };
        match other {
            Slot::Var(v) if bound.contains(&v) => {}
            Slot::Const(Some(_)) if rows.len() == self.w => {}
            _ => return None,
        }
        if !remaining
            .iter()
            .all(|&i| matches!(pats[i], [s, Slot::Const(Some(_)), o] if s != o))
        {
            return None;
        }
        // The caller started with one empty mapping. Every variable is
        // uniformly bound or free, and the BGP has no other consumer.
        let capacity = (rows.capacity() as u64).checked_mul(size_of::<TermId>() as u64)?;
        let planning = capacity.checked_add(SCRATCH)?;
        let mut held = self
            .budget
            .map(|b| b.try_charge(planning))
            .transpose()
            .ok()?;
        let probes = Preview::prove(
            self.snap,
            pats,
            first,
            remaining,
            rows.chunks_exact(self.w),
            bound,
            || self.check(),
            |suffix, assigned, row| self.greedy_pick(pats, suffix, &[], assigned, &row[..self.w]),
        )?;
        if let Some(tr) = trace {
            tr.note("path_selection", "lookahead");
            tr.note("selection_probes", probes);
            tr.note("selection_choices", remaining.len() - 1);
        }
        if let Some(r) = &mut held {
            r.try_resize(capacity - std::mem::size_of_val(rows.as_slice()) as u64)
                .expect("shrinking a planning reservation");
        }
        Some(held)
    }
}

#[cfg(test)]
mod tests;
