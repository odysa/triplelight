//! Packed inverted lanes. All structures borrow immutable per-lane words.
use crate::buckets::{NONE, WIDTH};

pub(crate) const T: usize = WIDTH - 1;
const TILE: usize = 512;
const RADIX: usize = 16;
const GROUPS: usize = TILE / RADIX;

fn bits(n: usize) -> usize {
    usize::BITS as usize - n.saturating_sub(1).leading_zeros() as usize
}
fn words(n: usize) -> usize {
    n.div_ceil(64)
}
pub(crate) fn field(a: &[u64], offset: usize, width: usize) -> usize {
    if width == 0 {
        return 0;
    }
    let i = offset / 64;
    let k = offset % 64;
    let mut val = a[i] >> k;
    if k + width > 64 {
        val |= a[i + 1] << (64 - k);
    }
    (val & ((1u64 << width) - 1)) as usize
}
fn add(a: &mut [u64], offset: usize, width: usize, v: usize) {
    assert!(v < 1usize << width);
    if width == 0 {
        return;
    }
    let i = offset / 64;
    let k = offset % 64;
    a[i] |= (v as u64) << k;
    if k + width > 64 {
        a[i + 1] |= (v as u64) >> (64 - k);
    }
}

pub(crate) struct Raw<'a> {
    src: &'a [u64],
    b: usize,
    n: usize,
}
impl<'a> Raw<'a> {
    pub(crate) fn new(src: &'a [u64], b: usize, n: usize) -> Self {
        assert!((9..=19).contains(&b) && n > 0 && n <= 1 << b);
        let end = b * n;
        assert_eq!(src.len(), words(end));
        if end % 64 != 0 {
            assert_eq!(src[src.len() - 1] >> (end % 64), 0);
        }
        Self { src, b, n }
    }
    pub(crate) fn get(&self, i: usize) -> usize {
        assert!(i < self.n);
        field(self.src, i * self.b, self.b)
    }
    pub(crate) fn len(&self) -> usize {
        self.n
    }
    pub(crate) fn inverse(&self) -> Vec<usize> {
        let mut inverse = vec![NONE; self.n];
        for i in 0..self.n {
            let slot = self.get(i);
            assert_eq!(inverse[slot], NONE, "repeated position");
            inverse[slot] = i;
        }
        inverse
    }
}

fn piv_words(n: usize) -> [usize; 3] {
    let a = n.div_ceil(WIDTH * 16);
    let b = if a > 1 { words(a) } else { 0 };
    let c = if b > 1 { words(b) } else { 0 };
    assert!(c <= 1);
    [a, b, c]
}
fn layout(n: usize, m: usize, switch: bool) -> [usize; 7] {
    let [p, q, r] = if switch { piv_words(n) } else { [0; 3] };
    if m == 0 {
        return [0; 7];
    }
    [
        p,
        q,
        r,
        words(16 * (n.div_ceil(TILE) - 1)),
        words(m + n.div_ceil(RADIX)),
        words(4 * m),
        words(m * bits(m)),
    ]
}
pub(crate) fn size(n: usize, m: usize, switch: bool) -> usize {
    if n <= T {
        0
    } else {
        2 + layout(n, m, switch).iter().sum::<usize>()
    }
}
pub(crate) fn limit(n: usize) -> usize {
    size(n, n.div_ceil(T), true)
}

pub(crate) fn encode(prev: &[usize], stride: usize, pivots: &[usize]) -> Vec<u64> {
    let n = prev.len();
    let mut labels = Vec::new();
    let mut rank = vec![NONE; n];
    for (i, &x) in prev.iter().enumerate() {
        if x != NONE {
            rank[i] = labels.len();
            labels.push(i);
        }
    }
    let m = labels.len();
    assert!(m <= 65535 && (1..=T).contains(&stride));
    if n <= T {
        assert!(m == 0 && pivots.is_empty());
        return vec![];
    }
    let lens = layout(n, m, !pivots.is_empty());
    let mut arrays = lens.map(|k| vec![0u64; k]);
    let [p, q, r, samples, high, low, back] = &mut arrays;
    for &x in pivots {
        assert_eq!(field(p, 4 * (x / WIDTH), 4), 0);
        add(p, 4 * (x / WIDTH), 4, 1 + (x % WIDTH));
    }
    if !q.is_empty() {
        for (i, &w) in p.iter().enumerate() {
            if w != 0 {
                add(q, i, 1, 1);
            }
        }
    }
    if !r.is_empty() {
        for (i, &w) in q.iter().enumerate() {
            if w != 0 {
                add(r, i, 1, 1);
            }
        }
    }
    for (j, &x) in labels.iter().enumerate() {
        add(high, j + x / RADIX, 1, 1);
        add(low, 4 * j, 4, x % RADIX);
        let dest = rank[prev[x]];
        assert!(dest < m);
        add(back, j * bits(m), bits(m), dest);
    }
    if m > 0 {
        for i in 1..n.div_ceil(TILE) {
            add(
                samples,
                16 * (i - 1),
                16,
                labels.partition_point(|&x| x < i * TILE),
            );
        }
    }
    let mut out = Vec::with_capacity(size(n, m, !pivots.is_empty()));
    out.push(m as u64 | (stride as u64) << 32);
    out.push(pivots.len() as u64 | (pivots.iter().min().copied().unwrap_or(0) as u64) << 32);
    for stream in arrays {
        out.extend(stream);
    }
    out
}

