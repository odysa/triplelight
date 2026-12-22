//! A prefix of binary-relation wavelet levels. Nonempty projected
//! PS rows stay ordered. A row present on both sides of a split
//! contributes one fork. At a chosen cut, the remaining low digits
//! use the ordinary wavelet matrix over the surviving row packets.
use super::super::bits::Span;
use super::terminal::{Book, Clip, Tail};
use super::{malformed, width, Bands, Bits, Decoder, Encoder, Head, Matrix, StreamKind, Work};
use std::io;
mod carry;
mod compile;
mod flow;
mod join;
mod monotone;
pub(in super::super) use join::Pull;
pub(in super::super) use monotone::{Monotone, MonotoneWork};
mod query;
mod report;
mod restore;
mod ternary;
mod window;
pub(super) use report::Remainder;
use ternary::Ternary;
pub(super) use window::{Packet, Walk};
#[cfg(test)]
mod tests;

pub(super) struct Tree {
    rows: usize,
    edges: usize,
    suffix: usize,
    levels: Vec<Level>,
    clip: Option<Box<Tail>>,
}

enum Level {
    Both(usize),
    Choice(Bits),
    Branch(Bits, Bits),
    Ternary(Box<Ternary>),
}

impl Level {
    fn cut(&self, i: usize, right: bool, w: &mut Work) -> usize {
        match self {
            Self::Ternary(t) => t.cut(i, right, w),
            Self::Both(n) => i + if right { *n } else { 0 },
            Self::Choice(bits) => {
                let r = bits.rank(i, w);
                if right {
                    bits.len() - bits.ones() + r
                } else {
                    i - r
                }
            }
            Self::Branch(l, r) => {
                if right {
                    l.ones() + r.rank(i, w)
                } else {
                    l.rank(i, w)
                }
            }
        }
    }

    fn child(&self, span: &Span, right: bool, w: &mut Work) -> Span {
        self.cut(span.start, right, w)..self.cut(span.end, right, w)
    }

    fn parent(&self, slot: usize, w: &mut Work) -> usize {
        match self {
            Self::Ternary(t) => t.parent(slot, w),
            Self::Both(n) => {
                if slot >= *n {
                    slot - n
                } else {
                    slot
                }
            }
            Self::Choice(bits) => {
                let left = bits.len() - bits.ones();
                if slot >= left {
                    bits.select(true, slot - left, w)
                } else {
                    bits.select(false, slot, w)
                }
            }
            Self::Branch(l, r) => {
                if slot >= l.ones() {
                    r.select(true, slot - l.ones(), w)
                } else {
                    l.select(true, slot, w)
                }
            }
        }
    }

    fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        match self {
            Self::Ternary(t) => t.encode(out),
            Self::Both(_) => out.header(&[0]),
            Self::Choice(r) => {
                out.header(&[1])?;
                r.encode(out)
            }
            Self::Branch(l, r) => {
                out.header(&[2])?;
                l.encode(out)?;
                r.encode(out)
            }
        }
    }

    fn decode(input: &mut Decoder, count: usize) -> io::Result<(Self, usize)> {
        match input.word()? {
            0 => Ok((
                Self::Both(count),
                count.checked_mul(2).ok_or_else(malformed)?,
            )),
            1 => Ok((Self::Choice(Bits::decode(input, count)?), count)),
            2 => {
                let l = Bits::decode(input, count)?;
                let r = Bits::decode(input, count)?;
                if l.ones() + r.ones() - l.common(&r, &mut Work::default()) as usize != count {
                    return Err(malformed());
                }
                let live = l.ones() + r.ones();
                Ok((Self::Branch(l, r), live))
            }
            tag @ 3..=7 => Ternary::decode(input, count, tag),
            _ => Err(malformed()),
        }
    }
}

impl Tree {
    pub(super) fn composed(&self) -> bool {
        self.clip.is_some()
    }
    pub(super) fn edges(&self) -> usize {
        self.edges
    }
    pub(super) fn rows(&self) -> usize {
        self.rows
    }
}

impl Bands {
    fn compose(mut tree: Tree, body: Self) -> Self {
        let Head::Clipped(tail) = body.head else {
            unreachable!()
        };
        tree.clip = Some(tail);
        Self::forked(tree, body.starts, body.labels)
    }

