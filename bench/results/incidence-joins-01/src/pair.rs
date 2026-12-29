//! The index owns every identifier. Each answer block denotes a product of two lists.
use super::{Result, ensure, incidence::Side, index::Image, invalid};
use std::{cmp::Ordering, ops::Range};

#[derive(Clone, Copy)]
pub enum Shape {
    Star,
    Reverse,
    Path,
}
impl Shape {
    pub fn parse(s: &str) -> Result<Self> {
        match s {
            "out_star" => Ok(Self::Star),
            "in_star" => Ok(Self::Reverse),
            "path" => Ok(Self::Path),
            _ => Err(invalid("unknown pair shape")),
        }
    }
    fn roles(self) -> [bool; 2] {
        match self {
            Self::Star => [false, false],
            Self::Reverse => [true, true],
            Self::Path => [true, false],
        }
    }
}

#[derive(Clone, Copy)]
struct Run {
    a: u32,
    b: u32,
    n: u32,
}
impl Run {
    fn positions(self) -> Range<usize> {
        self.a as usize..self.b as usize
    }
}

#[derive(Clone, Copy)]
struct Posting<'a> {
    keys: &'a Side,
    values: &'a Side,
}
impl<'a> Posting<'a> {
    fn next(self, at: usize, jump: bool) -> usize {
        if !jump {
            return self.keys.next_key(at);
        }
        match self.keys.key(at).checked_add(1) {
            Some(bound) => self.keys.skip_to(at + 1, bound),
            None => self.keys.len(),
        }
    }
    fn measure(self, at: usize, end: usize) -> Run {
        // The lists named by one run are disjoint. Ordered singletons
        // contribute one output per slot without decoding the label.
        let n = if self.values.singleton_order() {
            end - at
        } else {
            (at..end)
                .map(|r| self.values.group(self.keys.label(r) as usize).len())
                .sum()
        };
        Run {
            a: at as u32,
            b: end as u32,
            n: n as u32,
        }
    }
    fn get(self, r: Run, n: usize) -> u64 {
        debug_assert!(n < r.n as usize);
        if r.b - r.a == 1 {
            let label = self.keys.label(r.a as usize);
            let start = self.values.group(label as usize).start;
            self.values.member(start + n)
        } else {
            debug_assert!(self.values.singleton_order());
            self.values.key(self.keys.label(r.a as usize + n) as usize)
        }
    }
    fn temporary(self, r: Run) -> usize {
        if r.b - r.a == 1 || self.values.singleton_order() {
            0
        } else {
            r.n as usize
        }
    }
    fn sorted(self, r: Run) -> List<'a> {
        if r.b - r.a == 1 || self.values.singleton_order() {
            return List::Virtual(self, r);
        }
        // Disjoint but interleaved lists. Space depends only on the
        // neighbors of this center, never their cross product.
        let mut v = Vec::with_capacity(r.n as usize);
        for slot in r.positions() {
            for i in self.values.group(self.keys.label(slot) as usize) {
                v.push(self.values.member(i));
            }
        }
        v.sort_unstable();
        List::Merged(v)
    }
}

enum List<'a> {
    Virtual(Posting<'a>, Run),
    Merged(Vec<u64>),
}
impl List<'_> {
    fn get(&self, i: usize) -> u64 {
        match self {
            Self::Virtual(p, r) => p.get(*r, i),
            Self::Merged(v) => v[i],
        }
    }
    fn scratch(&self) -> usize {
        match self {
            Self::Virtual(..) => 0,
            Self::Merged(v) => v.capacity() * 8,
        }
    }
}

#[derive(Clone, Copy)]
struct Block {
    term: u64,
    runs: [Run; 2],
    end: u64,
}
impl Block {
    fn size(self) -> u64 {
        self.runs[0].n as u64 * self.runs[1].n as u64
    }
}

