//! A stage refines every parent class into equally sized children.
//! Each decision bit follows the original subject order inside a parent.
//! Bounds of every child are structural, including the incomplete right tail.
use crate::{Input, Out, Plane, Result, check};
pub struct Stage {
    parent: usize,
    width: usize,
    levels: Vec<Plane>,
}
impl Stage {
    pub fn emit(out: &mut Out, parent: usize, width: usize, mut labels: Vec<u32>) -> Result<()> {
        let n = labels.len();
        check(width > 0 && parent > width && parent % width == 0 && n % parent == 0)?;
        let e = parent / width;
        let depth = e.next_power_of_two().ilog2() as usize;
        let sorted = |v: &[u32]| v.iter().enumerate().all(|(i, &k)| k as usize == i / width);
        out.number(width);
        if sorted(&labels) {
            out.number(0);
            return Ok(());
        }
        out.number(depth);
        let mut dest = vec![0u32; n];
        let mut words = vec![0u64; n.div_ceil(64)];
        for h in (1..=depth).rev() {
            let w = width << h;
            words.fill(0);
            for group in (0..n).step_by(parent) {
                for s in (group..group + parent).step_by(w) {
                    let end = (s + w).min(group + parent);
                    let mid = (s + w / 2).min(end);
                    let (mut a, mut b) = (s, mid);
                    for i in s..end {
                        let label = labels[i];
                        if (label as usize) * width < mid {
                            check(a < mid)?;
                            dest[a] = label;
                            a += 1
                        } else {
                            check(b < end)?;
                            dest[b] = label;
                            b += 1;
                            words[i >> 6] |= 1u64 << (i & 63)
                        }
                    }
                    check(a == mid && b == end)?;
                }
            }
            Plane::emit(out, n, &words);
            std::mem::swap(&mut labels, &mut dest)
        }
        check(sorted(&labels))
    }
    pub fn read(input: &mut Input<'_>, n: usize, parent: usize) -> Result<Self> {
        let width = input.number()?;
        check(width > 0 && parent > width && parent % width == 0 && n % parent == 0)?;
        let depth = input.number()?;
        check(depth == 0 || depth == (parent / width).next_power_of_two().ilog2() as usize)?;
        let mut levels = Vec::with_capacity(depth);
        for h in (1..=depth).rev() {
            let w = width << h;
            let p = Plane::read(input, n)?;
            check(p.len() == n)?;
            let mut prior = 0;
            for group in (0..n).step_by(parent) {
                for s in (group..group + parent).step_by(w) {
                    let end = (s + w).min(group + parent);
                    let past = p.prefix(end);
                    check(past - prior == end.saturating_sub(s + w / 2))?;
                    prior = past
                }
            }
            levels.push(p);
        }
        Ok(Self {
            parent,
            width,
            levels,
        })
    }
    pub fn width(&self) -> usize {
        self.width
    }
    pub fn planes(&self) -> usize {
        self.levels.len()
    }
    pub fn heap(&self) -> usize {
        self.levels.capacity() * size_of::<Plane>()
            + self.levels.iter().map(Plane::size).sum::<usize>()
    }
    #[inline]
    fn span(&self, cursor: usize, h: usize) -> (usize, usize, usize) {
        let w = self.width << h;
        let origin = (cursor / self.parent) * self.parent;
        let start = origin + ((cursor - origin) / w) * w;
        let end = (start + w).min(origin + self.parent);
        (start, (start + w / 2).min(end), end)
    }
    pub fn forward(&self, mut x: usize) -> usize {
        for (j, p) in self.levels.iter().enumerate() {
            let (start, mid, _) = self.span(x, self.levels.len() - j);
            let r = p.prefix(x) - p.prefix(start);
            x = if p.bit(x) { mid + r } else { x - r }
        }
        x
    }
    pub fn reverse(&self, mut x: usize) -> usize {
        for (j, p) in self.levels.iter().rev().enumerate() {
            let (start, mid, end) = self.span(x, j + 1);
            let r = p.prefix(start);
            let one = x >= mid;
            let q = if one { x - mid + r } else { x - r };
            x = p.seek(q, one, start, end);
        }
        x
    }
    /// Translate a half-open prefix boundary restricted to a specific child.
    /// This needs ranks alone, never a search over individual matches.
    pub fn prefix(&self, child: usize, mut boundary: usize) -> usize {
        for (j, p) in self.levels.iter().enumerate() {
            let (start, mid, end) = self.span(child, self.levels.len() - j);
            let here = boundary.clamp(start, end);
            let r = p.prefix(here) - p.prefix(start);
            boundary = if child >= mid { mid + r } else { here - r }
        }
        let s = child / self.width * self.width;
        boundary.clamp(s, s + self.width)
    }
}