    fn forked(tree: Tree, starts: Bits, labels: Matrix) -> Self {
        Self {
            starts,
            labels,
            head: Head::Forks(Box::new(tree)),
            shift: 0,
            child: None,
            excess: None,
            navigation: Default::default(),
        }
    }

    pub(super) fn tree(&self) -> Option<&Tree> {
        match &self.head {
            Head::Forks(tree) => Some(tree),
            _ => None,
        }
    }

    pub(super) fn branch(&self) -> Option<Projection<'_>> {
        self.tree().map(|tree| Projection {
            tree,
            packets: &self.starts,
            suffix: &self.labels,
        })
    }

    pub(in super::super) fn is_forked(&self) -> bool {
        self.tree().is_some()
    }

    pub(in super::super) fn is_singleton(&self) -> bool {
        self.starts.len() == 0 && self.tree().is_some_and(Tree::composed)
    }

    pub(super) fn encode_tree(&self, out: &mut Encoder) -> io::Result<()> {
        let tree = self.tree().unwrap();
        out.header(&[tree.levels.len() as u64])?;
        for level in &tree.levels {
            level.encode(out)?;
        }
        if let Some(clipped) = self.branch().unwrap().clip() {
            return clipped.encode(out);
        }
        if tree.suffix > 0 {
            self.starts.encode(out)?;
            self.labels.encode(out)?;
        }
        Ok(())
    }

    pub(in super::super) fn decode_tree(
        input: &mut Decoder,
        n: usize,
        m: usize,
        objects: usize,
        kind: StreamKind,
    ) -> io::Result<Self> {
        let singleton = kind == StreamKind::Singleton;
        let depth = input.number()?;
        let bits = width(objects);
        if n == 0 || (!singleton && depth == 0) || depth > bits || bits >= usize::BITS as usize {
            return Err(malformed());
        }
        let mut count = m;
        let mut levels = Vec::with_capacity(depth);
        for _ in 0..depth {
            let (level, live) = Level::decode(input, count)?;
            if live > n {
                return Err(malformed());
            }
            levels.push(level);
            count = live;
        }
        let suffix = bits - depth;
        let tree = Tree {
            rows: m,
            edges: n,
            suffix,
            levels,
            clip: None,
        };
        if matches!(kind, StreamKind::Composed | StreamKind::Singleton) {
            let local = Book::open(objects, 0)
                .and_then(|b| b.local(suffix))
                .ok_or_else(malformed)?;
            let sigma = if depth == 0 {
                objects
            } else {
                local.capacity()
            };
            let body = Self::decode_clip(input, n, count, sigma, singleton)?;
            let result = Self::compose(tree, body);
            let domain = sigma << depth;
            // All but the last coarse bucket are full label blocks. A
            // truncated final bucket cannot contain labels outside O.
            if !result.leaves(
                0..m,
                &(objects..domain),
                &mut Work::default(),
                &mut |_, _, _| false,
            ) {
                return Err(malformed());
            }
            return Ok(result);
        }
        if suffix == 0 {
            if count != n {
                return Err(malformed());
            }
            return Ok(Self::forked(
                tree,
                Bits::starts(0, std::iter::empty()),
                Matrix::new(vec![], 1, false),
            ));
        }
        let starts = Bits::decode(input, n)?;
        if !starts.valid_starts(count) {
            return Err(malformed());
        }
        let labels = Matrix::decode(input, n, 1 << suffix, false)?;
        Ok(Self::forked(tree, starts, labels))
    }
}

pub(super) struct Projection<'a> {
    tree: &'a Tree,
    packets: &'a Bits,
    suffix: &'a Matrix,
}

impl<'a> Projection<'a> {
    fn axis(&self) -> super::object::Axis<'_> {
        use super::object::Axis;
        if self.packets.len() == 0 {
            Axis::Logical(self.tree.edges)
        } else {
            Axis::Physical(self.packets)
        }
    }

    fn clip(&self) -> Option<Clip<'a>> {
        self.tree
            .clip
            .as_deref()
            .map(|tail| Clip::new(self.packets, self.suffix, tail))
    }

    fn unit(&self) -> usize {
        self.clip()
            .map_or(1 << self.tree.suffix, |clip| clip.capacity())
    }
}
