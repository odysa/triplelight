//! Exact local alphabetic parsing. The score depends only on intersections
//! of contiguous input windows, never on the output encoding or elapsed time.
use crate::contract::Triple;
use std::cmp::Reverse;

pub(super) const LIMIT: usize = 32;

#[derive(Clone, Copy, Default)]
struct Cell {
    common: usize,
    savings: usize,
    heads: usize,
    coverage: usize,
    split: usize,
}

pub(super) struct Partition {
    base: usize,
    n: usize,
    cells: Vec<Cell>,
}

impl Partition {
    /// Bounds refer directly to input rows. Track where each maximal
    /// consecutive run of a label began using only the previous subject.
    pub fn compute(rows: &[Triple], bounds: &[usize], base: usize) -> Option<Self> {
        let n = bounds.len() - 1;
        let mut cells = vec![Cell::default(); n * n];
        let mut previous: Vec<([u64; 2], usize)> = Vec::new();
        let mut current = Vec::new();
        for j in 0..n {
            let mut before = previous.iter().peekable();
            for &[_, p, o] in &rows[bounds[j]..bounds[j + 1]] {
                let key = [p, o];
                if current.last().is_some_and(|&(k, _)| k == key) {
                    continue;
                }
                while before.peek().is_some_and(|pair| pair.0 < key) {
                    before.next();
                }
                let begin = before
                    .peek()
                    .filter(|pair| pair.0 == key)
                    .map_or(j, |pair| pair.1);
                cells[begin * n + j].common += 1;
                current.push((key, begin));
            }
            std::mem::swap(&mut previous, &mut current);
            current.clear();
            // The number of labels whose run started at or before i
            // is exactly the number in common on [i,j].
            for i in 1..=j {
                cells[i * n + j].common += cells[(i - 1) * n + j].common;
            }
        }
        let all = cells[n - 1].common;
        if (1..n).all(|i| cells[(i - 1) * n + i].common == all) {
            return None; // Every internal interval has the same common set.
        }
        for len in 2..=n {
            for i in 0..=n - len {
                let j = i + len - 1;
                let common = cells[i * n + j].common;
                let split = (i + 1..=j)
                    .map(|k| {
                        let left = cells[i * n + k - 1];
                        let right = cells[k * n + j];
                        let l = usize::from(left.common > common);
                        let r = usize::from(right.common > common);
                        let savings = common + left.savings + right.savings;
                        let heads = left.heads + right.heads + l + r;
                        let coverage =
                            left.coverage + right.coverage + l * (k - i) + r * (j + 1 - k);
                        // Deterministic ties favor a shallow left/right split.
                        (
                            Reverse(savings),
                            heads,
                            coverage,
                            (2 * k).abs_diff(i + j + 1),
                            k,
                        )
                    })
                    .min()
                    .unwrap();
                let (Reverse(savings), heads, coverage, _, split) = split;
                cells[i * n + j] = Cell {
                    common,
                    savings,
                    heads,
                    coverage,
                    split,
                };
            }
        }
        Some(Self { base, n, cells })
    }

    pub fn split(&self, from: usize, end: usize) -> usize {
        self.base + self.cells[(from - self.base) * self.n + (end - 1 - self.base)].split
    }
}
