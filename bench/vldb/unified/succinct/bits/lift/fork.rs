//! Logical packet masks used by the compressed binary relation.
//! Their only coordinate system is the local stable order of one path.
use super::{deposit, low, Bits, Mask, Matrix, Span, Work};

impl Mask {
    pub(in super::super::super) fn all(n: usize, w: &mut Work) -> Self {
        Self::new(n, true, w)
    }

    pub(in super::super::super) fn packets(
        starts: &Bits,
        labels: &Matrix,
        active: Span,
        code: usize,
        limit: usize,
        w: &mut Work,
    ) -> Option<Self> {
        let edges = starts.expand(active.clone(), w);
        if edges.len() > limit {
            return None;
        }
        let selected = labels.lift(edges.clone(), code, None, w);
        Some(starts.owners(edges, active.len(), selected, w))
    }

    pub(in super::super::super) fn parent(
        self,
        plane: &Bits,
        rows: Span,
        one: bool,
        w: &mut Work,
    ) -> Self {
        if self.n == rows.len() {
            self
        } else {
            plane.invert_mask(rows, one, &self, w)
        }
    }

    pub(in super::super::super) fn common(&self, other: &Self) -> u64 {
        debug_assert_eq!(self.n, other.n);
        self.words
            .iter()
            .zip(&other.words)
            .map(|(a, b)| (a & b).count_ones() as u64)
            .sum()
    }

    /// Merge only the positions represented by both children. Parent order
    /// is never materialized. Each child consumes exactly its own popcount.
    pub(in super::super::super) fn meet(
        &self,
        other: &Self,
        l: &Bits,
        r: &Bits,
        rows: Span,
        w: &mut Work,
    ) -> u64 {
        let mut pos = [0usize; 2];
        let mut sum = 0;
        for start in rows.clone().step_by(64) {
            let width = (rows.end - start).min(64);
            let a = l.slice(start, width, w);
            let b = r.slice(start, width, w);
            let counts = [a.count_ones() as usize, b.count_ones() as usize];
            if a & b != 0 {
                let x = self.at(pos[0]) & low(counts[0]);
                let y = other.at(pos[1]) & low(counts[1]);
                sum += u64::from(meet_word(a, b, x, y));
            }
            pos[0] += counts[0];
            pos[1] += counts[1];
        }
        debug_assert_eq!(pos, [self.n, other.n]);
        sum
    }
}

#[inline]
fn meet_word(l: u64, r: u64, x: u64, y: u64) -> u32 {
    if x == 0 || y == 0 {
        return 0;
    }
    if l == r {
        return (x & y).count_ones();
    }
    let mut forks = l & r;
    if forks.count_ones() <= 3 {
        let mut hits = 0;
        while forks != 0 {
            let lower = forks.isolate_lowest_one() - 1;
            let a = x >> (l & lower).count_ones();
            let b = y >> (r & lower).count_ones();
            hits += (a & b & 1) as u32;
            forks &= forks - 1;
        }
        return hits;
    }
    (deposit(x, l) & deposit(y, r)).count_ones()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn merged_popcount_matches_ordered_parent_expansion() {
        let mut seed = 0x90c3_741a_6f51_57c9u64;
        let mut random = || {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            seed
        };
        for n in 0..4096 {
            let mask = low(n % 65);
            let l = random() & mask;
            let r = (!l | (random() & low(n / 65))) & mask;
            let x = random() & low(l.count_ones() as usize);
            let y = random() & low(r.count_ones() as usize);
            let mut hits = 0;
            let mut x0 = x;
            let mut y0 = y;
            for i in 0..64 {
                let a = (l >> i) & 1;
                let b = (r >> i) & 1;
                hits += (a & b & x0 & y0) as u32;
                x0 >>= a;
                y0 >>= b;
            }
            assert_eq!(meet_word(l, r, x, y), hits);
        }
    }
}
