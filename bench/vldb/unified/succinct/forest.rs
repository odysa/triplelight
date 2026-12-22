//! Signed progression programs over shared residual predicates.
//! Logical PS rank still composes with exactly the same B and Y.
//! Every program executes one arithmetic operation and at most one
//! atom probe. References never recurse, even with a long build forest.
use super::bits::{width, Bits, Span};
use super::Relation;
use crate::contract::Work;

mod build;
mod bulk;
mod cover;
mod image;
#[cfg(test)]
mod tests;
mod transpose;

const LIMIT: usize = 1024;
const SIGN: u32 = 1 << 31;

/// The fixed directory (16 + 24 * number of predicates) is independent
/// of the cover. The empty cover has no stored subject markers.
fn cost(subjects: usize, atoms: usize, incidences: usize) -> u128 {
    if atoms == 0 {
        return 0;
    }
    8 * atoms as u128
        + Bits::stream_bytes(subjects + incidences)
        + width(atoms) as u128 * Bits::stream_bytes(incidences)
}

#[derive(Clone, Copy)]
struct Core {
    first: u32,
    step: u32,
    count: u32,
    before: u32,
    subtract: bool,
}

impl Core {
    fn empty() -> Self {
        Self {
            first: 0,
            step: 1,
            count: 0,
            before: 0,
            subtract: false,
        }
    }

    fn offset(&self, s: usize) -> usize {
        s.saturating_sub(self.first as usize)
            .div_ceil(self.step as usize)
            .min(self.count as usize)
    }

    fn rank(&self, s: usize, residual: usize) -> usize {
        let rank = self.offset(s);
        if self.subtract {
            rank - residual
        } else {
            rank + residual
        }
    }

    fn value(&self, i: usize) -> usize {
        self.first as usize + self.step as usize * i
    }
}

/// Each fixed-width code uses two payload words and one navigation word.
/// Zero in the low 31 bits denotes a purely arithmetic support.
#[derive(Clone, Copy)]
struct Program([u64; 3]);

impl Program {
    fn new(base: u32, core: Core, symbol: u32) -> Self {
        let id = if core.subtract { symbol | SIGN } else { symbol };
        Self([
            (u64::from(base) << 32) | u64::from(core.before),
            (u64::from(core.first) << 32) | u64::from(core.count),
            (u64::from(core.step) << 32) | u64::from(id),
        ])
    }

    fn core(&self) -> Core {
        Core {
            before: self.0[0] as u32,
            first: (self.0[1] >> 32) as u32,
            count: self.0[1] as u32,
            step: (self.0[2] >> 32) as u32,
            subtract: self.0[2] as u32 & SIGN != 0,
        }
    }

    fn base(&self) -> usize {
        (self.0[0] >> 32) as usize
    }

    fn atom(&self) -> Option<usize> {
        ((self.0[2] as u32 & !SIGN) as usize).checked_sub(1)
    }
}

pub(super) struct Forest {
    programs: Vec<Program>,
    offsets: Vec<u64>,
    incidences: usize,
}

impl Forest {
    fn program(&self, p: usize, w: &mut Work) -> Program {
        w.read_bytes += 24;
        self.programs[p]
    }

    fn start(&self, p: usize, w: &mut Work) -> usize {
        w.read_bytes += 8;
        self.programs[p].base()
    }

    fn atom_start(&self, c: usize, w: &mut Work) -> usize {
        w.read_bytes += 8;
        self.offsets[c] as usize
    }

    fn atom_end(&self, c: usize, w: &mut Work) -> usize {
        if c + 1 == self.offsets.len() {
            self.incidences
        } else {
            self.atom_start(c + 1, w)
        }
    }

    pub(super) fn rows(&self, p: usize, m: usize, w: &mut Work) -> Span {
        self.start(p, w)..if p + 1 == self.programs.len() {
            m
        } else {
            self.start(p + 1, w)
        }
    }

    /// A zero is an atom occurrence. Ones mark *every* subject, including
    /// subjects with no residual incidences.
    fn atom_rank(index: &Relation, c: usize, base: usize, s: usize, w: &mut Work) -> usize {
        let cut = index.subjects.cut(s, w) - s;
        index.predicates.boundary(cut, c, w) - base
    }

