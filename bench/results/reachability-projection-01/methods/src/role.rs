//! Ordered local labels with one restart per 128 original RDF IDs.
pub const PAGE: usize = 128;
const OFFSET: u64 = (1 << 48) - 1;
const SHIFT: u32 = 48;
#[derive(Clone, Copy, Debug)]
pub struct Choice {
    mode: usize,
    width: usize,
    words: usize,
}
impl Choice {
    fn key(self, start: usize) -> u64 {
        assert!(start as u64 <= OFFSET && self.width <= 64);
        start as u64 | ((self.mode * 128 + self.width) as u64) << SHIFT
    }
}
fn bits(x: u64) -> usize {
    (64 - x.leading_zeros()) as usize
}
fn packed(n: usize, w: usize) -> usize {
    (n * w).div_ceil(64)
}
pub fn choices(x: &[u64]) -> [Choice; 4] {
    assert!(!x.is_empty() && x.len() <= PAGE);
    let k = x.len() - 1;
    let span = x[k] - x[0];
    let width = bits(span);
    let direct = Choice {
        mode: 0,
        width,
        words: packed(k, width),
    };
    let width = bits(span - k as u64);
    let skip = Choice {
        mode: 1,
        width,
        words: packed(k, width),
    };
    // Store k distances minus one. The upper vector uses at most 2k bits.
    let high = if k == 0 {
        Choice {
            mode: 2,
            width: 0,
            words: 0,
        }
    } else {
        let width = bits((span - 1) / k as u64);
        let z = 1 + ((u128::from(span - 1) >> width) as usize);
        assert!(z <= k);
        Choice {
            mode: 2,
            width,
            words: packed(k, width) + (k + z).div_ceil(64),
        }
    };
    let g = x.windows(2).filter(|w| w[1] - w[0] > 1).count();
    let breaks = Choice {
        mode: 3,
        width,
        words: k.div_ceil(64) + packed(g, width),
    };
    [direct, skip, high, breaks]
}

fn append(a: &mut [u64], i: usize, w: usize, value: u64) {
    if w == 0 {
        assert_eq!(value, 0);
        return;
    }
    let off = i * w;
    let (idx, sh) = (off / 64, off % 64);
    a[idx] |= value << sh;
    if sh + w > 64 {
        a[idx + 1] |= value >> (64 - sh);
    }
}

fn get(a: &[u64], i: usize, w: usize) -> u64 {
    if w == 0 {
        return 0;
    }
    let off = i * w;
    let (idx, sh) = (off / 64, off % 64);
    let mut x = a[idx] >> sh;
    if sh + w > 64 {
        x |= a[idx + 1] << (64 - sh);
    }
    x & (u64::MAX >> (64 - w))
}

fn mark(a: &mut [u64], i: usize) {
    a[i / 64] |= 1 << (i % 64);
}
#[derive(Default)]
pub struct Charge {
    pub cumulative: [u64; 4],
    pub wins: [u64; 4],
    pub keys: [u64; 4],
}
fn write_block(a: &mut Vec<u64>, h: usize, x: &[u64], price: &mut Charge, force: Option<usize>) {
    let c = choices(x);
    let mut pick = 0;
    for i in 0..4 {
        if i == 1 || c[i].words < c[pick].words {
            pick = i;
        }
        price.cumulative[i] += 16 + 8 * c[pick].words as u64;
    }
    let pick = force.unwrap_or(pick);
    price.wins[pick] += 1;
    price.keys[pick] += x.len() as u64;
    let (kind, start, k) = (c[pick], a.len(), x.len() - 1);
    a[h] = x[0];
    a[h + 1] = kind.key(start * 8);
    a.resize(start + kind.words, 0);
    let chunk = &mut a[start..];
    let w = kind.width;
    let mut bumps = 0;
    for j in 0..k {
        let diff = x[j + 1] - x[0];
        match kind.mode {
            0 => append(chunk, j, w, diff),
            1 => append(chunk, j, w, diff - (j + 1) as u64),
            2 => {
                let val = u128::from(diff - 1);
                let (a, b) = chunk.split_at_mut(packed(k, w));
                append(a, j, w, (val & ((1u128 << w) - 1)) as u64);
                mark(b, j + (val >> w) as usize);
            }
            3 => {
                if x[j + 1] - x[j] != 1 {
                    let (a, b) = chunk.split_at_mut(k.div_ceil(64));
                    mark(a, j);
                    append(b, bumps, w, diff - (j + 1) as u64);
                    bumps += 1;
                }
            }
            _ => unreachable!(),
        }
    }
}
pub fn encode(x: &[u64], charge: &mut Charge, force: Option<usize>) -> Vec<u64> {
    assert!(!x.is_empty() && x.windows(2).all(|r| r[0] < r[1]));
    let b = x.len().div_ceil(PAGE);
    let mut a = Vec::with_capacity(2 * b + x.len());
    a.resize(2 * b, 0);
    for (i, r) in x.chunks(PAGE).enumerate() {
        write_block(&mut a, 2 * i, r, charge, force);
    }
    a
}

