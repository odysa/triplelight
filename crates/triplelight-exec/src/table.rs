//! A bag of solutions as one flat buffer of term IDs: `width` IDs per row, `UNBOUND` for an unbound variable.
//!
//! The row count is kept explicitly: a width-0 table (a query without variables, or with all of them projected away)
//! still holds one empty solution per match, which the ID buffer alone cannot count.
use crate::model::TermId;
use crate::UNBOUND;

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct IdTable {
    width: usize,
    rows: usize,
    ids: Vec<TermId>,
}

impl IdTable {
    /// An empty table of `width` columns.
    pub(crate) fn new(width: usize) -> Self { IdTable { width, rows: 0, ids: Vec::new() } }

    /// An empty table with room for `rows` rows.
    pub(crate) fn with_capacity(width: usize, rows: usize) -> Self {
        IdTable { width, rows: 0, ids: Vec::with_capacity(width.saturating_mul(rows)) }
    }

    /// `rows` rows laid out row after row in `ids` (`width * rows` IDs).
    pub(crate) fn from_flat(width: usize, rows: usize, ids: Vec<TermId>) -> Self {
        debug_assert_eq!(ids.len(), width * rows, "a flat table holds width * rows IDs");
        IdTable { width, rows, ids }
    }

    /// One solution binding nothing: the input of a top-level evaluation.
    pub(crate) fn unit(width: usize) -> Self { IdTable { width, rows: 1, ids: vec![UNBOUND; width] } }

    pub(crate) fn len(&self) -> usize { self.rows }
    pub(crate) fn is_empty(&self) -> bool { self.rows == 0 }
    pub(crate) fn width(&self) -> usize { self.width }

    /// Exactly one row, and it binds nothing.
    pub(crate) fn is_unbound_unit(&self) -> bool { self.rows == 1 && self.ids.iter().all(|&x| x == UNBOUND) }

    pub(crate) fn row(&self, i: usize) -> &[TermId] {
        assert!(i < self.rows, "row {i} of {}", self.rows);
        &self.ids[i * self.width..(i + 1) * self.width]
    }

    pub(crate) fn row_mut(&mut self, i: usize) -> &mut [TermId] {
        assert!(i < self.rows, "row {i} of {}", self.rows);
        &mut self.ids[i * self.width..(i + 1) * self.width]
    }