#[derive(Default, Debug)]
pub struct Statistics {
    pub answer: u64,
    pub centers: usize,
    pub steps: usize,
    pub covered: usize,
    pub largest: u64,
}
pub struct Question<'a> {
    limits: super::Limits,
    sides: Option<[Posting<'a>; 2]>,
    same: bool,
}
impl<'a> Question<'a> {
    pub fn new(img: &'a Image, shape: Shape, ps: [u64; 2]) -> Self {
        let roles = shape.roles();
        let posting = |i: usize| {
            img.lookup(ps[i]).map(|p| Posting {
                keys: p.side(roles[i]),
                values: p.side(!roles[i]),
            })
        };
        Self {
            limits: img.limits,
            sides: posting(0).zip(posting(1)).map(|(a, b)| [a, b]),
            same: roles[0] == roles[1] && ps[0] == ps[1],
        }
    }
    fn walk(&self, jump: bool, mut visit: impl FnMut(Block)) -> Statistics {
        let mut stats = Statistics::default();
        let Some([l, r]) = self.sides else {
            return stats;
        };
        let (mut i, mut j) = (0, 0);
        while i < l.keys.len() && j < r.keys.len() {
            let a = l.keys.key(i);
            let b = if self.same { a } else { r.keys.key(j) };
            stats.steps += 1;
            match a.cmp(&b) {
                Ordering::Less => {
                    i = if jump {
                        l.keys.skip_to(i + 1, b)
                    } else {
                        l.next(i, false)
                    }
                }
                Ordering::Greater => {
                    j = if jump {
                        r.keys.skip_to(j + 1, a)
                    } else {
                        r.next(j, false)
                    }
                }
                Ordering::Equal => {
                    let ii = l.next(i, jump);
                    let jj = if self.same { ii } else { r.next(j, jump) };
                    let x = l.measure(i, ii);
                    let y = if self.same { x } else { r.measure(j, jj) };
                    // Repeated predicates may use a triple twice.
                    // The answer fits below (2^32)^2.
                    let n = x.n as u64 * y.n as u64;
                    stats.centers += 1;
                    stats.answer += n;
                    stats.largest = stats.largest.max(n);
                    stats.covered += ii - i + jj - j;
                    visit(Block {
                        term: a,
                        runs: [x, y],
                        end: stats.answer,
                    });
                    i = ii;
                    j = jj;
                }
            }
        }
        stats
    }
    pub fn count(&self, jump: bool) -> Statistics {
        self.walk(jump, |_| ())
    }
    pub fn view(&self) -> Result<View<'a>> {
        let mut blocks = Vec::new();
        let stats = self.walk(true, |b| {
            if blocks.len() < self.limits.cells {
                blocks.push(b)
            }
        });
        self.limits.check(stats.centers)?;
        Ok(View {
            sides: self.sides,
            same: self.same,
            blocks,
            stats,
            limits: self.limits,
        })
    }
}
pub struct View<'a> {
    limits: super::Limits,
    sides: Option<[Posting<'a>; 2]>,
    same: bool,
    blocks: Vec<Block>,
    stats: Statistics,
}

impl View<'_> {
    pub fn stats(&self) -> &Statistics {
        &self.stats
    }
    pub fn allocated(&self) -> usize {
        self.blocks.capacity() * size_of::<Block>() + size_of::<Self>()
    }
    pub fn used(&self) -> usize {
        self.blocks.len() * size_of::<Block>()
    }
    fn lists(
        &self,
        b: Block,
        mut f: impl FnMut(&List<'_>, &List<'_>) -> Result<()>,
    ) -> Result<usize> {
        let [l, r] = self
            .sides
            .ok_or_else(|| invalid("missing paired postings"))?;
        self.limits
            .check(l.temporary(b.runs[0]) + if self.same { 0 } else { r.temporary(b.runs[1]) })?;
        let a = l.sorted(b.runs[0]);
        let other = (!self.same).then(|| r.sorted(b.runs[1]));
        f(&a, other.as_ref().unwrap_or(&a))?;
        Ok(a.scratch() + other.as_ref().map_or(0, List::scratch))
    }
    pub fn certificate(&self, mut sink: impl FnMut(u64) -> Result<()>) -> Result<usize> {
        let mut peak = 0;
        for &b in &self.blocks {
            for n in [b.term, b.runs[0].n as u64, b.runs[1].n as u64, 0] {
                sink(n)?
            }
            peak = peak.max(self.lists(b, |l, r| {
                for (s, run) in [l, r].into_iter().zip(b.runs) {
                    for i in 0..run.n {
                        sink(s.get(i as usize))?
                    }
                }
                Ok(())
            })?);
        }
        Ok(peak)
    }
    pub fn page(
        &self,
        offset: u64,
        limit: u64,
        mut sink: impl FnMut([u64; 3]) -> Result<()>,
    ) -> Result<(u64, usize)> {
        let mut i = self.blocks.partition_point(|b| b.end <= offset);
        let high = self.stats.answer.min(offset.saturating_add(limit));
        let mut at = offset;
        let mut peak = 0;
        while at < high {
            let b = self.blocks[i];
            let low = b.end - b.size();
            let to = b.end.min(high);
            let width = b.runs[1].n as u64;
            peak = peak.max(self.lists(b, |l, r| {
                while at < to {
                    let rank = at - low;
                    sink([
                        l.get((rank / width) as usize),
                        b.term,
                        r.get((rank % width) as usize),
                    ])?;
                    at += 1;
                }
                Ok(())
            })?);
            i += 1;
        }
        ensure(at == offset.max(high), "incomplete page")?;
        Ok((at - offset, peak))
    }
}