    pub(super) fn cut(&self, index: &Relation, p: usize, s: usize, w: &mut Work) -> usize {
        let program = self.program(p, w);
        let rest = program.atom().map_or(0, |c| {
            Self::atom_rank(index, c, self.atom_start(c, w), s, w)
        });
        program.base() + program.core().rank(s, rest)
    }

    pub(super) fn range(&self, index: &Relation, p: usize, band: Span, w: &mut Work) -> Span {
        let program = self.program(p, w);
        let core = program.core();
        let mut left = 0;
        let mut right = 0;
        if let Some(c) = program.atom() {
            let start = self.atom_start(c, w);
            let begin = index.subjects.cut(band.start, w) - band.start;
            let end = index.subjects.cut(band.end, w) - band.end;
            let r = index.predicates.map(begin..end, c, w);
            left = r.start - start;
            right = r.end - start;
        }
        program.base() + core.rank(band.start, left)..program.base() + core.rank(band.end, right)
    }

    fn subject(&self, index: &Relation, program: Program, j: usize, w: &mut Work) -> usize {
        let core = program.core();
        if core.subtract {
            // The jth retained item has a progression ordinal in [j,j+h].
            // Find its index by counting holes up to each tentative item.
            let c = program.atom().unwrap();
            let start = self.atom_start(c, w);
            let holes = self.atom_end(c, w) - start;
            let (mut lo, mut hi) = (j, j + holes);
            while lo < hi {
                let mid = (lo + hi) / 2;
                let h = Self::atom_rank(index, c, start, core.value(mid) + 1, w);
                if mid < j + h {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
            }
            return core.value(lo);
        }
        // Positive cores occupy consecutive *positions* in the sorted
        // support. Hence selection takes zero or one inverse matrix walk.
        let before = core.before as usize;
        if j >= before && j - before < core.count as usize {
            return core.value(j - before);
        }
        let c = program.atom().unwrap();
        let local = if j < before {
            j
        } else {
            j - core.count as usize
        };
        let (_, g) = index.predicates.back(self.atom_start(c, w) + local, w);
        index.subjects.select(false, g, w) - g - 1
    }

    pub(super) fn select(&self, index: &Relation, p: usize, r: usize, w: &mut Work) -> usize {
        let program = self.program(p, w);
        self.subject(index, program, r - program.base(), w)
    }

    pub(super) fn label(&self, index: &Relation, r: usize, w: &mut Work) -> (usize, usize) {
        let p = self.programs.partition_point(|entry| {
            w.read_bytes += 8;
            entry.base() <= r
        }) - 1;
        (self.select(index, p, r, w), p)
    }
}

/// A certificate over the complete supports. Slices are absolute PS row
/// intervals containing every common subject in equal ordinal positions.
pub(super) enum Certificate {
    Equal,
    Disjoint,
    Slices([Span; 2]),
}

impl Forest {
    pub(super) fn certificate(
        &self,
        a: usize,
        b: usize,
        arithmetic: bool,
        w: &mut Work,
    ) -> Option<Certificate> {
        let x = self.program(a, w);
        let y = self.program(b, w);
        if x.0[0] as u32 == y.0[0] as u32 && x.0[1..] == y.0[1..] {
            return Some(Certificate::Equal);
        }
        if !arithmetic {
            return None;
        }
        let l = x.core();
        let r = y.core();
        if x.atom().is_some() && !l.subtract || y.atom().is_some() && !r.subtract {
            return None;
        }
        // Only pure or subtractive supports are subsets of their envelope.
        let first = l.first.max(r.first) as usize;
        let last = l
            .value(l.count as usize - 1)
            .min(r.value(r.count as usize - 1));
        if first > last
            || !l
                .first
                .abs_diff(r.first)
                .is_multiple_of(build::gcd(l.step, r.step))
        {
            return Some(Certificate::Disjoint);
        }
        if l.step != r.step || l.subtract || r.subtract {
            return None;
        }
        let n = (last - first) / l.step as usize + 1;
        let start =
            |p: Program, core: Core| p.base() + (first - core.first as usize) / core.step as usize;
        let (a, b) = (start(x, l), start(y, r));
        Some(Certificate::Slices([a..a + n, b..b + n]))
    }
}
