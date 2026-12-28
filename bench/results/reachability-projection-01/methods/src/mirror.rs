// Two materialized orders of sorted, unique (subject,object) ranks.
// Layout 0 uses conventional 32-bit offsets and labels.
// Layout 1 uses 128-field frames with an ordinal correction.
// All headers, directories, terminal offsets and padding are in the image.
// Serialize each word with u64::to_le_bytes.

const MAGIC: u64 = u64::from_le_bytes(*b"CSR2v1\0\0");
const HEADER: usize = 4;
const PAGE: usize = 128;
const LIMIT: usize = 100_000_000;

#[inline]
fn pair(lo: u32, hi: u32) -> u64 {
    u64::from(lo) | (u64::from(hi) << 32)
}
#[inline]
fn plain(a: &[u64], i: usize) -> u32 {
    (a[i / 2] >> ((i & 1) * 32)) as u32
}
#[inline]
fn put(a: &mut [u64], start: usize, i: usize, v: u32) {
    // Individual fields are initially zero and written once.
    a[start + i / 2] |= u64::from(v) << ((i & 1) * 32);
}

fn ordinary(edges: &[(u32, u32)], ns: usize, heads: &mut [u32]) -> (Vec<u64>, [usize; 3]) {
    let m = edges.len();
    let fv = HEADER + (ns + 1).div_ceil(2);
    let ro = fv + m.div_ceil(2);
    let rv = ro + (heads.len() + 1).div_ceil(2);
    let mut out = vec![0; rv + m.div_ceil(2)];
    for (i, &(x, y)) in edges.iter().enumerate() {
        if i == 0 || edges[i - 1].0 != x {
            put(&mut out, HEADER, x as usize, i as u32);
        }
        put(&mut out, fv, i, y);
        let at = &mut heads[y as usize];
        put(&mut out, rv, *at as usize, x);
        *at += 1;
    }
    put(&mut out, HEADER, ns, m as u32);
    // After scatter, heads are exclusive row ends.
    for (y, &end) in heads.iter().enumerate() {
        put(&mut out, ro, y + 1, end);
    }
    (out, [fv, ro, rv])
}

// Precompute exact lengths and reserve the image once. Each descriptor
// has a 27-bit minimum, 5-bit width and 32-bit section-relative word offset.
struct Plan<I> {
    fields: I,
    n: usize,
    codes: Vec<u32>,
    words: usize,
}
impl<I: Iterator<Item = u32> + Clone> Plan<I> {
    fn measure(fields: I, n: usize) -> Self {
        let mut it = fields.clone();
        let mut codes = Vec::with_capacity(n.div_ceil(PAGE));
        let mut words = n.div_ceil(PAGE);
        for start in (0..n).step_by(PAGE) {
            let len = (n - start).min(PAGE);
            let mut min = u32::MAX;
            let mut max = 0;
            for _ in 0..len {
                let v = it.next().expect("short CSR section");
                min = min.min(v);
                max = max.max(v);
            }
            let width = u32::BITS - (max - min).leading_zeros();
            debug_assert!(max < 1 << 27);
            codes.push((min << 5) | width);
            words += (len * width as usize).div_ceil(64);
        }
        debug_assert!(it.next().is_none());
        Self {
            fields,
            n,
            codes,
            words,
        }
    }
    fn emit(mut self, out: &mut Vec<u64>) -> usize {
        let start = out.len();
        out.resize(start + self.codes.len(), 0);
        for (page, code) in self.codes.into_iter().enumerate() {
            let at = (out.len() - start) as u32;
            out[start + page] = pair(code, at);
            let base = code >> 5;
            let width = code & 31;
            let mut word = 0u64;
            let mut used = 0;
            for _ in 0..(self.n - page * PAGE).min(PAGE) {
                let v = u64::from(self.fields.next().expect("short CSR payload") - base);
                word |= v << used;
                used += width;
                if used >= 64 {
                    out.push(word);
                    used -= 64;
                    word = if used == 0 { 0 } else { v >> (width - used) };
                }
            }
            if used != 0 {
                out.push(word);
            }
        }
        assert_eq!(out.len() - start, self.words);
        start
    }
}