// Zero-based select in up to four words.
fn select(a: &[u64], mut index: usize, invert: bool) -> Option<usize> {
    for (i, &word) in a.iter().enumerate() {
        let mut mask = if invert { !word } else { word };
        let population = mask.count_ones() as usize;
        if index < population {
            let mut offset = 0;
            for shift in [32, 16, 8, 4, 2, 1] {
                let low = (mask & ((1u64 << shift) - 1)).count_ones() as usize;
                if low <= index {
                    mask >>= shift;
                    offset += shift;
                    index -= low;
                }
            }
            return Some(64 * i + offset);
        }
        index -= population;
    }
    None
}
fn first_true(mut lo: usize, mut hi: usize, p: impl Fn(usize) -> bool) -> usize {
    while lo < hi {
        let m = lo + (hi - lo) / 2;
        if p(m) { hi = m } else { lo = m + 1 }
    }
    lo
}
struct Page<'a> {
    first: u64,
    k: usize,
    w: usize,
    mode: usize,
    data: &'a [u64],
}
impl Page<'_> {
    #[inline]
    fn ef_delta(&self, j: usize, locate: impl FnOnce(&[u64], usize) -> usize) -> u64 {
        let (low, high) = self.data.split_at(packed(self.k, self.w));
        let upper = locate(high, j) - j;
        let value = ((upper as u128) << self.w) | u128::from(get(low, j, self.w));
        u64::try_from(value + 1).unwrap()
    }

    fn at(&self, i: usize) -> u64 {
        if i == 0 {
            return self.first;
        }
        let j = i - 1;
        let (w, a) = (self.w, self.data);
        self.first
            + match self.mode {
                0 => get(a, j, w),
                1 => i as u64 + get(a, j, w),
                2 => self.ef_delta(j, |high, bit| {
                    select(high, bit, false).expect("missing one")
                }),
                3 => {
                    let (flags, labels) = a.split_at(self.k.div_ceil(64));
                    let mut rank = (flags[j / 64] << (63 - j % 64)).count_ones() as usize;
                    if j >= 64 {
                        rank += flags[0].count_ones() as usize;
                    }
                    i as u64
                        + if rank == 0 {
                            0
                        } else {
                            get(labels, rank - 1, w)
                        }
                }
                _ => unreachable!(),
            }
    }

    fn lower(&self, target: u64) -> usize {
        if target <= self.first {
            return 0;
        }
        let k = self.k;
        let d = target - self.first;
        if self.mode != 2 {
            if self.mode == 1 && self.w == 0 {
                return (d as usize).min(k + 1);
            }
            return first_true(1, (d as usize).min(k + 1), |i| self.at(i) >= target);
        }
        // The high vector ends with zero, then padding. Missing buckets
        // therefore start and end at k. Equal high bits have sorted lows.
        let w = self.w;
        let v = u128::from(d - 1);
        let bucket = (v >> w) as usize;
        if bucket >= k {
            return k + 1;
        }
        let (low, high) = self.data.split_at(packed(k, w));
        let rank = |b| select(high, b, true).map_or(k, |j| j - b).min(k);
        let lo = if bucket == 0 { 0 } else { rank(bucket - 1) };
        let hi = rank(bucket);
        let mask = (v & ((1u128 << w) - 1)) as u64;
        1 + first_true(lo, hi, |i| get(low, i, w) >= mask)
    }
}

pub struct View<'a> {
    a: &'a [u64],
    n: usize,
    b: usize,
}
impl<'a> View<'a> {
    pub fn new(a: &'a [u64], n: usize) -> Self {
        let b = n.div_ceil(PAGE);
        assert!(b > 0 && a.len() >= 2 * b);
        Self { a, n, b }
    }
    fn block(&self, i: usize) -> Page<'a> {
        let h = i * 2;
        let desc = self.a[h + 1];
        let k = (self.n - PAGE * i).min(PAGE) - 1;
        let start = (desc & OFFSET) as usize / 8;
        let end = if i + 1 == self.b {
            self.a.len()
        } else {
            (self.a[h + 3] & OFFSET) as usize / 8
        };
        let mode = (desc >> (SHIFT + 7)) as usize;
        let w = ((desc >> SHIFT) & 127) as usize;
        Page {
            first: self.a[h],
            k,
            w,
            mode,
            data: &self.a[start..end],
        }
    }
    /// One cursor per role and consumer. The first access opens the page.
    pub fn cursor(&self) -> Cursor<'_, 'a> {
        Cursor {
            view: self,
            page: None,
            page_no: usize::MAX,
            high: ForwardSelect::default(),
            last: usize::MAX,
            value: 0,
        }
    }

    pub fn value(&self, index: usize) -> u64 {
        assert!(index < self.n);
        self.block(index / PAGE).at(index % PAGE)
    }
    pub fn lower(&self, target: u64) -> usize {
        let p = first_true(0, self.b, |i| self.a[2 * i] > target);
        if p == 0 {
            return 0;
        }
        (p - 1) * PAGE + self.block(p - 1).lower(target)
    }
}