fn kth(a: &[u64], start: usize, mut k: usize, want: bool) -> usize {
    let mut i = start / 64;
    let flip = if want { 0 } else { u64::MAX };
    let mut w = (a[i] ^ flip) & (u64::MAX << (start % 64));
    loop {
        let live = w.count_ones() as usize;
        if k < live {
            for _ in 0..k {
                w &= w - 1;
            }
            return i * 64 + w.trailing_zeros() as usize;
        }
        k -= live;
        i += 1;
        w = a[i] ^ flip;
    }
}

// Find a later nonempty nibble in this word. Ascend at most two
// summary levels to move to the next nonempty word.
fn after(x: u64, b: usize) -> u64 {
    if b >= 64 { 0 } else { x & (u64::MAX << b) }
}
fn first(x: u64) -> usize {
    assert_ne!(x, 0);
    x.trailing_zeros() as usize
}

pub(crate) struct Access<'a> {
    n: usize,
    stride: usize,
    m: usize,
    first: usize,
    sections: [&'a [u64]; 7],
}
impl<'a> Access<'a> {
    pub(crate) fn open(n: usize, data: &'a [u64]) -> Self {
        if n <= T {
            assert!(data.is_empty());
            return Self {
                n,
                stride: T,
                m: 0,
                first: 0,
                sections: [&[]; 7],
            };
        }
        assert!(data.len() >= 2 && data.len() <= limit(n));
        let m = data[0] as u32 as usize;
        let stride = (data[0] >> 32) as usize;
        let pc = data[1] as u32 as usize;
        let first = (data[1] >> 32) as usize;
        assert!(m <= n.min(65535) && (1..=T).contains(&stride));
        assert!(first < n && (pc == 0 || (stride == T && pc <= n / WIDTH && m > 0)));
        let mut at = 2;
        let sections = layout(n, m, pc > 0).map(|len| {
            let start = at;
            at += len;
            &data[start..at]
        });
        assert_eq!(at, data.len());
        Self {
            n,
            stride,
            m,
            first,
            sections,
        }
    }
    pub(crate) fn step(&self) -> usize {
        self.stride
    }
    pub(crate) fn count(&self) -> usize {
        self.m
    }
    pub(crate) fn pivots(&self) -> Vec<usize> {
        let p = self.sections[0];
        if p.is_empty() {
            return vec![];
        }
        let mut out = vec![];
        for g in 0..self.n.div_ceil(WIDTH) {
            let c = field(p, 4 * g, 4);
            if c != 0 {
                let x = g * WIDTH + c - 1;
                assert!(x < self.n);
                out.push(x);
            }
        }
        out
    }
    pub(crate) fn rotate(&self, x: usize) -> usize {
        let [p, q, r, ..] = self.sections;
        if p.is_empty() {
            return x;
        }
        let g = x / WIDTH;
        let a = g / 16;
        let w = p[a];
        if ((w >> (4 * (g % 16))) & 15) as usize != x % WIDTH + 1 {
            return x;
        }
        let rest = after(w, 4 * (g % 16 + 1));
        let (which, value) = if rest != 0 {
            (a, rest)
        } else {
            if q.is_empty() {
                return self.first;
            }
            let b = a / 64;
            let same = after(q[b], a % 64 + 1);
            let next = if same != 0 {
                b * 64 + first(same)
            } else {
                if r.is_empty() {
                    return self.first;
                }
                let higher = after(r[0], b + 1);
                if higher == 0 {
                    return self.first;
                }
                let h = first(higher);
                h * 64 + first(q[h])
            };
            (next, p[next])
        };
        let nib = first(value) / 4;
        (which * 16 + nib) * WIDTH + ((value >> (4 * nib)) & 15) as usize - 1
    }
    fn sample(&self, tile: usize) -> usize {
        if tile == 0 {
            0
        } else {
            field(self.sections[3], (tile - 1) * 16, 16)
        }
    }
    fn rank(&self, x: usize) -> Option<usize> {
        if self.m == 0 {
            return None;
        }
        let group = x / RADIX;
        let tile = group / GROUPS;
        let begin = tile * GROUPS + self.sample(tile);
        let high = self.sections[4];
        let low = self.sections[5];
        let head = if group % GROUPS == 0 {
            begin
        } else {
            kth(high, begin, group % GROUPS - 1, false) + 1
        };
        let mut lo = head - group;
        let end = kth(high, head, 0, false) - group;
        let mut hi = end;
        while lo < hi {
            let mid = (lo + hi) / 2;
            if field(low, 4 * mid, 4) < x % RADIX {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        (lo < end && field(low, 4 * lo, 4) == x % RADIX).then_some(lo)
    }
    fn select(&self, ord: usize) -> usize {
        assert!(ord < self.m);
        let (mut lo, mut hi) = (0, self.n.div_ceil(TILE));
        while lo + 1 < hi {
            let mid = (lo + hi) / 2;
            if self.sample(mid) <= ord {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        let base = self.sample(lo);
        let pos = kth(self.sections[4], lo * GROUPS + base, ord - base, true);
        (pos - ord) * RADIX + field(self.sections[5], 4 * ord, 4)
    }
    pub(crate) fn prev(&self, x: usize) -> Option<usize> {
        let i = self.rank(x)?;
        let b = bits(self.m);
        Some(self.select(field(self.sections[6], i * b, b)))
    }
}

#[cfg(test)]
pub(crate) fn pack(n: usize, b: usize, x: &[usize]) -> Vec<u64> {
    let mut v = vec![0; words(n * b)];
    for (i, &key) in x.iter().enumerate() {
        add(&mut v, i * b, b, key);
    }
    v
}