fn compressed(edges: &[(u32, u32)], ns: usize, heads: &mut [u32]) -> (Vec<u64>, [usize; 3]) {
    let m = edges.len();
    let mut reverse = vec![0u32; m];
    for &(x, y) in edges {
        let next = &mut heads[y as usize];
        reverse[*next as usize] = x;
        *next += 1;
    }
    // Strictly increasing ranks satisfy value[j] >= j. Reset the
    // ordinal at each row, including boundaries within a page.
    let mut start = 0;
    for &end in heads.iter() {
        for (j, x) in reverse[start..end as usize].iter_mut().enumerate() {
            *x -= j as u32;
        }
        start = end as usize;
    }
    let mut next = 0;
    let forward_offsets = edges
        .iter()
        .enumerate()
        .filter_map(move |(i, &(x, _))| {
            if x != next {
                return None;
            }
            next += 1;
            Some(i as u32 - x)
        })
        .chain(std::iter::once((m - ns) as u32));
    let mut row = 0;
    let forward_values = edges.iter().enumerate().map(move |(i, &(x, y))| {
        if i == 0 || edges[i - 1].0 != x {
            row = i;
        }
        y - (i - row) as u32
    });
    // Every row is nonempty, so offset[i] >= i, including the terminal.
    let reverse_offsets = std::iter::once(0).chain(
        heads
            .iter()
            .enumerate()
            .map(|(i, &end)| end - (i + 1) as u32),
    );
    let offsets = Plan::measure(forward_offsets, ns + 1);
    let values = Plan::measure(forward_values, m);
    let backs = Plan::measure(reverse_offsets, heads.len() + 1);
    let labels = Plan::measure(reverse.iter().copied(), m);
    let words = HEADER + offsets.words + values.words + backs.words + labels.words;
    let mut out = Vec::with_capacity(words);
    out.resize(HEADER, 0);
    offsets.emit(&mut out);
    let fv = values.emit(&mut out);
    let ro = backs.emit(&mut out);
    let rv = labels.emit(&mut out);
    assert_eq!(out.len(), words);
    (out, [fv, ro, rv])
}

/// Encode both directions from strictly sorted unique pairs. Every
/// zero-based rank in 0..ns and 0..no must occur at least once.
pub fn encode(pairs: &[(u32, u32)], ns: u32, no: u32, layout: u8) -> Vec<u64> {
    let m = pairs.len();
    assert!((1..=LIMIT).contains(&m) && layout <= 1);
    assert!((1..=m).contains(&(ns as usize)) && (1..=m).contains(&(no as usize)));
    let mut heads = vec![0u32; no as usize];
    let mut last = None;
    for &(x, y) in pairs {
        assert!(x < ns && y < no);
        if let Some((px, py)) = last {
            assert!(
                (x == px && y > py) || x == px + 1,
                "unordered or sparse subjects"
            );
        } else {
            assert_eq!(x, 0);
        }
        heads[y as usize] += 1;
        last = Some((x, y));
    }
    assert_eq!(pairs[m - 1].0 + 1, ns);
    let mut total = 0;
    for p in &mut heads {
        let count = *p;
        assert_ne!(count, 0, "missing object rank");
        *p = total;
        total += count;
    }
    let (mut out, [fv, ro, rv]) = if layout == 0 {
        ordinary(pairs, ns as usize, &mut heads)
    } else {
        compressed(pairs, ns as usize, &mut heads)
    };
    out[0] = MAGIC | (u64::from(layout) << 56);
    out[1] = pair(ns, no);
    out[2] = pair(m as u32, ro as u32);
    out[3] = pair(fv as u32, rv as u32);
    out
}

