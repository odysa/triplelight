//! After the opening round the linked scan consumes entire rows in
//! factor order. Every future row is either empty, settled entirely by
//! reverse certificates, or resumable from one actual first arrival.
//! Column tapes, prepaid discoveries and completed-row totals stay live.
use super::{Searches, Shore, Space, TermId, UNBOUND, ledger};
use std::fmt::Write;

impl Searches<'_> {
    fn suspend_rows(
        &mut self,
        rows: Shore<'_>,
        reverse: bool,
        first: &mut Vec<TermId>,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let side = self.side(reverse);
        for (i, key) in rows.entries() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            first.push(side.suspend_first(key)?)
        }
        let bytes = side.directory_size();
        self.recycle(reverse, space);
        bytes.checked_sub(self.side(reverse).directory_size())
    }

    fn suspend_opening(
        &mut self,
        reverse: bool,
        root: TermId,
        space: &mut Space<'_>,
    ) -> Option<TermId> {
        let side = self.side_mut(reverse);
        let first = side.suspend_first(root)?;
        side.recycle(space);
        Some(first)
    }

    fn resume_row(
        &mut self,
        reverse: bool,
        root: TermId,
        first: TermId,
        space: &mut Space<'_>,
    ) -> Option<()> {
        self.side_mut(reverse).resume_first(root, first, space)
    }
}

#[derive(Default)]
pub(super) struct Frozen {
    first: Option<Vec<TermId>>,
    declined: bool,
    released: u64,
    restored: u64,
}

impl Frozen {
    /// Only non-empty suspended rows can receive credits for future
    /// requests. The ledger borrows the opening once to order them.
    pub(super) fn arrange(
        &self,
        credits: &mut [ledger::Credit],
        space: &Space<'_>,
    ) -> Option<usize> {
        Some(ledger::arrange(credits, self.first.as_deref()?, || {
            space.check()
        }))
    }

    /// A frozen first edge can meet a known reverse arrival or be
    /// the complete positive-length path on its own.
    pub(super) fn connects(
        &self,
        index: usize,
        target: TermId,
        reached: impl FnOnce(TermId) -> bool,
    ) -> bool {
        self.first.as_ref().is_some_and(|first| {
            let f = first[index];
            f != UNBOUND && (f == target || reached(f))
        })
    }

    fn reserve(&mut self, n: usize, space: &mut Space<'_>) -> Option<Vec<TermId>> {
        let bytes = (n * size_of::<TermId>()) as u64;
        if space.input(bytes).is_none() {
            self.declined = true;
            return None;
        }
        let mut first = Vec::new();
        if first.try_reserve_exact(n).is_err() {
            self.declined = true;
            space.release(first, bytes);
            return None;
        }
        Some(first)
    }

    /// Reserve before buying the first event. On denial we retain the
    /// ordinary directories and can safely continue the opening.
    pub(super) fn reserve_opening(&mut self, n: usize, space: &mut Space<'_>) {
        let Some(mut first) = self.reserve(n, space) else {
            return;
        };
        while first.len() < n {
            space.check();
            first.resize((first.len() + 4096).min(n), UNBOUND);
        }
        self.first = Some(first);
    }

    /// Reserve the overlap explicitly. Until the final suspended term
    /// is copied nothing is reclaimed and a decline keeps all tapes.
    pub(super) fn freeze(
        &mut self,
        rows: Shore<'_>,
        reverse: bool,
        walks: &mut Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<()> {
        if self.first.is_some() || self.declined {
            return Some(());
        }
        let Some(mut first) = self.reserve(rows.len(), space) else {
            return Some(());
        };
        self.released = walks.suspend_rows(rows, reverse, &mut first, space)?;
        self.first = Some(first);
        Some(())
    }

    /// An unopened row has already been paid by reverse_count. A row
    /// with an empty first posting cannot have any positive arrival
    /// under a positive-length path. Neither can accept future credit.
    pub(super) fn opened(
        &self,
        i: usize,
        s: TermId,
        reverse: bool,
        walks: &Searches<'_>,
        space: &Space<'_>,
    ) -> bool {
        if let Some(first) = &self.first {
            first[i] != UNBOUND
        } else {
            walks.first_contact(s, reverse, space).is_some()
        }
    }

    pub(super) fn begin(
        &mut self,
        i: usize,
        s: TermId,
        reverse: bool,
        walks: &mut Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let Some(first) = &self.first else {
            return Some(walks.first_contact(s, reverse, space).flatten());
        };
        if first[i] == UNBOUND {
            return Some(None);
        }
        walks.resume_row(reverse, s, first[i], space)?;
        self.restored += 1;
        Some(Some(first[i]))
    }

    /// All extra probes open distinct new row cursors. After
    /// reclamation the logical count still includes each of them.
    pub(super) fn roles(
        &self,
        matched: usize,
        probes: usize,
        reverse: bool,
    ) -> Option<(usize, usize)> {
        self.first.as_ref()?;
        let rows = matched + probes;
        Some(if reverse {
            (matched, rows)
        } else {
            (rows, matched)
        })
    }

    pub(super) fn record(&self, out: &mut String) {
        let bytes = self.first.as_deref().map_or(0, size_of_val);
        write!(out,r#","window_bytes":{bytes},"window_declined":{},"window_released":{},"window_resumed":{}"#,self.declined,self.released,self.restored).unwrap();
    }

    /// A probe can advance its anchor more than once, never its row.
    /// No row-local ordinal crosses this cut. Credits are keyed by
    /// factor positions, so a reused cursor ID cannot redeem a claim.
    pub(super) fn suspend(
        &mut self,
        i: usize,
        s: TermId,
        reverse: bool,
        walks: &mut Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<()> {
        if let Some(first) = &mut self.first {
            first[i] = walks.suspend_opening(reverse, s, space)?;
        }
        Some(())
    }

    pub(super) fn opening(
        &self,
        i: usize,
        key: Option<TermId>,
        reverse: bool,
        walks: &Searches<'_>,
        space: &Space<'_>,
    ) -> Option<Option<TermId>> {
        let s = key?;
        let Some(first) = &self.first else {
            return walks.first_contact(s, reverse, space);
        };
        Some((first[i] != UNBOUND).then_some(first[i]))
    }

    /// If the grouped index cannot fit, restore the original state of
    /// each row before visiting its cells in column order. An unprobed
    /// row still gets its usual virgin cursor through contact_pivot.
    pub(super) fn resume_unindexed(
        &mut self,
        i: usize,
        key: Option<TermId>,
        reverse: bool,
        walks: &mut Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let Some(first) = &self.first else {
            return Some(());
        };
        if let Some(s) = key {
            walks.resume_row(reverse, s, first[i], space)?;
            self.restored += 1;
        } else {
            walks.recycle(reverse, space);
        }
        Some(())
    }
}