    /// The rows in order; a width-0 table yields `len()` empty rows.
    pub(crate) fn iter(&self) -> impl DoubleEndedIterator<Item = &[TermId]> + ExactSizeIterator + '_ {
        let w = self.width;
        (0..self.rows).map(move |i| &self.ids[i * w..(i + 1) * w])
    }

    /// The rows in order, mutably; a width-0 table yields `len()` empty rows.
    pub(crate) fn iter_mut(&mut self) -> impl Iterator<Item = &mut [TermId]> + '_ {
        // `chunks_exact_mut` cannot take a zero width: width-0 rows are empty slices, the ID buffer is empty.
        let empty = if self.width == 0 { self.rows } else { 0 };
        self.ids.chunks_exact_mut(self.width.max(1)).chain((0..empty).map(|_| <&mut [TermId]>::default()))
    }

    /// Appends one row of `width` IDs.
    pub(crate) fn push(&mut self, row: &[TermId]) {
        debug_assert_eq!(row.len(), self.width, "row width");
        self.ids.extend_from_slice(row);
        self.rows += 1;
    }

    /// Appends every row of `other` (of the same width), in order.
    pub(crate) fn extend_from(&mut self, other: &IdTable) {
        debug_assert_eq!(other.width, self.width, "table width");
        self.ids.extend_from_slice(&other.ids);
        self.rows += other.rows;
    }

    /// Keeps the rows for which `keep` is true, in order.
    pub(crate) fn retain(&mut self, mut keep: impl FnMut(&[TermId]) -> bool) { self.retain_mut(|r| keep(&*r)) }

    /// Keeps the rows for which `keep` is true, in order; `keep` may rewrite the row it keeps (a dropped row's edits
    /// are discarded with it).
    pub(crate) fn retain_mut(&mut self, mut keep: impl FnMut(&mut [TermId]) -> bool) {
        let w = self.width;
        let mut kept = 0;
        for i in 0..self.rows {
            if keep(&mut self.ids[i * w..(i + 1) * w]) {
                if kept != i { self.ids.copy_within(i * w..(i + 1) * w, kept * w) }
                kept += 1;
            }
        }
        self.ids.truncate(kept * w);
        self.rows = kept;
    }

    /// Rows `skip..skip + take` (clamped to the table), as OFFSET / LIMIT pick them.
    pub(crate) fn skip_take(mut self, skip: usize, take: usize) -> Self {
        let start = skip.min(self.rows);
        let end = start.saturating_add(take).min(self.rows);
        self.ids.truncate(end * self.width);
        self.ids.drain(..start * self.width);
        self.rows = end - start;
        self
    }

    /// Keeps the rows `order` lists, in that order: row `i` becomes the old row `order[i]`. `order` holds distinct row
    /// indices. Done in place, with one spare row and a flag per row, so the buffer is never copied.
    pub(crate) fn reorder(&mut self, mut order: Vec<usize>) {
        let (w, kept) = (self.width, order.len());
        // Unlisted rows go after the listed ones, which makes `order` a permutation; they are then cut off.
        let mut done = vec![false; self.rows];
        for &i in &order {
            debug_assert!(!done[i], "row {i} listed twice");
            done[i] = true;
        }
        order.extend((0..self.rows).filter(|&i| !done[i]));
        done.fill(false);
        let mut spare = vec![UNBOUND; w];
        for start in 0..self.rows {
            if done[start] || order[start] == start { continue }
            // Follow the cycle through `start`: each slot takes the row it is assigned, the first one from `spare`.
            spare.copy_from_slice(&self.ids[start * w..(start + 1) * w]);
            let mut at = start;
            loop {
                done[at] = true;
                let from = order[at];
                if from == start {
                    self.ids[at * w..(at + 1) * w].copy_from_slice(&spare);
                    break;
                }
                self.ids.copy_within(from * w..(from + 1) * w, at * w);
                at = from;
            }
        }
        self.ids.truncate(kept * w);
        // A top-k keeps few rows: release the rest of the buffer rather than carry it downstream.
        if kept < self.rows / 2 { self.ids.shrink_to_fit() }
        self.rows = kept;
    }

    /// The ID buffer, row after row.
    /// The rows as one flat slice (`len() * width()` IDs).
    pub(crate) fn flat(&self) -> &[TermId] { &self.ids }
    pub(crate) fn into_flat(self) -> Vec<TermId> { self.ids }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn t(x: u64) -> TermId { TermId(x) }

    #[test]
    fn width_zero_rows_keep_their_multiplicity() {
        let mut a = IdTable::new(0);
        for _ in 0..3 { a.push(&[]) }
        assert_eq!((a.len(), a.width()), (3, 0));
        assert_eq!(a.iter().count(), 3);
        assert!(a.iter().all(<[TermId]>::is_empty));
        assert_eq!(a.iter_mut().count(), 3);
        assert!(a.clone().into_flat().is_empty());
        let mut b = a.clone();
        b.extend_from(&a);
        assert_eq!(b.len(), 6);
        let mut n = 0;
        b.retain(|_| { n += 1; n % 2 == 0 });
        assert_eq!(b.len(), 3);
        assert_eq!(b.clone().skip_take(1, 5).len(), 2);
        assert_eq!(IdTable::unit(0).len(), 1);
        assert!(IdTable::unit(0).is_unbound_unit());
        assert_eq!(IdTable::from_flat(0, 4, Vec::new()).iter().count(), 4);
    }

    #[test]
    fn reorder_permutes_and_keeps_the_listed_rows() {
        let table = |n: u64| { let mut a = IdTable::new(2); for i in 0..n { a.push(&[t(i), t(10 * i)]) } a };
        let firsts = |a: &IdTable| a.iter().map(|r| r[0].0).collect::<Vec<_>>();
        let mut a = table(6);
        a.reorder(vec![3, 0, 5, 1, 4, 2]);
        assert_eq!(firsts(&a), [3, 0, 5, 1, 4, 2]);
        assert_eq!(a.row(2), &[t(5), t(50)]);
        let mut b = table(6);
        b.reorder(vec![4, 1]);
        assert_eq!((b.len(), firsts(&b)), (2, vec![4, 1]));
        let mut z = IdTable::from_flat(0, 5, Vec::new());
        z.reorder(vec![2, 0, 1]);
        assert_eq!(z.len(), 3);
    }

    #[test]
    fn push_iter_retain_and_slices() {
        let mut a = IdTable::with_capacity(2, 4);
        assert!(a.is_empty());
        for i in 1..=4 { a.push(&[t(i), t(10 * i)]) }
        assert_eq!(a.len(), 4);
        assert_eq!(a.row(2), &[t(3), t(30)]);
        assert_eq!(a.iter().map(|r| r[0].0).collect::<Vec<_>>(), [1, 2, 3, 4]);
        a.row_mut(0)[1] = UNBOUND;
        assert_eq!(a.row(0), &[t(1), UNBOUND]);
        // retain_mut keeps order and the kept rows' edits.
        a.retain_mut(|r| { r[1] = t(r[0].0 + 100); r[0].0 % 2 == 0 });
        assert_eq!(a.clone().into_flat(), [t(2), t(102), t(4), t(104)]);
        for r in a.iter_mut() { r[0] = UNBOUND }
        assert_eq!(a.row(1), &[UNBOUND, t(104)]);
        let b = IdTable::from_flat(1, 5, (1..=5).map(t).collect());
        assert_eq!(b.clone().skip_take(1, 2).into_flat(), [t(2), t(3)]);
        assert_eq!(b.clone().skip_take(4, usize::MAX).into_flat(), [t(5)]);
        assert!(b.clone().skip_take(9, 1).is_empty());
        assert!(IdTable::unit(3).is_unbound_unit());
        assert!(!b.is_unbound_unit());
    }
}