#[derive(Clone, Copy)]
struct Frame<'a> {
    words: &'a [u64],
    base: u32,
    width: usize,
    mask: u64,
}
impl<'a> Frame<'a> {
    #[inline]
    fn new(a: &'a [u64], page: usize) -> Self {
        let meta = a[page];
        let width = (meta & 31) as usize;
        Self {
            words: &a[(meta >> 32) as usize..],
            base: (meta as u32) >> 5,
            width,
            mask: (1u64 << width) - 1,
        }
    }
    #[inline]
    fn at(self, j: usize) -> u32 {
        if self.width == 0 {
            return self.base;
        }
        let bit = j * self.width;
        let index = bit >> 6;
        let shift = bit & 63;
        let mut value = self.words[index] >> shift;
        if shift + self.width > 64 {
            value |= self.words[index + 1] << (64 - shift);
        }
        self.base + (value & self.mask) as u32
    }
    #[inline]
    fn last_full(self) -> u32 {
        if self.width == 0 {
            self.base
        } else {
            self.base + (self.words[2 * self.width - 1] >> (64 - self.width)) as u32
        }
    }
}

#[derive(Clone, Copy)]
struct Side<'a> {
    offsets: &'a [u64],
    labels: &'a [u64],
    n: u32,
    alphabet: u32,
    packed: bool,
}
impl Side<'_> {
    #[inline]
    fn row(self, x: u32) -> (usize, usize) {
        if x >= self.n {
            return (0, 0);
        }
        let i = x as usize;
        if !self.packed {
            return (
                plain(self.offsets, i) as usize,
                plain(self.offsets, i + 1) as usize,
            );
        }
        let page = i / PAGE;
        let j = i % PAGE;
        let f = Frame::new(self.offsets, page);
        let a = f.at(j);
        let b = if j + 1 == PAGE {
            Frame::new(self.offsets, page + 1).at(0)
        } else {
            f.at(j + 1)
        };
        (i + a as usize, i + 1 + b as usize)
    }

    // The original row start remains the origin for ordinal restoration
    // even in the second lower_bound call of count.
    #[inline]
    fn lower(self, row: usize, mut lo: usize, mut end: usize, t: u32) -> usize {
        if t == 0 || lo == end {
            return lo;
        }
        if t >= self.alphabet {
            return end;
        }
        // A strictly increasing row reaches at least t by ordinal t.
        end = end.min(row + t as usize);
        if end <= lo {
            return lo;
        }
        if !self.packed {
            while lo < end {
                let mid = (lo + end) / 2;
                if plain(self.labels, mid) < t {
                    lo = mid + 1;
                } else {
                    end = mid;
                }
            }
            return lo;
        }

        // All tested frame ends are inside the queried row. Only the last
        // candidate needs an in-frame search, even for straddling rows.
        let mut page = lo / PAGE;
        let mut last = (end - 1) / PAGE;
        while page < last {
            let mid = (page + last) / 2;
            let j = (mid + 1) * PAGE - 1;
            let value = Frame::new(self.labels, mid).last_full() + (j - row) as u32;
            if value < t {
                page = mid + 1;
            } else {
                last = mid;
            }
        }
        let f = Frame::new(self.labels, page);
        let start = page * PAGE;
        lo = lo.max(start);
        end = end.min(start + PAGE);
        let cap = row + t.saturating_sub(f.base) as usize;
        if f.width == 0 {
            return cap.clamp(lo, end);
        }
        if cap <= lo {
            return lo;
        }
        end = end.min(cap);
        while lo < end {
            let mid = (lo + end) / 2;
            if f.at(mid - start) + ((mid - row) as u32) < t {
                lo = mid + 1;
            } else {
                end = mid;
            }
        }
        lo
    }

    #[inline]
    fn emit(self, row: usize, mut i: usize, end: usize, hi: u32, mut f: impl FnMut(u32) -> bool) {
        if !self.packed {
            // One load per complete pair, with constant shifts.
            if i < end && i & 1 != 0 {
                let v = (self.labels[i / 2] >> 32) as u32;
                if v >= hi || !f(v) {
                    return;
                }
                i += 1;
            }
            while i + 1 < end {
                let pair = self.labels[i / 2];
                let a = pair as u32;
                let b = (pair >> 32) as u32;
                if a >= hi || !f(a) || b >= hi || !f(b) {
                    return;
                }
                i += 2;
            }
            if i < end {
                let v = self.labels[i / 2] as u32;
                if v < hi {
                    f(v);
                }
            }
            return;
        }
        while i < end {
            let page = i / PAGE;
            let stop = end.min((page + 1) * PAGE);
            let frame = Frame::new(self.labels, page);
            if frame.width == 0 {
                let a = frame.base + (i - row) as u32;
                let b = a + (stop - i) as u32;
                for value in a..b.min(hi) {
                    if !f(value) {
                        return;
                    }
                }
                if b >= hi {
                    return;
                }
                i = stop;
            } else {
                while i < stop {
                    let v = frame.at(i % PAGE) + (i - row) as u32;
                    if v >= hi || !f(v) {
                        return;
                    }
                    i += 1;
                }
            }
        }
    }
}

