//! Fuse the first two unary patterns of a multi-column BGP. The first
//! column contains one binding per ID in ascending order. The second
//! pattern can only retain a subsequence of those rows. Materialize the
//! complete row width once, after intersection, and resume the same plan.
mod order;
pub(super) use order::Start;

use crate::bgp::{
    Bgp, Consumer, HashSet, Selection, Slot, Snapshot, TermId, Trace, UNBOUND, UnaryKey,
    member_key, storage_failure, unary_key,
};
use std::{sync::OnceLock, time::Instant};

#[derive(Clone, Copy)]
pub(super) enum Mode {
    Plain,
    Packed,
    Adaptive,
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(super) fn seed_mode(
        &self,
        patterns: usize,
        rows: &[TermId],
        post: &Consumer<'_>,
        selection: &Option<Selection<'_>>,
    ) -> Option<Mode> {
        static MODE: OnceLock<Option<Mode>> = OnceLock::new();
        let mode = (*MODE.get_or_init(|| match std::env::var("TL_PACKED_BGP").as_deref() {
            Ok("plain") => Some(Mode::Plain),
            Ok("packed") => Some(Mode::Packed),
            Ok("adaptive") => Some(Mode::Adaptive),
            _ => None,
        }))?;
        (patterns >= 3
            && self.w >= 2
            && self.ranges.is_none()
            && selection.is_none()
            && post.filter.is_none()
            && post.distinct.is_none()
            && rows.len() == self.w
            && rows.iter().all(|&x| x == UNBOUND))
        .then_some(mode)
    }

    pub(super) fn seed_pair(
        &self,
        mode: Mode,
        pats: &[[Slot; 3]],
        [first, second]: [usize; 2],
        trace: Option<&mut Trace>,
    ) -> Option<(usize, Vec<TermId>)> {
        let (v, left) = member_key(&pats[first])?;
        let right = unary_key(&pats[second], v)?;
        event("attempt", 0);
        let start = trace.is_some().then(Instant::now);
        let w = self.w;
        let mut out = Vec::new();
        let mut emit = |x| {
            let end = out.len().saturating_add(w);
            // Bound capacity growth, including the last allocation.
            if end > out.capacity()
                && let Some(budget) = self.budget
            {
                let max = usize::try_from(budget.available() / 8).unwrap_or(usize::MAX);
                let target = out
                    .len()
                    .saturating_mul(2)
                    .min(max.saturating_sub(w))
                    .max(end);
                self.check_budget(w.saturating_add(target));
                out.reserve_exact(target - out.len());
            }
            let at = out.len() + v;
            out.resize(end, UNBOUND);
            out[at] = x;
        };
        let lists = [left, right];
        let access = if !matches!(mode, Mode::Plain)
            && self
                .snap
                .intersect_tails(&lists, &|| self.check(), Some(&mut emit))
                .unwrap_or_else(|e| storage_failure(e))
                .is_some()
        {
            "packed-seed"
        } else if matches!(mode, Mode::Packed) {
            event("declined", 0);
            return None;
        } else {
            self.plain_seed(lists, &mut emit);
            "plain-seed"
        };
        let n = out.len() / w;
        event(access, n);
        if let (Some(tr), Some(t)) = (trace, start) {
            tr.note("seed_second", second);
            tr.step(Some(first), access, 1, n, n, t);
        }
        Some((v, out))
    }
}

fn event(access: &str, rows: usize) {
    static TRACE: OnceLock<bool> = OnceLock::new();
    if *TRACE.get_or_init(|| std::env::var_os("TL_PACKED_TRACE").is_some()) {
        eprintln!("packed_seed access={access} rows={rows}");
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// Predict the exact next greedy choice. Its only sample is the first
    /// binding of the first list. Spoke sampling cannot run at either step.
    /// The first starts from one row, and the second has a connected
    /// unary constraint, which excludes a pure star of free spokes.
    pub(super) fn seed_next(
        &self,
        pats: &[[Slot; 3]],
        first: usize,
        remaining: &[usize],
        leaves: &[usize],
    ) -> Option<usize> {
        let (v, (perm, key)) = member_key(&pats[first])?;
        if !remaining.iter().any(|&i| unary_key(&pats[i], v).is_some()) {
            return None;
        }
        let x = self
            .snap
            .seek(perm, &key, UNBOUND)
            .unwrap_or_else(|e| storage_failure(e))?;
        self.check_budget(self.w.saturating_mul(2));
        let mut sample = vec![UNBOUND; self.w];
        sample[v] = x;
        Some(self.greedy_pick(pats, remaining, leaves, &HashSet::from([v]), &sample))
    }

    /// Control arm. Scan one list and pass its bounded batches to the
    /// ordinary cursor. No compressed postings or wide candidate buffer
    /// are needed. Stores without a merge cursor can still seek by key.
    fn plain_seed(
        &self,
        [(perm, left), (order, right)]: [UnaryKey; 2],
        emit: &mut dyn FnMut(TermId),
    ) {
        let mut probe = self.snap.probe(order);
        for batch in self.snap.scan(perm, &left) {
            self.check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            for keys in batch.cols[2].chunks(256) {
                self.check();
                if !probe
                    .intersect_tail(&right, keys, emit)
                    .unwrap_or_else(|e| storage_failure(e))
                {
                    for &x in keys {
                        match probe.seek(&right, x).unwrap_or_else(|e| storage_failure(e)) {
                            Some(y) if y == x => emit(x),
                            None => return,
                            _ => {}
                        }
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod tests;
