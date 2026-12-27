//! Canonical 64-bit selector dictionary. One checkpoint per 256 bits.
//! Untrusted payloads cannot supply rank or select results.
use crate::{Input, Out, Result, check};
use std::collections::{HashMap, HashSet};

#[derive(Debug)]
pub struct Plane {
    len: usize,
    pop: usize,
    words: Vec<u64>,
    codes: Vec<u8>,
    sums: Vec<u32>,
    width: usize,
    guides: Vec<u16>,
}
fn choice(n: usize, u: usize) -> usize {
    let w = if u <= 256 {
        1
    } else if u <= 65536 {
        2
    } else {
        return 0;
    };
    if u * 8 + w * n < 8 * n { w } else { 0 }
}
impl Plane {
    pub fn emit(out: &mut Out, len: usize, words: &[u64]) {
        let mut codes = HashMap::new();
        let mut keys = Vec::new();
        for &x in words {
            if codes.len() > 65536 {
                break;
            }
            codes.entry(x).or_insert_with(|| {
                let c = keys.len();
                keys.push(x);
                c
            });
        }
        let w = choice(words.len(), keys.len());
        out.number(len);
        out.number(w);
        let body = if w == 0 { words } else { &keys };
        out.number(body.len());
        for &v in body {
            out.long(v)
        }
        if w != 0 {
            for x in words {
                out.0.extend_from_slice(&codes[x].to_le_bytes()[..w]);
            }
        }
    }
    pub fn read(input: &mut Input<'_>, limit: usize) -> Result<Self> {
        let len = input.number()?;
        let width = input.number()?;
        let count = input.number()?;
        check((1..=limit).contains(&len) && width <= 2)?;
        let n = len.div_ceil(64);
        check(
            count > 0
                && count <= n
                && if width == 0 {
                    count == n
                } else {
                    choice(n, count) == width
                },
        )?;
        let raw = input.take(8 * count)?;
        let words: Vec<_> = raw
            .chunks_exact(8)
            .map(|s| u64::from_le_bytes(s.try_into().unwrap()))
            .collect();
        let mut seen = HashSet::new();
        for &word in &words {
            let fresh = seen.insert(word);
            if width > 0 {
                check(fresh)?
            }
            if seen.len() > 65536 {
                break;
            }
        }
        check(width != 0 || choice(n, seen.len()) == 0)?;
        let codes = input.take(width * n)?.to_vec();
        let mut p = Self {
            len,
            pop: 0,
            guides: Vec::new(),
            words,
            codes,
            sums: Vec::with_capacity(n.div_ceil(4)),
            width,
        };
        let mut used = 0;
        for k in 0..n {
            if k % 4 == 0 {
                p.sums.push(p.pop as u32)
            }
            let slot = p.slot(k);
            if width != 0 {
                check(slot <= used && slot < count)?;
                used += usize::from(slot == used)
            }
            let word = p.words[slot];
            if k == n - 1 && len % 64 != 0 {
                check(word >> (len % 64) == 0)?
            }
            p.pop += word.count_ones() as usize;
        }
        check(width == 0 || used == count)?;
        Ok(p)
    }
    pub fn size(&self) -> usize {
        self.words.capacity() * 8
            + self.codes.capacity()
            + self.sums.capacity() * 4
            + self.guides.capacity() * 2
    }
    pub fn len(&self) -> usize {
        self.len
    }
    pub fn ones(&self) -> usize {
        self.pop
    }
    #[inline]
    fn slot(&self, k: usize) -> usize {
        match self.width {
            0 => k,
            1 => self.codes[k] as usize,
            _ => self.codes[k * 2] as usize + (self.codes[k * 2 + 1] as usize) * 256,
        }
    }
    #[inline]
    fn word(&self, k: usize) -> u64 {
        self.words[self.slot(k)]
    }
    #[inline]
    pub fn bit(&self, j: usize) -> bool {
        self.word(j >> 6) >> (j & 63) & 1 != 0
    }
    #[inline]
    pub fn prefix(&self, j: usize) -> usize {
        if j == self.len {
            return self.pop;
        }
        let mut rank = self.sums[j >> 8] as usize;
        for k in ((j >> 8) << 2)..(j >> 6) {
            rank += self.word(k).count_ones() as usize
        }
        if j & 63 != 0 {
            rank += (self.word(j >> 6) & ((1u64 << (j & 63)) - 1)).count_ones() as usize
        }
        rank
    }
    pub fn guide_cost(&self) -> usize {
        2 * (self.pop.div_ceil(256) + (self.len - self.pop).div_ceil(256))
    }
    pub fn guide(&mut self) {
        assert!(self.guides.is_empty());
        self.guides.reserve_exact(self.guide_cost() / 2);
        for one in [false, true] {
            let population = if one { self.pop } else { self.len - self.pop };
            let mut i = 0;
            for q in (0..population).step_by(256) {
                while i + 1 < self.sums.len() && self.key(i + 1, one) <= q {
                    i += 1
                }
                self.guides.push(u16::try_from(i).unwrap())
            }
        }
    }
    #[inline]
    fn key(&self, k: usize, one: bool) -> usize {
        let r = self.sums[k] as usize;
        if one { r } else { 256 * k - r }
    }
    pub fn select(&self, q: usize, one: bool) -> usize {
        self.seek(q, one, 0, self.len)
    }
    pub fn seek(&self, q: usize, one: bool, start: usize, end: usize) -> usize {
        let key = |i| self.key(i, one);
        let mut lo = start >> 8;
        let mut hi = (end - 1) >> 8;
        if !self.guides.is_empty() {
            let zeros = (self.len - self.pop).div_ceil(256);
            let table = if one {
                &self.guides[zeros..]
            } else {
                &self.guides[..zeros]
            };
            let slot = q >> 8;
            lo = lo.max(table[slot] as usize);
            if let Some(&next) = table.get(slot + 1) {
                hi = hi.min(next as usize)
            }
            debug_assert!(lo <= hi)
        }
        while lo < hi {
            let m = (lo + hi + 1) >> 1;
            if key(m) <= q { lo = m } else { hi = m - 1 }
        }
        let mut r = q - key(lo);
        for j in 4 * lo..(4 * lo + 4).min(end.div_ceil(64)) {
            let word = if one { self.word(j) } else { !self.word(j) };
            let k = word.count_ones() as usize;
            if r < k {
                return 64 * j + nth(word, r);
            }
            r -= k
        }
        unreachable!("checked node cardinality")
    }
}
#[inline]
fn nth(mut word: u64, mut r: usize) -> usize {
    let mut i = 0;
    for shift in [32, 16, 8] {
        let c = (word & ((1u64 << shift) - 1)).count_ones() as usize;
        if r >= c {
            r -= c;
            i += shift;
            word >>= shift
        }
    }
    for _ in 0..r {
        word &= word - 1
    }
    i + word.trailing_zeros() as usize
}
