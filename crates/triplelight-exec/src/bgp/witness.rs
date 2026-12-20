//! A DISTINCT over a deterministic BGP needs only one witness for each live binding.
//! Keep the first, before probing the remaining patterns. The final DISTINCT still runs.
use super::{ProjectedBgp, Slot, TermId, Trace};
use std::collections::HashSet;

/// Bound the auxiliary ID set independently of the size of the join result.
const MAX_KEYS: usize = 1 << 18;

pub(super) struct Witnesses {
    uses: Vec<usize>,
    fixed: HashSet<usize>,
    remaining: usize,
    removed: usize,
}

impl ProjectedBgp {
    pub(super) fn witnesses(
        &self, pats: &[[Slot; 3]], width: usize, lookup: impl Fn(&str) -> Option<usize>,
    ) -> Option<Witnesses> {
        let keys = self.distinct_keys.as_ref()?;
        let mut uses = vec![0; width];
        // Projected, ordered and filtered variables stay live until the end, even
        // if the optimizer pushes only some of the conjuncts into the join.
        for name in keys {
            if let Some(slot) = lookup(name) { uses[slot] = 1 }
        }
        if !pats.iter().flatten().any(|slot| matches!(slot, Slot::Var(v) if uses[*v] == 0)) { return None }
        for slot in pats.iter().flatten() {
            if let Slot::Var(v) = slot { uses[*v] += 1 }
        }
        Some(Witnesses { uses, fixed: HashSet::new(), remaining: pats.len(), removed: 0 })
    }
}

impl Witnesses {
    pub(super) fn after_join(
        &mut self, pat: &[Slot; 3], bound: &HashSet<usize>, rows: &mut Vec<TermId>, check: impl Fn(),
    ) {
        self.remaining -= 1;
        let mut discharged = false;
        for slot in pat {
            if let Slot::Var(v) = slot {
                self.uses[*v] -= 1;
                discharged |= self.uses[*v] == 0;
            }
        }
        let width = self.uses.len();
        if rows.len() == width {
            // Extending a singleton can never change one of its already bound IDs.
            self.fixed.clone_from(bound);
        }
        if !discharged || self.remaining == 0 || width == 0 { return }
        let n = rows.len() / width;
        if !(64..=MAX_KEYS).contains(&n) { return }
        // A one-column frontier is common when a many-to-many edge connects a
        // fixed anchor to a set of candidates. Keep wide bindings on the usual path.
        let mut live = bound.iter().copied().filter(|v| self.uses[*v] != 0 && !self.fixed.contains(v));
        if let Some(key) = live.next() {
            if live.next().is_some() { return }
            let mut seen = crate::id_hash::fast_set(n);
            let mut write = 0;
            for (i, read) in (0..rows.len()).step_by(width).enumerate() {
                if i.is_multiple_of(4096) { check() }
                if seen.insert(rows[read + key]) {
                    if read != write { rows.copy_within(read..read + width, write) }
                    write += width;
                }
            }
            rows.truncate(write);
        } else {
            rows.truncate(width);
        }
        self.removed += n - rows.len() / width;
    }

    pub(super) fn explain(&self, trace: &mut Trace) {
        if self.removed > 0 { trace.note("witnesses_removed", self.removed) }
    }
}
