//! An aligned little-endian column. Only the requested code is unpacked.
use super::{Result, ensure, invalid};

pub fn put(out: &mut Vec<u8>, value: u64) {
    out.extend_from_slice(&value.to_le_bytes());
}

pub fn take(src: &mut &[u8]) -> Result<u64> {
    let (first, next) = src
        .split_at_checked(8)
        .ok_or_else(|| invalid("short header"))?;
    *src = next;
    Ok(u64::from_le_bytes(first.try_into().unwrap()))
}

#[derive(Clone, Copy, Debug)]
pub enum Codec {
    Plain,
    Unit,
    Pages(u8),
    Auto,
}
impl Codec {
    pub fn parse(s: &str) -> Result<Self> {
        match s {
            "plain" => Ok(Self::Plain),
            "unit" => Ok(Self::Unit),
            "auto" => Ok(Self::Auto),
            _ => {
                let h = s
                    .strip_prefix("page-")
                    .and_then(|v| v.parse::<u8>().ok())
                    .filter(|h| (6..=10).contains(h))
                    .ok_or_else(|| invalid("unknown column codec"))?;
                Ok(Self::Pages(h))
            }
        }
    }
}
pub struct Column {
    base: u64,
    bits: usize,
    n: usize,
    // A page directory precedes the payload. The high bits store a word
    // offset, the remaining byte stores the slope and field width.
    pages: Vec<[u64; 2]>,
    words: Vec<u64>,
}
fn width(range: u64) -> usize {
    (64 - range.leading_zeros()) as usize
}
#[derive(Clone, Copy)]
struct Extremes {
    lo: u64,
    hi: u64,
    line_lo: i128,
    line_hi: i128,
}
impl Extremes {
    fn empty() -> Self {
        Self {
            lo: u64::MAX,
            hi: 0,
            line_lo: i128::MAX,
            line_hi: i128::MIN,
        }
    }
    fn push(&mut self, value: u64, i: usize) {
        self.lo = self.lo.min(value);
        self.hi = self.hi.max(value);
        let d = value as i128 - i as i128;
        self.line_lo = self.line_lo.min(d);
        self.line_hi = self.line_hi.max(d);
    }
    fn union(self, r: Self) -> Self {
        Self {
            lo: self.lo.min(r.lo),
            hi: self.hi.max(r.hi),
            line_lo: self.line_lo.min(r.line_lo),
            line_hi: self.line_hi.max(r.line_hi),
        }
    }
    fn frame(self, start: usize) -> (u64, usize, usize) {
        let b = width(self.hi - self.lo);
        let first = self.line_lo + start as i128;
        if first >= 0 && self.line_hi - self.line_lo <= u64::MAX as i128 {
            let v = width((self.line_hi - self.line_lo) as u64);
            if v < b {
                return (first as u64, v, 1);
            }
        }
        (self.lo, b, 0)
    }
}

fn pack_fields(
    dst: &mut Vec<u64>,
    base: u64,
    bits: usize,
    slope: usize,
    n: usize,
    values: impl Iterator<Item = u64>,
) {
    let p = dst.len();
    if bits == 0 {
        return;
    }
    dst.resize(p + (n * bits).div_ceil(64), 0);
    for (i, v) in values.enumerate() {
        let delta = v - base - (i * slope) as u64;
        let pos = i * bits;
        let (at, off) = (p + pos / 64, pos % 64);
        dst[at] |= delta << off;
        if off + bits > 64 {
            dst[at + 1] |= delta >> (64 - off)
        }
    }
}
#[inline]
fn unpack(words: &[u64], i: usize, bits: usize) -> u64 {
    if bits == 0 {
        return 0;
    }
    let (at, off) = (i * bits / 64, i * bits % 64);
    let mut d = words[at] >> off;
    if off + bits > 64 {
        d |= words[at + 1] << (64 - off)
    }
    d & (u64::MAX >> (64 - bits))
}

