//! Compact group boundaries even when many coordinates are absent.
//! Every nonempty axis group corresponds to one start in slot order.
//! A complete set needs only a flag.
use super::{bits, invalid, Body, Image, Work};
use std::{io, ops::Range};

struct Set {
    len: usize,
    count: usize,
    bits: Option<bits::Bits>,
}
impl Set {
    fn full(len: usize) -> Self {
        Self {
            len,
            count: len,
            bits: None,
        }
    }
    fn new(len: usize, sorted: impl Iterator<Item = usize>) -> Self {
        let mut raw = bits::Builder::default();
        let mut prior = 0;
        let mut count = 0;
        for i in sorted {
            assert!(i < len && prior <= i);
            for _ in prior..i {
                raw.push(false);
            }
            raw.push(true);
            prior = i + 1;
            count += 1;
        }
        assert!(count > 0);
        for _ in prior..len {
            raw.push(false);
        }
        Self {
            len,
            count,
            bits: (count < len).then(|| raw.finish()),
        }
    }
    fn read(input: &mut Image<'_>, flagged: bool, len: usize, w: &mut Work) -> io::Result<Self> {
        if len == 0 {
            return Err(invalid());
        }
        if !flagged {
            return Ok(Self::full(len));
        }
        let bits = bits::Bits::read(input)?;
        bits.validate(len, w)?;
        let count = bits.before(len, w);
        if count == 0 || count >= len {
            return Err(invalid());
        }
        Ok(Self {
            len,
            count,
            bits: Some(bits),
        })
    }
    fn flag(&self) -> u8 {
        u8::from(self.bits.is_some())
    }
    fn register<'a>(&'a self, body: &mut Body<'a>) {
        if let Some(bits) = &self.bits {
            bits.register(body, true);
        }
    }
    fn cardinality(&self) -> usize {
        self.count
    }
    fn rank(&self, i: usize, w: &mut Work) -> usize {
        self.bits.as_ref().map_or(i, |b| b.before(i, w))
    }
    fn at(&self, r: usize, w: &mut Work) -> usize {
        if r == self.count {
            return self.len;
        }
        self.bits
            .as_ref()
            .map_or(r, |b| b.select(0, self.len, r + 1, w))
    }
    fn contains(&self, i: usize, w: &mut Work) -> bool {
        self.bits.as_ref().is_none_or(|b| b.get(i, w) != 0)
    }
}

pub(super) struct Directory {
    live: Set,
    starts: Set,
}
impl Directory {
    pub fn new(len: usize, slots: usize, mut group: impl FnMut(usize) -> usize) -> Self {
        let nonempty = (0..slots)
            .filter(|&i| i == 0 || group(i) != group(i - 1))
            .collect::<Vec<_>>();
        Self {
            live: Set::new(len, nonempty.iter().copied().map(group)),
            starts: Set::new(slots, nonempty.into_iter()),
        }
    }
    pub fn dense(groups: usize, n: usize, marks: Vec<u64>) -> io::Result<Self> {
        if groups == 0
            || groups > n
            || marks.len() != n.div_ceil(64)
            || marks[0] & 1 == 0
            || !n.is_multiple_of(64) && marks.last().unwrap() >> (n % 64) != 0
            || marks.iter().map(|x| x.count_ones() as usize).sum::<usize>() != groups
        {
            return Err(invalid());
        }
        let starts = Set {
            len: n,
            count: groups,
            bits: (groups < n).then(|| bits::Bits::index(marks)),
        };
        Ok(Self {
            live: Set::full(groups),
            starts,
        })
    }
    pub fn complete(&self) -> bool {
        self.live.flag() == 0
    }
    pub fn flags(&self) -> u8 {
        self.live.flag() + 2 * self.starts.flag()
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        self.live.register(body);
        self.starts.register(body);
    }
    pub fn read(
        input: &mut Image<'_>,
        flags: u8,
        len: usize,
        slots: usize,
        w: &mut Work,
    ) -> io::Result<Self> {
        let live = Set::read(input, flags & 1 != 0, len, w)?;
        let starts = Set::read(input, flags & 2 != 0, slots, w)?;
        if live.cardinality() != starts.cardinality() || !starts.contains(0, w) {
            return Err(invalid());
        }
        Ok(Self { live, starts })
    }
    pub fn starts(&self, slot: usize, w: &mut Work) -> bool {
        self.starts.contains(slot, w)
    }
    pub fn lower(&self, x: usize, w: &mut Work) -> usize {
        self.starts.at(self.live.rank(x, w), w)
    }
    pub fn require(
        &self,
        seen: &mut [usize],
        absent: usize,
        present: usize,
        w: &mut Work,
    ) -> io::Result<()> {
        for (i, state) in seen.iter_mut().enumerate() {
            if *state == absent {
                if !self.live.contains(i, w) {
                    return Err(invalid());
                }
                *state = present;
            }
        }
        Ok(())
    }
    pub fn slots(&self, x: usize, w: &mut Work) -> Range<usize> {
        if !self.live.contains(x, w) {
            return 0..0;
        }
        let i = self.live.rank(x, w);
        self.range(i, w)
    }
    fn range(&self, i: usize, w: &mut Work) -> Range<usize> {
        self.starts.at(i, w)..self.starts.at(i + 1, w)
    }
    pub fn coordinate(&self, slot: usize, w: &mut Work) -> usize {
        self.live.at(self.starts.rank(slot + 1, w) - 1, w)
    }
    /// A dense axis has no missing coordinates, so the ordinal of
    /// each boundary is its coordinate. Carry one pending group.
    pub fn runs(
        &self,
        w: &mut Work,
        mut emit: impl FnMut(usize, Range<usize>, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        if !self.complete() {
            return Err(invalid());
        }
        let n = self.starts.len;
        if self.starts.count == 1 {
            return emit(0, 0..n, w);
        }
        if let Some(bits) = &self.starts.bits {
            let (mut x, mut first) = (0, 0);
            bits.ones(w, |i, w| {
                if i > 0 {
                    emit(x, first..i, w)?;
                    x += 1;
                    first = i;
                }
                Ok(())
            })?;
            emit(x, first..n, w)
        } else {
            (0..n).try_for_each(|i| emit(i, i..i + 1, w))
        }
    }
    pub fn each(
        &self,
        w: &mut Work,
        mut check: impl FnMut(usize, Range<usize>, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        for i in 0..self.live.cardinality() {
            check(self.live.at(i, w), self.range(i, w), w)?;
        }
        Ok(())
    }
}
