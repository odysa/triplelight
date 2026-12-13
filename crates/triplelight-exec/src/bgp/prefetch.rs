//! Bounded hints for the existing join morsels. Demand probes still produce
//! all rows and report any storage errors.

use super::{Bgp, MORSEL, Perm, Slot, Snapshot, TermId, UNBOUND, probe_key};
use std::sync::OnceLock;

const DEPTH: usize = 32;

pub(super) fn enabled() -> bool {
    static ENABLED: OnceLock<bool> = OnceLock::new();
    *ENABLED.get_or_init(|| std::env::var_os("TRIPLELIGHT_PROBE_PREFETCH").is_some_and(|value| value == "1"))
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(super) fn prefetch_rows(&self, pat: &[Slot; 3], rows: &[TermId]) {
        self.prefetch_morsel(rows.chunks_exact(self.w).map(|row| probe_key(pat, row)));
    }

    pub(super) fn prefetch_leapfrog(
        &self,
        plans: &[(Perm, [Slot; 3])],
        order: &[usize],
        row: &[TermId],
        values: &[TermId],
    ) {
        let [root, next, ..] = order else { return };
        let probes = plans.iter().flat_map(|(perm, key)| {
            let prefix = key.iter().position(|slot| matches!(slot, Slot::Var(v) if v == next))
                .map(|len| &key[..len]);
            let prefix = prefix.filter(|slots| slots.iter().any(|slot| matches!(slot, Slot::Var(v) if v == root)));
            prefix.into_iter().flat_map(move |slots| {
                values.iter().filter_map(move |&value| {
                    let mut ids = [UNBOUND; 3];
                    for (id, slot) in ids.iter_mut().zip(slots) {
                        *id = match slot {
                            Slot::Const(value) => (*value)?,
                            Slot::Var(v) if v == root => value,
                            Slot::Var(v) => row[*v],
                        };
                        if *id == UNBOUND { return None; }
                    }
                    Some((*perm, ids, slots.len()))
                })
            })
        });
        self.prefetch_morsel(probes);
    }

    fn prefetch_morsel(&self, keys: impl Iterator<Item = (Perm, [TermId; 3], usize)>) {
        self.check();
        let keys: Vec<_> = keys.filter(|&(_, _, len)| len != 0).take(MORSEL).collect();
        if keys.is_empty() { return; }
        let probes: Vec<_> = keys.iter().map(|(perm, ids, len)| (*perm, &ids[..*len])).collect();
        self.snap.prefetch(&probes, DEPTH);
    }
}
