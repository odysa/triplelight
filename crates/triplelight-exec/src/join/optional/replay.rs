//! A Cartesian prefix often repeats the same sequence of bindings
//! seen by an OPTIONAL group. Reuse the earlier result range only after
//! comparing every slot of the right BGP, including hidden variables.
use super::{ExpansionBudget, MemoryBudget, Reservation, Row};

pub(super) struct Runs<'a> {
    columns: Vec<usize>,
    groups: Vec<(usize, bool)>,
    _space: Option<Reservation<'a>>,
}

impl<'a> Runs<'a> {
    pub(super) fn detect(
        rows: &[Row],
        columns: Vec<usize>,
        budget: Option<&'a MemoryBudget>,
        check: impl Fn(),
    ) -> Option<Self> {
        // A wrong period costs a comparison, never a wrong answer.
        // Keep the ring of output offsets below 1 MiB and a small
        // fraction of the query's remaining working memory.
        let bytes = size_of::<(usize, bool)>() as u64;
        let room = budget.map_or(1 << 20, |b| (b.available() / 128).min(1 << 20));
        let limit = (rows.len() / 2).min((room / bytes) as usize);
        let stride = (1..=limit).find(|&i| {
            if i.is_multiple_of(4096) { check() }
            columns.iter().all(|&v| rows[i][v] == rows[0][v])
        })?;
        let space = budget.map(|b| b.try_charge(bytes * stride as u64)).transpose().ok()?;
        Some(Self { columns, groups: vec![(0, false); stride], _space: space })
    }

    /// Before consuming the input row, check the row one stride ahead.
    /// Store just its start offset. Its end is the next group's start
    /// or the current output length for stride one.
    pub(super) fn advance(
        &mut self,
        i: usize,
        row: Row,
        input: &[Row],
        out: &mut Vec<Row>,
        budget: &mut ExpansionBudget<'_>,
        check: impl Fn(),
    ) -> Option<Row> {
        let stride = self.groups.len();
        let slot = i % stride;
        let reuse = input.get(i + stride)
            .is_some_and(|next| self.columns.iter().all(|&v| next[v] == row[v]));
        let (previous, matched) = std::mem::replace(&mut self.groups[slot], (out.len(), reuse));
        if !matched { return Some(row) }
        let end = self.groups[(slot + 1) % stride].0;
        let n = end - previous;
        // A miss is one unchanged row, so each group is nonempty.
        budget.extra(out, n - 1);
        out.push(row);
        let start = out.len() - 1;
        for j in 0..n {
            if j != 0 {
                if j.is_multiple_of(4096) { check() }
                out.push(out[start].clone());
            }
            for &col in &self.columns {
                out[start + j][col] = out[previous + j][col];
            }
        }
        None
    }
}