/// Immutable view. rev=true selects object to subject. Unknown row
/// ranks and empty half-open ranges produce no neighbors.
pub struct View<'a> {
    sides: [Side<'a>; 2],
    m: u32,
}
impl<'a> View<'a> {
    /// Constant-time header and extent checks on a prevalidated image.
    pub fn new(a: &'a [u64]) -> Self {
        assert!(a.len() >= HEADER);
        let packed = match a[0] {
            MAGIC => false,
            tag if tag == (MAGIC | (1u64 << 56)) => true,
            _ => panic!("unknown CSR format"),
        };
        let (ns, no) = (a[1] as u32, (a[1] >> 32) as u32);
        let m = a[2] as u32;
        assert!((1..=LIMIT).contains(&(m as usize)));
        assert!((1..=m).contains(&ns) && (1..=m).contains(&no));
        let ro = (a[2] >> 32) as usize;
        let fv = a[3] as u32 as usize;
        let rv = (a[3] >> 32) as usize;
        let section = |start: usize, end: usize, count: usize| -> &'a [u64] {
            let words = &a[start..end];
            let needed = if packed {
                let last = (count - 1) / PAGE;
                let tag = words[last];
                let pos = (tag >> 32) as usize;
                assert!(pos > last);
                pos + ((count - last * PAGE) * (tag & 31) as usize).div_ceil(64)
            } else {
                count.div_ceil(2)
            };
            assert_eq!(needed, words.len());
            words
        };
        Self {
            sides: [
                Side {
                    offsets: section(HEADER, fv, ns as usize + 1),
                    labels: section(fv, ro, m as usize),
                    n: ns,
                    alphabet: no,
                    packed,
                },
                Side {
                    offsets: section(ro, rv, no as usize + 1),
                    labels: section(rv, a.len(), m as usize),
                    n: no,
                    alphabet: ns,
                    packed,
                },
            ],
            m,
        }
    }
    #[inline]
    pub fn shape(&self) -> (u32, u32, u32) {
        (self.sides[0].n, self.sides[1].n, self.m)
    }
    #[inline]
    pub fn degree(&self, rev: bool, x: u32) -> u32 {
        let (start, end) = self.sides[rev as usize].row(x);
        (end - start) as u32
    }
    #[inline]
    pub fn count(&self, rev: bool, x: u32, lo: u32, hi: u32) -> u32 {
        let side = self.sides[rev as usize];
        if lo >= hi || lo >= side.alphabet {
            return 0;
        }
        let (start, end) = side.row(x);
        let i = side.lower(start, start, end, lo);
        let j = if hi >= side.alphabet {
            end
        } else {
            // A half-open window contains at most hi-lo distinct ranks.
            side.lower(start, i, end.min(i + (hi - lo) as usize), hi)
        };
        (j - i) as u32
    }
    #[inline]
    pub fn visit(&self, rev: bool, x: u32, lo: u32, hi: u32, f: impl FnMut(u32) -> bool) {
        let side = self.sides[rev as usize];
        if lo >= hi || lo >= side.alphabet {
            return;
        }
        let (start, end) = side.row(x);
        let i = side.lower(start, start, end, lo);
        side.emit(start, i, end, hi, f);
    }
}
