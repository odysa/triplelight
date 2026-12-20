//! A DISTINCT over a deterministic BGP needs only one witness for each live binding.
//! Keep the first, before probing the remaining patterns. The final DISTINCT still runs.
use super::{ProjectedBgp, Slot, TermId, Trace};
use std::collections::HashSet;

/// Bound the auxiliary ID set independently of the size of the join result.
const MAX_KEYS: usize = 1 << 18;

/// Keep the first occupied 4,096-ID page in each bucket as a bitmap.
/// On a bucket collision, use the complete ID in the overflow set. A page
/// never changes owner, so the same ID always follows the same path.
struct KeySet {
    pages: Vec<Option<Box<Page>>>,
    other: crate::id_hash::FastSet<TermId>,
}

struct Page {
    number: u64,
    words: [u64; 64],
}

impl KeySet {
    fn new(expected: usize) -> Self {
        // Up to 1,024 pages. Bound the auxiliary space for sparse inputs.
        let count = (expected / 128).clamp(1, 1024).next_power_of_two();
        Self { pages: std::iter::repeat_with(|| None).take(count).collect(), other: Default::default() }
    }

    #[inline]
    fn insert(&mut self, id: TermId) -> bool {
        let number = id.0 >> 12;
        let bucket = number as usize & (self.pages.len() - 1);
        let page = self.pages[bucket].get_or_insert_with(|| Box::new(Page { number, words: [0; 64] }));
        if page.number != number { return self.other.insert(id) }
        let word = &mut page.words[(id.0 >> 6) as usize & 63];
        let bit = 1 << (id.0 & 63);
        let new = *word & bit == 0;
        *word |= bit;
        new
    }
}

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
    /// If reading this edge discharges the last varying input, its posting
    /// lists can be combined as an ordered union. The bound endpoint cannot
    /// occur in any filter, including one still waiting for the free endpoint.
    /// Thus two equal outputs here also agree on every pending filter.
    pub(super) fn union<S: super::Snapshot + ?Sized>(
        &mut self, bgp: &super::Bgp<'_, S>, pat: &[Slot; 3], bound: &HashSet<usize>, rows: &[TermId],
    ) -> Option<Vec<TermId>> {
        use super::{Perm, UNBOUND, storage_failure};
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *pat else { return None };
        let w = self.uses.len();
        if s == o || self.remaining <= 1 || !(2..=1024).contains(&(rows.len() / w)) { return None }
        let (key, free, perm) = match (bound.contains(&s), bound.contains(&o)) {
            (true, false) => (s, o, Perm::Pso),
            (false, true) => (o, s, Perm::Pos),
            _ => return None,
        };
        if self.uses[key] != 1 || self.uses[free] < 2 || bound.iter().any(|&v| {
            v != key && self.uses[v] != 0 && !self.fixed.contains(&v)
        }) { return None }
        if rows.chunks_exact(w).any(|row| row[free] != UNBOUND) { return None }

        let mut probe = bgp.snap.probe(perm);
        let mut keys = KeySet::new(1 << 15);
        let mut out = Vec::new();
        let mut visited = 0usize;
        for row in rows.chunks_exact(w) {
            bgp.check();
            probe.visit(&[p, row[key]], &mut |id| {
                if visited.is_multiple_of(4096) { bgp.check() }
                visited += 1;
                // Past the cap, let the final DISTINCT deal with any duplicates.
                if out.len() >= MAX_KEYS.saturating_mul(w) || keys.insert(id) {
                    let cell = out.len() + free;
                    out.extend_from_slice(row);
                    out[cell] = id;
                }
            }).unwrap_or_else(|e| storage_failure(e));
        }
        self.removed += visited - out.len() / w;
        Some(out)
    }

    pub(super) fn after_join(
        &mut self, pat: &[Slot; 3], bound: &HashSet<usize>, rows: &mut Vec<TermId>, fused: bool, check: impl Fn(),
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
        if fused || !discharged || self.remaining == 0 || width == 0 { return }
        let n = rows.len() / width;
        if !(64..=MAX_KEYS).contains(&n) { return }
        // A one-column frontier is common when a many-to-many edge connects a
        // fixed anchor to a set of candidates. Keep wide bindings on the usual path.
        let mut live = bound.iter().copied().filter(|v| self.uses[*v] != 0 && !self.fixed.contains(v));
        if let Some(key) = live.next() {
            if live.next().is_some() { return }
            let mut seen = KeySet::new(n);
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


#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn page_boundaries_and_collisions_use_exact_ids() {
        for n in [1, 1200, MAX_KEYS] {
            let mut keys = KeySet::new(n);
            let mut expected = HashSet::new();
            for &tag in &[0, 1 << 60, 7 << 60, 0, 1 << 60] {
                for page in [0, 1024, 1, 1025, 1024, 0, 1] {
                    for offset in [0, 63, 64, 4095, 63, 4094] {
                        let id = TermId(tag + page * 4096 + offset);
                        assert_eq!(keys.insert(id), expected.insert(id));
                    }
                }
            }
        }
    }
}