// Score page lengths by combining summaries of adjacent 64-slot pieces.
// The second source pass writes only the winning representation.
fn analyze(input: impl Iterator<Item = u64>) -> (usize, Extremes, Vec<Extremes>) {
    let mut chunks = Vec::new();
    let mut all = Extremes::empty();
    let mut curr = Extremes::empty();
    let mut n = 0;
    for v in input {
        curr.push(v, n);
        n += 1;
        if n % 64 == 0 {
            chunks.push(curr);
            all = all.union(curr);
            curr = Extremes::empty();
        }
    }
    if n % 64 != 0 {
        chunks.push(curr);
        all = all.union(curr)
    }
    (n, all, chunks)
}
fn frames(
    chunks: &[Extremes],
    n: usize,
    h: usize,
) -> impl Iterator<Item = (usize, usize, (u64, usize, usize))> + '_ {
    chunks
        .chunks(1 << (h - 6))
        .enumerate()
        .map(move |(i, data)| {
            let j = i << h;
            let len = (n - j).min(1 << h);
            let info = data.iter().copied().reduce(Extremes::union).unwrap();
            (j, len, info.frame(j))
        })
}
impl Column {
    pub fn encode(mut values: impl Iterator<Item = u64> + Clone, codec: Codec) -> Self {
        let (n, e, chunks) = analyze(values.clone());
        let mut c = Self {
            n,
            base: 0,
            bits: 0,
            words: Vec::new(),
            pages: Vec::new(),
        };
        if n == 0 {
            return c;
        }
        c.base = e.lo;
        c.bits = width(e.hi - e.lo);
        if !matches!(codec, Codec::Plain) && n >= 2 && e.line_lo == e.line_hi {
            c.bits = 65;
            return c;
        }
        let mut best = (n * c.bits).div_ceil(64);
        let mut pages = None;
        for h in 6..=10 {
            if !matches!(codec, Codec::Auto) && !matches!(codec,Codec::Pages(b) if b as usize==h) {
                continue;
            }
            if 2 * n.div_ceil(1 << h) >= best {
                continue;
            }
            let size = frames(&chunks, n, h)
                .map(|(_, len, (_, b, _))| 2 + (len * b).div_ceil(64))
                .sum::<usize>();
            if size < best {
                best = size;
                pages = Some(h)
            }
        }
        if let Some(h) = pages {
            c.bits = 128 + h;
            c.pages = Vec::with_capacity(n.div_ceil(1 << h));
            c.words = Vec::with_capacity(best - 2 * n.div_ceil(1 << h));
            for (_, len, (base, b, slope)) in frames(&chunks, n, h) {
                let meta = (c.words.len() << 8) | (slope << 7) | b;
                c.pages.push([base, meta as u64]);
                if b == 0 {
                    values.nth(len - 1);
                } else {
                    pack_fields(&mut c.words, base, b, slope, len, values.by_ref().take(len));
                }
            }
            c.base = c.words.len() as u64;
        } else {
            pack_fields(&mut c.words, c.base, c.bits, 0, n, values);
        }
        debug_assert_eq!(c.bytes(), 24 + 8 * best);
        c
    }
    pub fn pack(&self, out: &mut Vec<u8>) {
        put(out, self.n as u64);
        put(out, self.base);
        put(out, self.bits as u64);
        for &[base, meta] in &self.pages {
            put(out, base);
            put(out, meta)
        }
        for &w in &self.words {
            put(out, w)
        }
    }
    pub fn bytes(&self) -> usize {
        24 + 16 * self.pages.len() + 8 * self.words.len()
    }
    pub fn len(&self) -> usize {
        self.n
    }
    #[inline]
    pub fn at(&self, i: usize) -> u64 {
        debug_assert!(i < self.n);
        if self.bits <= 64 {
            return self.base + unpack(&self.words, i, self.bits);
        }
        if self.bits == 65 {
            return self.base + i as u64;
        }
        let shift = self.bits - 128;
        let [base, meta] = self.pages[i >> shift];
        let k = i & ((1 << shift) - 1);
        let w = meta as usize;
        base + (((w >> 7) & 1) * k) as u64 + unpack(&self.words[(w >> 8)..], k, w & 127)
    }
    /// Unpack one aligned block across no page boundary. A page contains
    /// an integer multiple of 64 symbols and every such block starts at
    /// a word boundary, even when a field straddles two words.
    pub fn block(&self, at: usize, out: &mut [u64]) {
        debug_assert!(
            at.is_multiple_of(64) && !out.is_empty() && out.len() <= 64 && at + out.len() <= self.n
        );
        let (word, first, b, slope) = if self.bits <= 64 {
            ((at / 64) * self.bits, self.base, self.bits, 0)
        } else if self.bits == 65 {
            (0, self.base + at as u64, 0, 1)
        } else {
            let h = self.bits - 128;
            let [base, meta] = self.pages[at >> h];
            let m = meta as usize;
            let local = at & ((1 << h) - 1);
            let (b, s) = (m & 127, (m >> 7) & 1);
            ((m >> 8) + (local / 64) * b, base + (local * s) as u64, b, s)
        };
        let src = &self.words[word..];
        if b == 0 {
            for (j, target) in out.iter_mut().enumerate() {
                *target = first + (j * slope) as u64
            }
        } else {
            let mask = u64::MAX >> (64 - b);
            for (j, target) in out.iter_mut().enumerate() {
                let pos = j * b;
                let (w, k) = (pos >> 6, pos & 63);
                let mut value = src[w] >> k;
                if k + b > 64 {
                    value |= src[w + 1] << (64 - k)
                }
                *target = first + (slope * j) as u64 + (value & mask);
            }
        }
    }
    pub fn matches(&self, want: &[u32]) -> bool {
        if self.n != want.len() {
            return false;
        }
        let mut local = [0u64; 64];
        for (k, part) in want.chunks(64).enumerate() {
            self.block(64 * k, &mut local[..part.len()]);
            if part.iter().zip(&local).any(|(&a, &b)| a as u64 != b) {
                return false;
            }
        }
        true
    }
    pub fn read(src: &mut &[u8], bound: usize) -> Result<Self> {
        let n = take(src)? as usize;
        let base = take(src)?;
        let bits = take(src)? as usize;
        ensure(
            n <= bound && n <= u32::MAX as usize && (n != 0 || (base == 0 && bits == 0)),
            "bad column header",
        )?;
        let mut c = Self {
            n,
            base,
            bits,
            pages: Vec::new(),
            words: Vec::new(),
        };
        let count = match bits {
            0..=64 => (n * bits).div_ceil(64),
            65 => {
                ensure(
                    n >= 2 && base.checked_add((n - 1) as u64).is_some(),
                    "bad unit column",
                )?;
                return Ok(c);
            }
            134..=138 => {
                let size = 1usize << (bits - 128);
                let num = n.div_ceil(size);
                ensure(num <= src.len() / 16, "short page directory")?;
                let mut expected = 0;
                c.pages.reserve(num);
                for j in 0..num {
                    let a = take(src)?;
                    let meta = take(src)?;
                    let b = (meta & 127) as usize;
                    ensure(
                        b <= 64 && (meta >> 8) == expected as u64,
                        "bad page offset or width",
                    )?;
                    expected += ((n - j * size).min(size) * b).div_ceil(64);
                    c.pages.push([a, meta]);
                }
                ensure(expected == base as usize, "bad payload length")?;
                expected
            }
            _ => return Err(invalid("unsupported column code")),
        };
        ensure(count <= src.len() / 8, "truncated column")?;
        let (payload, rest) = src.split_at(8 * count);
        c.words = payload
            .chunks_exact(8)
            .map(|w| u64::from_le_bytes(w.try_into().unwrap()))
            .collect();
        *src = rest;
        if bits < 65 {
            check_frame(&c.words, n, base, bits, 0)?
        } else {
            let size = 1usize << (bits - 128);
            for (j, &[a, m]) in c.pages.iter().enumerate() {
                let w = m as usize;
                check_frame(
                    &c.words[w >> 8..],
                    (n - j * size).min(size),
                    a,
                    w & 127,
                    (w >> 7) & 1,
                )?;
            }
        }
        Ok(c)
    }
}

