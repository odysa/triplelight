//! Unchanged compressed PSO and POS frames from the independent control.
//! Only one decoded frame per direction survives in the loaded fallback.
use crate::{Input, KEY, MAX, Result, WORD, check};
use std::cell::RefCell;
const PAGE: usize = 256;
struct Cache {
    tag: usize,
    values: [u64; PAGE],
}
impl Cache {
    fn empty() -> Self {
        Self {
            tag: usize::MAX,
            values: [0; PAGE],
        }
    }
}
struct Stream {
    n: usize,
    raw: Vec<u8>,
    cache: RefCell<Cache>,
}
fn flip(v: u64) -> u64 {
    ((v & KEY) << WORD) | (v >> WORD)
}
fn frame_head(raw: &[u8], i: usize) -> (u64, usize, usize) {
    let start = 16 + 16 * i;
    let a = &raw[start..start + 16];
    (
        u64::from_le_bytes(a[..8].try_into().unwrap()),
        u32::from_le_bytes(a[8..12].try_into().unwrap()) as usize,
        u32::from_le_bytes(a[12..16].try_into().unwrap()) as usize,
    )
}
fn fill(raw: &[u8], i: usize, n: usize, cache: &mut Cache) -> Result<()> {
    if cache.tag == i {
        return Ok(());
    }
    let m = (n - i * PAGE).min(PAGE);
    let (base, off, k) = frame_head(raw, i);
    let mut temp = [0u8; 8 * PAGE];
    check(
        k > 0
            && off <= raw.len()
            && k <= raw.len() - off
            && codec133::page(&raw[off..off + k], &mut temp[..8 * m]),
    )?;
    let mut v = base;
    for j in 0..m {
        let mut h = 0;
        for lane in 0..8 {
            h |= u64::from(temp[lane * m + j]) << (8 * lane)
        }
        check((h == 0) == (j == 0))?;
        v = v.checked_add(h).ok_or("sum overflow")?;
        check(v < 1 << (2 * WORD))?;
        cache.values[j] = v
    }
    cache.tag = i;
    Ok(())
}
impl Stream {
    fn read(raw: &[u8], n: usize) -> Result<Self> {
        check((1..=MAX).contains(&n))?;
        let mut b = Input(raw);
        check(
            b.take(4)? == b"Q124" && b.number()? == n && b.number()? == PAGE && b.number()? == 0,
        )?;
        let count = n.div_ceil(PAGE);
        let mut at = 16 + 16 * count;
        check(at <= raw.len())?;
        let mut prev = None;
        let mut cache = Cache::empty();
        for i in 0..count {
            let (base, off, len) = frame_head(raw, i);
            check(off == at && prev.is_none_or(|x| base > x))?;
            fill(raw, i, n, &mut cache)?;
            at += len;
            prev = Some(cache.values[(n - i * PAGE).min(PAGE) - 1]);
        }
        check(at == raw.len())?;
        Ok(Self {
            n,
            raw: raw.to_vec(),
            cache: RefCell::new(Cache::empty()),
        })
    }
    fn key(&self, j: usize) -> u64 {
        let mut q = self.cache.borrow_mut();
        fill(&self.raw, j / PAGE, self.n, &mut q).expect("checked immutable page");
        q.values[j % PAGE]
    }
    fn lower(&self, pair: [u64; 2]) -> usize {
        if pair[0] > KEY {
            return self.n;
        }
        let key = (pair[0] << WORD) + pair[1].min(KEY + 1);
        let mut a = 0;
        let mut b = self.n.div_ceil(PAGE);
        while a < b {
            let mid = (a + b) / 2;
            if frame_head(&self.raw, mid).0 <= key {
                a = mid + 1
            } else {
                b = mid
            }
        }
        if a == 0 {
            return 0;
        }
        let i = a - 1;
        let mut q = self.cache.borrow_mut();
        fill(&self.raw, i, self.n, &mut q).expect("checked immutable page");
        let m = (self.n - i * PAGE).min(PAGE);
        i * PAGE + q.values[..m].partition_point(|&x| x < key)
    }
}
pub struct Twin {
    n: usize,
    streams: [Stream; 2],
}
impl Twin {
    pub fn new(a: &[u8], b: &[u8], n: usize) -> Result<Self> {
        let v = Self {
            n,
            streams: [Stream::read(a, n)?, Stream::read(b, n)?],
        };
        let mut other: Vec<_> = (0..n).map(|j| flip(v.streams[0].key(j))).collect();
        other.sort_unstable();
        check(
            other
                .into_iter()
                .enumerate()
                .all(|(j, x)| v.streams[1].key(j) == x),
        )?;
        Ok(v)
    }
    pub fn retained(&self) -> usize {
        size_of::<Self>() + self.streams.iter().map(|s| s.raw.capacity()).sum::<usize>()
    }
    pub fn sequence(&self, d: usize) -> Vec<u64> {
        (0..self.n).map(|i| self.streams[d].key(i)).collect()
    }
    pub fn at(&self, reverse: bool, j: usize) -> [u64; 2] {
        let v = self.streams[usize::from(reverse)].key(j);
        [v >> WORD, v & KEY]
    }
    pub fn lower(&self, reverse: bool, pair: [u64; 2]) -> usize {
        self.streams[usize::from(reverse)].lower(pair)
    }
}
pub struct Source {
    pub p: u64,
    pub pso: Vec<u64>,
    pub pos: Vec<u64>,
    pub raw: [Vec<u8>; 2],
}
impl Source {
    pub fn credit(&self) -> usize {
        self.raw[0].len() + self.raw[1].len()
    }
    pub fn load(raw: &[u8]) -> Result<Vec<Self>> {
        let mut b = Input(raw);
        check(b.take(8)? == b"FEED133A")?;
        let n = b.number()?;
        check((1..=16).contains(&n) && b.number()? == WORD)?;
        let mut out = Vec::with_capacity(n);
        for _ in 0..n {
            let p = b.number()? as u64;
            let count = b.number()?;
            let a = b.number()?;
            let k = b.number()?;
            let x = b.take(a)?;
            let y = b.take(k)?;
            let t = Twin::new(x, y, count)?;
            check(p <= KEY && out.last().is_none_or(|v: &Self| v.p < p))?;
            out.push(Self {
                p,
                pso: t.sequence(0),
                pos: t.sequence(1),
                raw: [x.to_vec(), y.to_vec()],
            })
        }
        check(b.0.is_empty())?;
        Ok(out)
    }
}
