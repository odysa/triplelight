//! After the opening round the linked scan consumes entire rows in
//! factor order. Every future row is either empty, settled entirely by
//! reverse certificates, or resumable from one actual first arrival.
//! Column tapes, prepaid discoveries and completed-row totals stay live.
use super::{Searches, Shore, Space, TermId, UNBOUND};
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

    fn resume_row(
        &mut self,
        reverse: bool,
        root: TermId,
        first: TermId,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let side = if reverse {
            &mut self.reverse
        } else {
            &mut self.forward
        };
        side.resume_first(root, first, space)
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
    /// Reserve the overlap explicitly. Until the final suspended term
    /// is copied nothing is reclaimed and a decline keeps all tapes.
    pub(super) fn freeze(
        &mut self,
        rows: Shore<'_>,
        reverse: bool,
        walks: &mut Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let bytes = (rows.len() * size_of::<TermId>()) as u64;
        let mut first = Vec::new();
        if space.input(bytes).is_none() {
            self.declined = true;
            return Some(());
        }
        if first.try_reserve_exact(rows.len()).is_err() {
            self.declined = true;
            space.release(first, bytes);
            return Some(());
        }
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
}
