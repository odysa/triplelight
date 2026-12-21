//! Two fixed objects of the same predicate meet in their last common
//! projected rows. A shared prefix need never be lifted to PS. At the
//! split, only forks can witness the pair.
use super::super::super::bits::Mask;
use super::{Bands, Level, Projection, Span, Work};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in super::super::super) enum Pull {
    Full,
    Local,
    Merge,
    Plan,
}

// Each live mask holds at most 1 MiB of bits and one guard word.
const LIMIT: usize = 1 << 23;

#[derive(Clone, Copy)]
struct Needle {
    code: usize,
    count: usize,
}

impl Needle {
    fn right(self, shift: usize) -> bool {
        self.code >> shift & 1 != 0
    }
}

impl Bands {
    pub(in super::super::super) fn fork_count(
        &self,
        mode: Pull,
        rows: Span,
        objects: [usize; 2],
        counts: [usize; 2],
        w: &mut Work,
    ) -> Option<u64> {
        if let Some(split) = self.detached() {
            return split.fork_count(mode, rows, objects, counts, w);
        }
        let mut needles = [0, 1].map(|i| Needle {
            code: objects[i],
            count: counts[i],
        });
        if objects[0] > objects[1] {
            needles.swap(0, 1);
        }
        self.branch()?.count(mode, rows, needles, LIMIT, w)
    }
}

impl Projection<'_> {
    fn count(
        &self,
        mode: Pull,
        mut rows: Span,
        [a, b]: [Needle; 2],
        limit: usize,
        w: &mut Work,
    ) -> Option<u64> {
        let levels = &self.tree.levels;
        let bits = levels.len() + self.tree.suffix;
        let small = a.count.min(b.count);
        let full = a.count.max(b.count);
        debug_assert!(a.code < b.code && small > 0 && full <= rows.len());
        if full == rows.len() {
            return Some(small as u64);
        }

        let mut depth = 0;
        if mode != Pull::Full {
            for level in levels {
                let shift = bits - 1 - depth;
                let right = a.right(shift);
                if right != b.right(shift) {
                    break;
                }
                rows = level.child(&rows, right, w);
                if full == rows.len() {
                    return Some(small as u64);
                }
                depth += 1;
            }
        }
        if mode == Pull::Full || depth == levels.len() {
            if !mode.accept(rows.len(), small, limit) {
                return None;
            }
            let left = self.mask(depth, rows.clone(), a, limit, w)?;
            let right = self.mask(depth, rows, b, limit, w)?;
            return Some(left.common(&right));
        }

        // At the first differing bit, the smaller code chooses L.
        let split = &levels[depth];
        let left = split.child(&rows, false, w);
        let right = split.child(&rows, true, w);
        let forks = left.len() + right.len() - rows.len();
        if forks == 0 || (a.count == left.len() && b.count == right.len()) {
            return Some(forks as u64);
        }
        if !mode.accept(rows.len(), small, limit) {
            return None;
        }

        if mode == Pull::Local {
            let x = self.mask(depth, rows.clone(), a, limit, w)?;
            let y = self.mask(depth, rows, b, limit, w)?;
            return Some(x.common(&y));
        }
        let x = self.mask(depth + 1, left, a, limit, w)?;
        let y = self.mask(depth + 1, right, b, limit, w)?;
        match split {
            Level::Choice(_) => unreachable!("a one-child level contains no forks"),
            Level::Both(_) => Some(x.common(&y)),
            Level::Branch(l, r) => Some(x.meet(&y, rows, w, |at, n, w| {
                [l.slice(at, n, w), r.slice(at, n, w)]
            })),
            Level::Ternary(t) => Some(x.meet(&y, rows, w, |at, n, w| t.words(at, n, w))),
        }
    }

    fn mask(
        &self,
        depth: usize,
        rows: Span,
        target: Needle,
        limit: usize,
        w: &mut Work,
    ) -> Option<Mask> {
        debug_assert!(target.count <= rows.len() && rows.len() <= limit);
        if rows.len() == target.count {
            return Some(Mask::all(rows.len(), w));
        }
        let levels = &self.tree.levels;
        let Some(level) = levels.get(depth) else {
            debug_assert!(self.tree.suffix > 0);
            return Mask::packets(self.packets, self.suffix, rows, target.code, limit, w);
        };
        let right = target.right(levels.len() + self.tree.suffix - depth - 1);
        let child = level.child(&rows, right, w);
        let hits = self.mask(depth + 1, child, target, limit, w)?;
        Some(match level {
            Level::Ternary(t) => hits.pull(rows, w, |at, n, w| t.words(at, n, w)[right as usize]),
            Level::Both(_) => hits,
            Level::Choice(bits) => hits.parent(bits, rows, right, w),
            Level::Branch(l, r) => hits.parent(if right { r } else { l }, rows, true, w),
        })
    }
}