// A byte's successive one positions in 3-bit fields. One KiB shared by all
// readers. A valid ordinal always addresses an occupied field.
const POSITIONS: [u32; 256] = {
    let mut out = [0_u32; 256];
    let mut byte = 1;
    while byte < 256 {
        let mut remaining = byte as u32;
        let mut shift = 0;
        while remaining != 0 {
            out[byte] |= remaining.trailing_zeros() << shift;
            remaining &= remaining - 1;
            shift += 3;
        }
        byte += 1;
    }
    out
};

const ONES: u64 = 0x0101_0101_0101_0101;
const TOP: u64 = ONES << 7;

#[inline]
fn byte_prefix(word: u64) -> u64 {
    let x = word - ((word >> 1) & 0x5555_5555_5555_5555);
    let x = (x & 0x3333_3333_3333_3333) + ((x >> 2) & 0x3333_3333_3333_3333);
    let counts = (x + (x >> 4)) & 0x0f0f_0f0f_0f0f_0f0f;
    counts.wrapping_mul(ONES)
}

#[inline]
fn in_word(word: u64, prefix: u64, rank: u8) -> u32 {
    // Prefix bytes are at most 64. Setting their top bits prevents a
    // borrow across lanes. The first surviving top bit identifies the byte.
    let hits = ((prefix | TOP) - ONES * u64::from(rank + 1)) & TOP;
    let shift = hits.trailing_zeros() & !7;
    let previous = ((prefix << 8) >> shift) as u8;
    let packed = POSITIONS[((word >> shift) as u8) as usize];
    shift + ((packed >> (3 * (rank - previous))) & 7)
}

// In this format a page has at most 127 EF tail ordinals in four words.
// first and end refer to the complete current word. live contains only
// unconsumed bits, beginning with global tail ordinal next.
#[derive(Default)]
struct ForwardSelect {
    live: u64,
    word: u64,
    prefix: u64,
    loaded: u8,
    first: u8,
    end: u8,
    next: u8,
}

impl ForwardSelect {
    #[inline]
    fn position(&mut self, high: &[u64], rank: usize) -> usize {
        debug_assert!(rank < PAGE - 1);
        let rank = rank as u8;
        if rank < self.next {
            *self = Self::default();
        }
        loop {
            if self.live == 0 {
                self.word = high[self.loaded as usize];
                self.loaded += 1;
                self.live = self.word;
                self.first = self.next;
                self.end = 0;
                self.prefix = 0;
                if self.live == 0 {
                    continue;
                }
            }
            let bit;
            if rank - self.next <= 3 {
                while self.next != rank && self.live != 0 {
                    self.live &= self.live - 1;
                    self.next += 1;
                }
                if self.live == 0 {
                    continue;
                }
                bit = self.live.trailing_zeros();
                self.live &= self.live - 1;
            } else {
                if self.end == 0 {
                    self.end = self.first + self.word.count_ones() as u8;
                }
                if rank >= self.end {
                    self.next = self.end;
                    self.live = 0;
                    continue;
                }
                bit = if rank + 1 == self.end {
                    63 - self.word.leading_zeros()
                } else {
                    if self.prefix == 0 {
                        self.prefix = byte_prefix(self.word);
                    }
                    in_word(self.word, self.prefix, rank - self.first)
                };
                // Clear through bit inclusively, even at bit 63.
                self.live = self.word & ((!1_u64) << bit);
            }
            self.next = rank + 1;
            return 64 * (usize::from(self.loaded) - 1) + bit as usize;
        }
    }
}

/// Decodes local ordinals as they arrive. Repeats, backwards seeks and page
/// changes are valid. There is no prefetch or buffering of subsequent calls.
pub struct Cursor<'v, 'a> {
    view: &'v View<'a>,
    page: Option<Page<'a>>,
    page_no: usize,
    high: ForwardSelect,
    last: usize,
    value: u64,
}

impl Cursor<'_, '_> {
    #[inline]
    pub fn value(&mut self, index: usize) -> u64 {
        assert!(index < self.view.n);
        if self.last == index {
            return self.value;
        }
        let number = index / PAGE;
        if number != self.page_no {
            self.page = Some(self.view.block(number));
            self.page_no = number;
            self.high = ForwardSelect::default();
        }
        let page = self.page.as_ref().unwrap();
        let i = index % PAGE;
        let value = if page.mode == 2 && i != 0 {
            page.first + page.ef_delta(i - 1, |high, j| self.high.position(high, j))
        } else {
            page.at(i)
        };
        self.last = index;
        self.value = value;
        value
    }
}
