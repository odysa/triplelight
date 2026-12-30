//! Fill Elias-Fano fields by streaming block-number contributions.
//! A record's exact bit positions follow only from d and q. No posting
//! positions or full n-by-q or g-by-q count matrix are constructed.
use crate::{Spec, bytes, ensure, fill, reserve, width, word};
use std::io::{self, Write};

pub(super) struct Counts {
    hot: [usize; 3],
    records: Vec<Cursor>,
    data: Vec<u64>,
    bits: usize,
    cuts: usize,
}
struct Cursor {
    offset: u32,
    degree: u32,
    seen: u32,
    last: u16,
    low: u8,
    sparse: bool,
}
const _: () = assert!(size_of::<Cursor>() == 16);

#[inline]
pub(super) fn insert(words: &mut [u64], bit: usize, width: usize, x: usize) {
    debug_assert!(width <= 32 && x >> width == 0);
    if width == 0 {
        return;
    }
    let i = bit / 64;
    let k = bit % 64;
    words[i] |= (x as u64) << k;
    if k + width > 64 {
        words[i + 1] |= (x as u64) >> (64 - k);
    }
}

impl Cursor {
    #[inline]
    fn put(&self, data: &mut [u64], size: usize, index: usize, value: usize) {
        let pos = self.offset as usize;
        let w = self.low as usize;
        insert(data, pos + index * w, w, value & ((1 << w) - 1));
        let high = pos + size * w + index + (value >> w);
        data[high / 64] |= 1u64 << (high % 64);
    }
    #[inline]
    fn add(&mut self, data: &mut [u64], cuts: usize, j: usize, k: usize) {
        debug_assert!(
            self.last as usize <= j && j <= cuts && self.seen as usize + k <= self.degree as usize
        );
        let seen = self.seen as usize;
        if self.sparse {
            for i in seen..seen + k {
                self.put(data, self.degree as usize, i, j);
            }
        } else if self.last as usize != j {
            for i in self.last as usize..j {
                self.put(data, cuts, i, seen);
            }
        }
        self.last = j as u16;
        self.seen += k as u32;
    }
}

impl Counts {
    pub(super) fn new(spec: Spec, ends: Vec<u32>) -> io::Result<Self> {
        let cuts = spec.q - 1;
        let mut top = [(usize::MAX, usize::MAX); 3];
        let mut records = reserve(spec.g)?;
        let mut bits = 0;
        let mut start = 0;
        for (x, &end) in ends.iter().enumerate() {
            ensure(start < end, "empty posting")?;
            let d = (end - start) as usize;
            let key = (usize::MAX - d, x);
            if top[2] > key {
                top[2] = key;
                top.sort_unstable();
            }
            let m = d.min(cuts);
            let big = d.max(cuts);
            let low = big.checked_div(m).map_or(0, |v| width(v) - 1);
            let offset = bits;
            if m > 0 {
                bits += m * (1 + low) + (big >> low);
            }
            ensure(bits <= 8 * spec.hist_max, "histogram budget")?;
            records.push(Cursor {
                offset: offset as u32,
                degree: d as u32,
                seen: 0,
                last: 0,
                low: low as u8,
                sparse: d <= cuts,
            });
            start = end;
        }
        drop(ends);
        ensure(
            top.iter().map(|&(d, _)| usize::MAX - d).sum::<usize>() == spec.hot,
            "hot degree mismatch",
        )?;
        let mut hot = top.map(|(_, x)| x);
        hot.sort_unstable();
        Ok(Self {
            records,
            bits,
            cuts,
            hot,
            data: fill(bytes(bits) / 8, 0u64)?,
        })
    }
    pub(super) fn bits(&self) -> usize {
        self.bits
    }
    pub(super) fn hot(&self) -> [usize; 3] {
        self.hot
    }
    #[inline]
    pub(super) fn add(&mut self, x: usize, j: usize, k: usize) {
        self.records[x].add(&mut self.data, self.cuts, j, k);
    }
    pub(super) fn finish(mut self, s: Spec, out: &mut impl Write) -> io::Result<()> {
        for r in &mut self.records {
            ensure(r.seen == r.degree, "residual count mismatch")?;
            r.add(&mut self.data, self.cuts, self.cuts, 0);
        }
        for x in self.data {
            word(out, x)?;
        }
        for i in (s.r..s.g).step_by(s.r) {
            word(out, self.records[i].offset as u64)?;
        }
        Ok(())
    }
}
