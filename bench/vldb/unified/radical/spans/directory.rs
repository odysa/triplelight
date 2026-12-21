//! Translate between a logical identifier and a group of consecutive
//! equal-width intervals. The interval itself lives in the span catalog.
use super::super::packed::{invalid, Column, Image};
use crate::contract::Work;
use std::{io, ops::Range};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpanIndex {
    /// Predecessor on the encoded logical boundaries.
    Search,
    /// Rank on marked group starts plus the same boundaries.
    Rank,
}

#[derive(PartialEq)]
struct Rank {
    words: Column,
    prior: Column,
}

impl Rank {
    fn build(boundaries: &[u64]) -> Self {
        let n = *boundaries.last().unwrap() as usize;
        let mut words = vec![0u64; n.div_ceil(64)];
        for &start in &boundaries[..boundaries.len() - 1] {
            let i = start as usize;
            words[i / 64] |= 1 << (i % 64);
        }
        let mut count = 0u64;
        let prior: Vec<_> = words
            .iter()
            .map(|&word| {
                let before = count;
                count += u64::from(word.count_ones());
                before
            })
            .collect();
        Self {
            words: Column::new(&words),
            prior: Column::new(&prior),
        }
    }

    fn find(&self, id: usize, w: &mut Work) -> usize {
        let word = self.words.get(id / 64, w);
        let mask = u64::MAX >> (63 - id % 64);
        self.prior.get(id / 64, w) as usize + (word & mask).count_ones() as usize - 1
    }
}

pub(super) struct Directory {
    limits: Column,
    rank: Option<Rank>,
}

impl Directory {
    pub fn build(boundaries: &[u64], method: SpanIndex) -> Self {
        Self {
            limits: Column::increasing(boundaries),
            rank: (method == SpanIndex::Rank).then(|| Rank::build(boundaries)),
        }
    }

    pub fn method(&self) -> SpanIndex {
        if self.rank.is_some() {
            SpanIndex::Rank
        } else {
            SpanIndex::Search
        }
    }

    pub fn read(code: u8, input: &mut Image<'_>) -> io::Result<Option<Self>> {
        if code == b'0' {
            return Ok(None);
        }
        if !matches!(code, b'1' | b'2') {
            return Err(invalid());
        }
        let limits = Column::read(input)?;
        let rank = if code == b'2' {
            Some(Rank {
                words: Column::read(input)?,
                prior: Column::read(input)?,
            })
        } else {
            None
        };
        Ok(Some(Self { limits, rank }))
    }

    pub fn columns(&self) -> impl Iterator<Item = &Column> {
        std::iter::once(&self.limits).chain(self.rank.iter().flat_map(|r| [&r.words, &r.prior]))
    }

    pub fn validate(&self, groups: usize, heads: usize) -> io::Result<()> {
        if groups == 0
            || groups >= heads
            || self.limits.len().checked_sub(1) != Some(groups)
            || self.limits.bytes() == 0
        {
            return Err(invalid());
        }
        // A nontrivial folding has a positive final boundary residual.
        // Multiple rank words cannot be constant at the same time as
        // their prefix populations, since marker zero is always set.
        if let Some(index) = &self.rank {
            let blocks = heads.div_ceil(64);
            if index.words.len() != blocks
                || index.prior.len() != blocks
                || (blocks > 1 && index.words.bytes() == 0 && index.prior.bytes() == 0)
            {
                return Err(invalid());
            }
        }
        let mut w = Work::default();
        let limits: Vec<_> = (0..=groups).map(|i| self.limits.at(i, &mut w)).collect();
        if limits[0] != 0
            || limits[groups] != heads as u64
            || !limits.windows(2).all(|p| p[0] < p[1])
            || self.limits != Column::increasing(&limits)
            || self
                .rank
                .as_ref()
                .is_some_and(|r| *r != Rank::build(&limits))
        {
            return Err(invalid());
        }
        Ok(())
    }

    pub fn ids(&self, group: usize, w: &mut Work) -> Range<usize> {
        self.limits.at(group, w) as usize..self.limits.at(group + 1, w) as usize
    }

    pub fn find(&self, id: usize, w: &mut Work) -> usize {
        if let Some(rank) = &self.rank {
            return rank.find(id, w);
        }
        let mut lo = 0;
        let mut hi = self.limits.len() - 1;
        while lo + 1 < hi {
            let mid = lo + (hi - lo) / 2;
            if self.limits.at(mid, w) as usize <= id {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        lo
    }
}