fn check_frame(words: &[u64], n: usize, base: u64, bits: usize, slope: usize) -> Result<()> {
    if bits == 0 {
        return ensure(
            base.checked_add((n.saturating_sub(1) * slope) as u64)
                .is_some(),
            "frame range overflow",
        );
    }
    let b = n * bits;
    if !b.is_multiple_of(64) {
        ensure(words[b / 64] >> (b % 64) == 0, "nonzero padding")?;
    }
    let (mut low, mut high) = (u64::MAX, 0);
    let range = (u64::MAX - base).saturating_sub((n.saturating_sub(1) * slope) as u64);
    let safe = range >= (u64::MAX >> (64 - bits));
    if safe {
        for i in 0..n {
            let d = unpack(words, i, bits);
            low = low.min(d);
            high = high.max(d);
            if low == 0 && high >> (bits - 1) != 0 {
                return Ok(());
            }
        }
    } else {
        for i in 0..n {
            let d = unpack(words, i, bits);
            low = low.min(d);
            high = high.max(d);
            ensure(
                base.checked_add((i * slope) as u64)
                    .and_then(|v| v.checked_add(d))
                    .is_some(),
                "field range overflow",
            )?;
        }
    }
    ensure(low == 0 && width(high) == bits, "noncanonical frame")
}
#[test]
fn crosses_every_word_boundary() {
    for b in 0..=64 {
        let mask = if b == 0 { 0 } else { u64::MAX >> (64 - b) };
        let values: Vec<_> = (0u64..113)
            .map(|i| match i {
                0 => 0,
                1 => mask,
                _ => i.wrapping_mul(0xf0000000ff1ff5) & mask,
            })
            .collect();
        let c = Column::encode(values.iter().copied(), Codec::Plain);
        let mut bytes = Vec::new();
        c.pack(&mut bytes);
        let v = Column::read(&mut bytes.as_slice(), values.len()).unwrap();
        assert_eq!(v.bits, b as usize);
        for (i, x) in values.iter().enumerate() {
            assert_eq!(v.at(i), *x);
        }
    }
}