impl Pull {
    fn accept(self, rows: usize, small: usize, limit: usize) -> bool {
        rows <= limit && (self != Self::Plan || (small >= 8 && rows <= small.saturating_mul(512)))
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::Orientation;
    use super::*;

    fn relation(n: usize, objects: usize, axis: Orientation) -> (Bands, Vec<Vec<usize>>) {
        let mut data = vec![];
        let mut positions = vec![];
        let mut oracle = vec![vec![]; objects];
        for i in 0..n {
            positions.push(data.len());
            for (o, rows) in oracle.iter_mut().enumerate() {
                if o == i % objects || i % 53 == 0 || (i * 23 + o * 19) % 41 <= i % 15 {
                    data.push(o);
                    rows.push(i);
                }
            }
        }
        (Bands::forks(data, positions, objects, axis), oracle)
    }

    #[test]
    fn pair_counts_match_sets_at_every_cut_and_unaligned_interval() {
        for policy in (1..=6).map(Orientation::BranchDepth).chain([
            Orientation::Binary,
            Orientation::Ternary(Some(2)),
            Orientation::Ternary(Some(6)),
        ]) {
            let (bands, oracle) = relation(261, 37, policy);
            for rows in [0..261, 13..77, 63..128, 79..210, 128..259] {
                for (i, left) in oracle.iter().enumerate() {
                    for (j, right) in oracle.iter().enumerate().skip(i + 1) {
                        let counts =
                            [left, right].map(|v| v.iter().filter(|k| rows.contains(*k)).count());
                        if counts.contains(&0) {
                            continue;
                        }
                        let n = left
                            .iter()
                            .filter(|k| rows.contains(*k) && right.contains(k))
                            .count();
                        for mode in [Pull::Full, Pull::Local, Pull::Merge, Pull::Plan] {
                            let mut w = Work::default();
                            let result = bands.fork_count(
                                mode,
                                rows.clone(),
                                [j, i],
                                [counts[1], counts[0]],
                                &mut w,
                            );
                            if mode != Pull::Plan || result.is_some() {
                                assert_eq!(result, Some(n as u64));
                            }
                            assert_eq!((w.decoded, w.sorted), (0, 0));
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn limit_is_checked_on_active_rows_and_expanded_suffix() {
        let (bands, oracle) = relation(261, 37, Orientation::BranchDepth(1));
        let projection = bands.branch().unwrap();
        let pair = [1, 2].map(|code| Needle {
            code,
            count: oracle[code].len(),
        });
        for limit in [0, 1, 260, 261] {
            let mut w = Work::default();
            assert_eq!(
                projection.count(Pull::Full, 0..261, pair, limit, &mut w),
                None
            );
            assert_eq!(w.buffered, 0);
        }
        assert!(projection
            .count(Pull::Full, 0..261, pair, LIMIT, &mut Work::default())
            .is_some());
    }

    #[test]
    fn first_fork_and_common_prefix_coverage_certificates_allocate_nothing() {
        let mut data = vec![];
        let mut positions = vec![];
        for i in 0..1024 {
            positions.push(data.len());
            if i < 901 {
                data.push(0usize);
            }
            if i >= 847 {
                data.push(2);
            }
        }
        let b = Bands::forks(data, positions, 4, Orientation::Branch);
        let mut w = Work::default();
        assert_eq!(
            b.fork_count(Pull::Merge, 0..1024, [0, 2], [901, 177], &mut w),
            Some(54)
        );
        assert_eq!(w.buffered, 0);
        let b = Bands::forks(
            vec![0usize, 1, 1, 2, 3],
            vec![0, 2, 3, 4],
            4,
            Orientation::Branch,
        );
        assert_eq!(
            b.fork_count(Pull::Local, 0..4, [0, 1], [1, 2], &mut w),
            Some(1)
        );
        assert_eq!(
            b.fork_count(Pull::Local, 0..4, [0, 2], [1, 1], &mut w),
            Some(0)
        );
        assert_eq!(w.buffered, 0);
    }
}
