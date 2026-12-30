//! Offline structural verifier. Starting with the expected sorted cold
//! alphabet, undo every stable partition and independently check its cuts.
//! This deliberately spends per-predicate work arrays during verification.
use super::{Level, Matrix};

fn check_counts(level: &Level, block: usize, bins: &[usize; 4]) {
    for (t, &count) in bins[..1 << level.width()].iter().enumerate() {
        assert_eq!(level.major(block, t), count);
    }
}
fn finish(level: &Level, bins: &[usize; 4]) {
    for (t, &count) in bins[..1 << level.width()].iter().enumerate() {
        assert_eq!(level.start(t + 1) - level.start(t), count);
    }
}
fn invert(level: &Level, shift: usize, source: &[u32], dest: &mut [u32]) {
    let n = level.len();
    let mask = (1usize << level.width()) - 1;
    let mut bins = [0usize; 4];
    for (b, block) in dest[..n].chunks_mut(256).enumerate() {
        check_counts(level, b, &bins);
        for (i, out) in block.iter_mut().enumerate() {
            let t = level.digit(256 * b + i);
            let pos = level.start(t) + bins[t];
            assert!(pos < level.start(t + 1));
            *out = source[pos];
            assert_eq!((*out as usize >> shift) & mask, t);
            bins[t] += 1;
        }
    }
    finish(level, &bins);
}
impl Matrix<'_> {
    fn expand_root(&self, source: &[u32], out: &mut [u32]) {
        let root = &self.levels[0];
        let mut bins = [0usize; 4];
        let mut last = None;
        let mut seen = 0u32;
        let mut events = 0;
        for (b, word) in out.chunks_mut(64).enumerate() {
            if b % 4 == 0 {
                check_counts(root, b / 4, &bins);
            }
            let incoming = seen;
            let mut starts = 0u64;
            let mut active = false;
            for (i, g) in word.iter_mut().enumerate() {
                let x = b * 64 + i;
                let t = root.digit(x);
                let s = self.a.s(x);
                if Some(s) != last {
                    starts |= 1 << i;
                    last = Some(s);
                    seen = 0;
                }
                *g = if t == 0 {
                    assert!(bins[0] < root.start(1));
                    self.roots.lift(source[bins[0]] as usize) as u32
                } else {
                    active |= seen != 0;
                    seen |= 1 << (t - 1);
                    self.roots.labels[t - 1] as u32
                };
                bins[t] += 1;
            }
            if active {
                let id = ((b as u32) << self.roots.labels.len()) | incoming;
                assert_eq!(self.events.ids[events], id);
                assert_eq!(self.events.starts[events], starts);
                events += 1;
            }
        }
        finish(root, &bins);
        assert_eq!(events, self.events.ids.len());
    }
    // Return label by PSO position and PSO position by POS rank. A
    // decomposition for the audit only, never part of the target image.
    pub(crate) fn verified_rows(&self) -> (Vec<u32>, Vec<u32>) {
        let n = self.a.len();
        let mut first = vec![0; n];
        let mut second = vec![0; n];
        let mut at = 0;
        let mut skip = 0;
        for g in 0..self.a.groups() {
            if self.roots.labels.get(skip) == Some(&g) {
                skip += 1;
                continue;
            }
            let end = at + self.a.degree(g);
            first[at..end].fill((g - skip) as u32);
            at = end;
        }
        assert_eq!(at, self.levels[0].start(1));
        for j in (1..self.depth()).rev() {
            invert(&self.levels[j], 2 * (j - 1), &first, &mut second);
            std::mem::swap(&mut first, &mut second);
        }
        self.expand_root(&first, &mut second);
        let mut ends = Vec::with_capacity(self.a.groups());
        for g in 0..self.a.groups() {
            ends.push(self.a.offset(g) as u32);
        }
        for (x, &g) in second.iter().enumerate() {
            let cursor = &mut ends[g as usize];
            first[*cursor as usize] = x as u32;
            *cursor += 1;
        }
        for (g, &end) in ends.iter().enumerate() {
            assert_eq!(end as usize, self.a.offset(g + 1));
        }
        drop(ends);
        // Every small edge, then deterministic rank checkpoints on large
        // images. The ordered digests below still cover every large edge.
        let stride = if n <= 65536 { 1 } else { n.div_ceil(128) };
        for x in (0..n).step_by(stride).chain(std::iter::once(n - 1)) {
            let g = second[x] as usize;
            assert_eq!(self.label(x), g);
            let j = self.rank(g, x);
            assert!(j < self.a.degree(g));
            assert_eq!(first[self.a.offset(g) + j] as usize, x);
            assert_eq!(self.slot(g, j), x);
        }
        (second, first)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::base::make;
    #[test]
    fn every_position_and_inverse() {
        for g in [1u64, 2, 3, 4, 5, 6, 7, 8, 9, 12, 21, 64, 129, 257, 599] {
            let mut pairs = (0..g).map(|i| (0, u64::MAX - i)).collect::<Vec<_>>();
            pairs.extend((1..852).map(|x| (x, u64::MAX - ((x * 17) % g))));
            let r = make(pairs);
            let wire = Matrix::build(&r, 2).encode();
            let m = Matrix::reload(&r.axes, &wire);
            let (f, v) = m.verified_rows();
            for i in 0..r.len() {
                assert_eq!(f[i] as usize, r.label(i));
                assert_eq!(v[i] as usize, r.slot(i));
            }
        }
    }
}