#[test]
fn paged_fidelity_and_cost() {
    for n in [
        0usize, 1, 2, 63, 64, 65, 127, 128, 129, 255, 257, 1023, 1024, 1025, 6127,
    ] {
        let sets = [
            (0..n as u64)
                .map(|i| u64::MAX - n as u64 + i)
                .collect::<Vec<_>>(),
            (0..n as u64)
                .map(|i| if i < 128 { i } else { (i / 64) << 48 | i % 11 })
                .collect(),
            (0..n as u64)
                .map(|i| {
                    if i % 1024 == 34 {
                        u64::MAX
                    } else {
                        (i % 256) / 2
                    }
                })
                .collect(),
            (0..n as u64)
                .map(|i| i.wrapping_mul(0x8000000000000087))
                .collect(),
            vec![7; n],
        ];
        for v in &sets {
            let plain = Column::encode(v.iter().copied(), Codec::Plain).bytes();
            let mut best = plain;
            for strategy in [
                Codec::Plain,
                Codec::Unit,
                Codec::Pages(6),
                Codec::Pages(7),
                Codec::Pages(8),
                Codec::Pages(9),
                Codec::Pages(10),
                Codec::Auto,
            ] {
                let encoded = Column::encode(v.iter().copied(), strategy);
                let mut f = Vec::new();
                encoded.pack(&mut f);
                assert_eq!(f.len(), encoded.bytes());
                assert!(f.len() <= plain);
                if matches!(strategy, Codec::Auto) {
                    assert_eq!(best, f.len())
                }
                best = best.min(f.len());
                let mut s = f.as_slice();
                let read = Column::read(&mut s, n).unwrap();
                assert!(s.is_empty());
                for (i, &val) in v.iter().enumerate() {
                    assert_eq!(read.at(i), val)
                }
                for (i, part) in v.chunks(64).enumerate() {
                    let mut buf = [0; 64];
                    read.block(i * 64, &mut buf[..part.len()]);
                    assert_eq!(part, &buf[..part.len()]);
                }
            }
        }
    }
}
#[test]
fn reject_bad_frames() {
    let valid = [3u64, 1, 134, 3, 128 | 1, 4];
    let accept = |words: &[u64]| {
        let bytes: Vec<u8> = words.iter().copied().flat_map(u64::to_le_bytes).collect();
        Column::read(&mut bytes.as_slice(), 3).is_ok()
    };
    assert!(accept(&valid));
    assert!(accept(&[2, u64::MAX - 1, 65]));
    for (i, wrong) in [
        (0, 0),
        (1, 0),
        (2, 133),
        (3, u64::MAX - 2),
        (4, 129 + 256),
        (4, 127),
        (5, 0),
        (5, 7),
        (5, 8),
    ] {
        let mut v = valid;
        v[i] = wrong;
        assert!(!accept(&v));
    }
    for n in 0..valid.len() {
        assert!(!accept(&valid[..n]))
    }
    assert!(!accept(&[2, u64::MAX, 65]));
}
