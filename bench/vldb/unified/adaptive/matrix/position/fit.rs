//! Test a circular shift of the two ordered occurrence partitions.
//! A partial row, a repeated object in a full row, or two adjacent
//! singleton rows leave at most two candidate shifts per direction.
//! Validate each by testing all observed edges for arc intersection.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Offset {
    pub(super) turn: usize,
    pub(super) reversed: bool,
}

impl Offset {
    /// A subject occurrence i maps to t+i or t-1-i modulo n.
    fn through(i: usize, j: usize, n: usize, reversed: bool) -> Self {
        let turn = if reversed {
            (j + 1 + i) % n
        } else {
            (j + n - i) % n
        };
        Self { turn, reversed }
    }

    pub(super) fn start(self, side: usize, lo: usize, hi: usize, n: usize) -> usize {
        if self.reversed {
            (self.turn + n - hi) % n
        } else if side == 0 {
            (self.turn + lo) % n
        } else {
            (lo + n - self.turn) % n
        }
    }

    fn covers(self, pairs: &[[u32; 2]], ends: &[Vec<usize>; 2]) -> bool {
        let n = pairs.len();
        let [a, b] = ends;
        pairs.iter().all(|&[i, j]| {
            let (i, j) = (i as usize, j as usize);
            let left = self.start(0, a[i], a[i + 1], n);
            let right = left + a[i + 1] - a[i];
            (left < b[j + 1] && b[j] < right) || n + b[j] < right
        })
    }

    pub(super) fn find(pairs: &[[u32; 2]], ends: &[Vec<usize>; 2]) -> Option<Self> {
        let [a, b] = ends;
        let n = pairs.len();
        let cols = b.len() - 1;
        debug_assert!(a.len() > 2 && cols > 1);
        // Every interior step of a subject must cross an object boundary.
        if a.len() - 1 + cols < n {
            return None;
        }
        let degree = |s: &[usize]| s[1] - s[0];
        let mut candidates = [None; 4];
        if let Some(slice) = a.windows(2).find(|s| degree(s) > 1 && degree(s) < cols) {
            // The requested columns must form a proper circular interval.
            let row = &pairs[slice[0]..slice[1]];
            let mut breaks = (0..row.len()).filter(|&i| {
                let j = row[i][1] as usize;
                (j + 1) % cols != row[(i + 1) % row.len()][1] as usize
            });
            let gap = breaks.next()?;
            if breaks.next().is_some() {
                return None;
            }
            let up = row[(gap + 1) % row.len()][1] as usize;
            let down = row[gap][1] as usize;
            candidates[0] = Some(Self::through(slice[0], b[up + 1] - 1, n, false));
            candidates[1] = Some(Self::through(slice[0], b[down], n, true));
        } else if let Some(s) = a.windows(2).find(|s| degree(s) == cols) {
            // A repeated object can be met only at one end of a full row.
            let block = b.windows(2).find(|o| degree(o) > 1)?;
            for (start, reverse) in [(0, false), (2, true)] {
                candidates[start] = Some(Self::through(
                    s[0],
                    if reverse { block[0] } else { block[1] - 1 },
                    n,
                    reverse,
                ));
                candidates[start + 1] = Some(Self::through(
                    s[1] - 1,
                    if reverse { block[1] - 1 } else { block[0] },
                    n,
                    reverse,
                ));
            }
        } else {
            let at = pairs.windows(2).position(|w| w[0][1] != w[1][1])? + 1;
            let next = pairs[at][1] as usize;
            candidates[0] = Some(Self::through(at, b[next], n, false));
            candidates[1] = Some(Self::through(at, b[next + 1] - 1, n, true));
        }
        candidates
            .into_iter()
            .flatten()
            .filter(|c| c.covers(pairs, ends))
            .min_by_key(|c| (c.turn != 0, c.reversed, c.turn))
    }
}
