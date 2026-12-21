//! Bottleneck dynamic programming over row/column completion prefixes.
use super::{Budget, Failure, Replay, Work};

pub struct Planning {
    pub word: String,
    pub peak: usize,
    pub workspace: usize,
}

impl Replay {
    /// Solve using the charged profile of a completed execution. The
    /// separate workspace bill does not include that input or its search.
    pub fn optimize(&self, limit: usize, w: &mut Work) -> Result<Planning, Failure> {
        let mut budget = Budget::paged(limit)?;
        let answer = self.solve(&mut budget);
        let workspace = budget.finish(w);
        let (word, peak) = answer?;
        Ok(Planning {
            word,
            peak,
            workspace,
        })
    }

    fn solve(&self, budget: &mut Budget) -> Result<(String, usize), Failure> {
        let [m, n] = self.product.stats.classes;
        let count = (m + 1).checked_mul(n + 1).ok_or(Failure::Overflow)?;
        let mut paid = budget.blank(count, self.history)?;
        let mut rows = budget.blank(m, 0u128)?;
        let mut cols = budget.blank(n, 0u128)?;
        let mut best = budget.blank(n, 0u128)?;
        let mut path = budget.blank(m * n, b'R')?;
        let mut word = budget.preallocate(m + n - 2)?;
        for i in 1..m {
            rows[i] = rows[i - 1] + self.cells[i * n - 1].released[0] as u128;
        }
        for j in 1..n {
            cols[j] = cols[j - 1] + self.cells[(m - 1) * n + j - 1].released[1] as u128;
        }
        budget.overwrite(m + n - 2);
        // paid[i,j] is fixed storage plus all acquisitions in the first
        // i rows or first j columns, before giving any credit for drops.
        for i in (0..m).rev() {
            for j in (0..n).rev() {
                let t = i * n + j;
                let [a, b] = self.cells[t].cost;
                let prev = if j > 0 { self.cells[t - 1].cost[0] } else { 0 };
                let above = if i > 0 { self.cells[t - n].cost[1] } else { 0 };
                let gain = (a - prev) as u128 + (b - above) as u128;
                let p = i * (n + 1) + j;
                paid[p] = paid[p + 1] + paid[p + n + 1] - paid[p + n + 2] - gain;
                let released = rows[i] + cols[j];
                let row = if i + 1 < m {
                    best[j].max(paid[p + n + 1] - released)
                } else {
                    u128::MAX
                };
                let col = if j + 1 < n {
                    best[j + 1].max(paid[p + 1] - released)
                } else {
                    u128::MAX
                };
                best[j] = if i + 1 == m && j + 1 == n {
                    self.history - released
                } else {
                    row.min(col)
                };
                path[t] = if row <= col { b'R' } else { b'C' };
                budget.overwrite(3);
            }
        }
        debug_assert_eq!(paid[0], self.fixed as u128);
        let (mut i, mut j) = (0, 0);
        while i + 1 < m || j + 1 < n {
            let axis = path[i * n + j];
            budget.push(&mut word, axis)?;
            if axis == b'R' {
                i += 1;
            } else {
                j += 1;
            }
        }
        let peak = usize::try_from(best[0]).map_err(|_| Failure::Overflow)?;
        Ok((String::from_utf8(word).unwrap(), peak))
    }
}
