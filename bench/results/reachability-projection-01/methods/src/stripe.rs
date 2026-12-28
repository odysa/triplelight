// Single-home adjacency with bit-sliced labels and a coarse occupancy guide.
// The four-way public API uses zero-based ranks and half-open windows.
const MAGIC: u64 = u64::from_le_bytes(*b"STRIPE01");
const H: usize = 8;
const LIMIT: usize = 100_000_000;
const FLAT: u32 = 1 << 30;
const WIDE: u32 = 1 << 31;
const LOW20: u64 = (1 << 20) - 1;

#[inline]
fn pair(a: u32, b: u32) -> u64 {
    u64::from(a) | (u64::from(b) << 32)
}
#[inline]
fn get32(a: &[u64], i: usize) -> u32 {
    (a[i / 2] >> ((i & 1) * 32)) as u32
}
#[inline]
fn mask(n: usize) -> u64 {
    if n == 64 { u64::MAX } else { (1u64 << n) - 1 }
}
#[inline]
fn read(a: &[u64], i: usize, w: usize) -> u32 {
    if w == 0 {
        return 0;
    }
    let b = i * w;
    let mut v = a[b / 64] >> (b % 64);
    if b % 64 + w > 64 {
        v |= a[b / 64 + 1] << (64 - b % 64);
    }
    (v & mask(w)) as u32
}
fn pack(out: &mut Vec<u64>, n: usize, w: usize, iter: impl Iterator<Item = u32>) {
    if w == 0 {
        return;
    }
    let start = out.len();
    out.resize(start + (n * w).div_ceil(64), 0);
    for (j, x) in iter.enumerate() {
        let b = j * w;
        let v = u64::from(x) & mask(w);
        out[start + b / 64] |= v << (b % 64);
        if b % 64 + w > 64 {
            out[start + b / 64 + 1] |= v >> (64 - b % 64);
        }
    }
}

// Each block of 64 rows is flat, bounded by 4096 slots, or addressed
// explicitly. This bounds direct select even under extreme skew.
fn rows(out: &mut Vec<u64>, offsets: &[u32], m: usize) {
    let n = offsets.len() - 1;
    if n == m {
        return;
    }
    let nw = m.div_ceil(64);
    out.resize(H + nw, 0);
    for &x in &offsets[..n] {
        out[H + x as usize / 64] |= 1u64 << (x % 64);
    }
    let rank = out.len();
    out.resize(rank + nw.div_ceil(2), 0);
    let mut total = 0u32;
    for w in 0..nw {
        out[rank + w / 2] |= u64::from(total) << ((w & 1) * 32);
        total += out[H + w].count_ones();
    }
    let mut table = vec![0u32; n.div_ceil(64)];
    for k in (0..n).step_by(64) {
        let last = (k + 64).min(n);
        let len = offsets[last] - offsets[k];
        let tag = if len == (last - k) as u32 {
            FLAT | offsets[k]
        } else if len > 4096 {
            let pos = table.len() as u32;
            table.extend_from_slice(&offsets[k..last]);
            WIDE | pos
        } else {
            offsets[k]
        };
        table[k / 64] = tag;
    }
    pack(out, table.len(), 32, table.into_iter());
}

fn degrees(out: &mut Vec<u64>, d: &[u32], m: usize) {
    if d.len() == m || d.len() == 1 {
        return;
    }
    let start = out.len();
    out.resize(start + d.len().div_ceil(128), 0);
    for (i, page) in d.chunks(128).enumerate() {
        let low = *page.iter().min().unwrap();
        let high = *page.iter().max().unwrap();
        let w = 32 - (high - low).leading_zeros();
        let at = (out.len() - start) as u32;
        out[start + i] = pair((low << 5) | w, at);
        pack(out, page.len(), w as usize, page.iter().map(|&x| x - low));
    }
}

// Sparse guide page. Values are distances below the last chunk, in
// reverse order. The high part plus ordinal is a strictly increasing
// unary position < 3*k, requiring at most three words for k<=64.
fn sparse_page(out: &mut Vec<u64>, ids: &[u32]) -> u64 {
    let k = ids.len();
    let last = ids[k - 1];
    let span = last - ids[0] + 1;
    let w = (span / k as u32).ilog2() as usize;
    let nw = (((span - 1) >> w) as usize + k).div_ceil(64);
    let at = out.len();
    out.resize(at + nw, 0);
    for (j, &x) in ids.iter().rev().enumerate() {
        let bit = ((last - x) >> w) as usize + j;
        out[at + bit / 64] |= 1u64 << (bit % 64);
    }
    pack(out, k, w, ids.iter().rev().map(|&x| last - x));
    u64::from(last)
        | (((k - 1) as u64) << 20)
        | ((w as u64) << 26)
        | (((nw - 1) as u64) << 31)
        | ((at as u64) << 33)
}

fn guide(out: &mut Vec<u64>, lists: Vec<Vec<u32>>, chunks: usize) {
    let root = out.len();
    out.resize(root + lists.len(), 0);
    for (i, ids) in lists.into_iter().enumerate() {
        let n = ids.len();
        assert!(n > 0 && n <= chunks);
        let entry = if n * 4 >= chunks * 3 {
            0 // scan this bucket's candidate interval without a skip table
        } else if n <= 3 {
            let mut inline = (n as u64) << 60;
            for (j, x) in ids.into_iter().enumerate() {
                inline |= u64::from(x) << (20 * j);
            }
            inline
        } else if n * 4 >= chunks {
            let at = out.len();
            out.resize(at + chunks.div_ceil(64), 0);
            for x in ids {
                out[at + x as usize / 64] |= 1u64 << (x % 64);
            }
            (4u64 << 60) | at as u64
        } else {
            let at = out.len();
            let pages = n.div_ceil(64);
            out.resize(at + pages, 0);
            for (j, page) in ids.chunks(64).enumerate() {
                let meta = sparse_page(out, page);
                out[at + j] = meta;
            }
            (5u64 << 60) | ((pages as u64) << 32) | at as u64
        };
        out[root + i] = entry;
    }
}

/// Dense local domains, unique edges in increasing (S,O) order.
/// Layout 0 chooses the smaller target alphabet, 1 forces SO, 2 forces OS.
pub fn encode(pairs: &[(u32, u32)], ns: u32, no: u32, layout: u8) -> Vec<u64> {
    let m = pairs.len();
    assert!((1..=LIMIT).contains(&m) && layout <= 2);
    assert!((1..=m).contains(&(ns as usize)) && (1..=m).contains(&(no as usize)));
    let os = layout == 2 || layout == 0 && ns < no;
    let (n, t) = if os {
        (no as usize, ns as usize)
    } else {
        (ns as usize, no as usize)
    };
    let mut ends = vec![0u32; n + 1];
    let mut d = vec![0u32; t];
    let mut prev = None;
    for &(s, o) in pairs {
        assert!(s < ns && o < no && prev.is_none_or(|p| p < (s, o)));
        prev = Some((s, o));
        let (a, b) = if os { (o, s) } else { (s, o) };
        ends[a as usize + 1] += 1;
        d[b as usize] += 1;
    }
    assert!(d.iter().all(|&v| v != 0));
    let mut count = 0;
    for p in &mut ends[1..] {
        let k = *p;
        assert_ne!(k, 0);
        *p = count;
        count += k;
    }
    let mut labels = if os { vec![0u32; m] } else { Vec::new() };
    if os {
        for &(s, o) in pairs {
            let p = &mut ends[o as usize + 1];
            labels[*p as usize] = s;
            *p += 1;
        }
    } else {
        for i in 1..n {
            ends[i] = ends[i + 1];
        }
        ends[n] = m as u32;
    }
    let mut out = vec![0; H];
    rows(&mut out, &ends, m);
    drop(ends);
    let dg = out.len();
    degrees(&mut out, &d, m);
    let hot = d.iter().enumerate().max_by_key(|&(_, x)| *x).unwrap().0;
    let mut width = (t - 1).checked_ilog2().map_or(0, |b| b + 1) as usize;
    // An unused aligned prefix names the most frequent label. Its original
    // code becomes unused. When one label is very frequent and there is
    // little code space, grant it a dedicated first plane.
    if width >= 4 && d[hot] as usize * 32 >= m && (1usize << width) - t < (1usize << (width - 2)) {
        width += 1;
    }
    let spare = (1usize << width) - t;
    let skip = if spare >= 2 {
        spare.ilog2() as usize
    } else {
        0
    };
    let alias = ((1usize << width) - (1usize << skip)) as u32;
    drop(d);
    let mut shift = 0;
    while t.div_ceil(1usize << shift) > m.div_ceil(64) {
        shift += 1;
    }
    let chunk = if t > 65536 {
        9
    } else if t > 64 {
        8
    } else {
        7
    };
    let mut lists = vec![Vec::<u32>::new(); t.div_ceil(1 << shift)];
    let data = out.len();
    out.resize(data + m.div_ceil(64) * width, 0);
    for i in 0..m {
        let y = if os { labels[i] } else { pairs[i].1 };
        let id = (i >> chunk) as u32;
        let list = &mut lists[y as usize >> shift];
        if list.last() != Some(&id) {
            list.push(id);
        }
        let mut v = if skip != 0 && y == hot as u32 {
            alias
        } else {
            y
        };
        if width == 0 {
            continue;
        }
        // Keep the leading decision plane contiguous for hot-key scans.
        let stripes = m.div_ceil(64);
        if v & (1 << (width - 1)) != 0 {
            out[data + i / 64] |= 1u64 << (i % 64);
            v ^= 1 << (width - 1);
        }
        let at = data + stripes + (i / 64) * (width - 1);
        while v != 0 {
            let bit = v.trailing_zeros() as usize;
            out[at + bit] |= 1u64 << (i % 64);
            v &= v - 1;
        }
    }
    drop(labels);
    let directory = out.len();
    guide(&mut out, lists, m.div_ceil(1 << chunk));
    out[0] = MAGIC;
    out[1] = pair(ns, no);
    out[2] = pair(m as u32, hot as u32);
    out[3] = u64::from(os)
        | ((width as u64) << 8)
        | ((skip as u64) << 16)
        | ((shift as u64) << 24)
        | ((chunk as u64) << 32);
    out[4] = dg as u64;
    out[5] = data as u64;
    out[6] = directory as u64;
    out[7] = out.len() as u64;
    out.shrink_to_fit();
    out
}

pub struct View<'a> {
    a: &'a [u64],
    n: usize,
    t: usize,
    m: usize,
    os: bool,
    hot: u32,
    width: usize,
    skip: usize,
    shift: usize,
    chunk: usize,
    rank: &'a [u64],
    table: &'a [u64],
    dg: &'a [u64],
    data: &'a [u64],
    directory: &'a [u64],
}
impl<'a> View<'a> {
    /// Expects a previously validated image from encode.
    pub fn new(a: &'a [u64]) -> Self {
        assert_eq!(a[0], MAGIC);
        assert_eq!(a[7] as usize, a.len());
        let config = a[3].to_le_bytes();
        let os = config[0] != 0;
        let (s, o) = (a[1] as u32 as usize, (a[1] >> 32) as usize);
        let (n, t) = if os { (o, s) } else { (s, o) };
        let m = a[2] as u32 as usize;
        let nw = if m == n { 0 } else { m.div_ceil(64) };
        let rank = &a[H + nw..];
        Self {
            a,
            n,
            t,
            m,
            os,
            hot: (a[2] >> 32) as u32,
            width: config[1] as usize,
            skip: config[2] as usize,
            shift: config[3] as usize,
            chunk: config[4] as usize,
            rank,
            table: &rank[nw.div_ceil(2)..],
            dg: &a[a[4] as usize..],
            data: &a[a[5] as usize..],
            directory: &a[a[6] as usize..],
        }
    }
    pub fn shape(&self) -> (u32, u32, u32) {
        (self.a[1] as u32, (self.a[1] >> 32) as u32, self.m as u32)
    }

    #[inline]
    fn begin(&self, x: usize) -> usize {
        if x >= self.n {
            return self.m;
        }
        if self.n == self.m {
            return x;
        }
        let tag = get32(self.table, x / 64);
        if tag & WIDE != 0 {
            return get32(self.table, (tag ^ WIDE) as usize + x % 64) as usize;
        }
        if tag & FLAT != 0 {
            return (tag ^ FLAT) as usize + x % 64;
        }
        if x % 64 == 0 {
            return tag as usize;
        }
        let mut w = tag as usize / 64;
        let mut end = (w + 65).min(self.m.div_ceil(64));
        while w + 1 < end {
            let mid = (w + end) / 2;
            if get32(self.rank, mid) as usize <= x {
                w = mid
            } else {
                end = mid
            }
        }
        let mut j = x as u32 - get32(self.rank, w);
        let mut word = self.a[H + w];
        if word == u64::MAX {
            return w * 64 + j as usize;
        }
        // Binary select is bounded by six popcounts.
        let mut pos = w * 64;
        for b in [32, 16, 8, 4, 2, 1] {
            let c = (word & mask(b)).count_ones();
            if j >= c {
                j -= c;
                word >>= b;
                pos += b;
            }
        }
        pos
    }
    #[inline]
    fn label(&self, i: usize) -> u32 {
        if self.width == 0 {
            return 0;
        }
        let at = self.m.div_ceil(64) + i / 64 * (self.width - 1);
        let mut y = (self.data[i / 64] >> (i % 64)) as u32 & 1;
        for b in (0..self.width - 1).rev() {
            y = (y << 1) | ((self.data[at + b] >> (i % 64)) as u32 & 1);
        }
        if y as usize >= self.t { self.hot } else { y }
    }
    #[inline]
    fn lower(&self, start: usize, mut end: usize, t: u32) -> usize {
        if t as usize >= self.t {
            return end;
        }
        end = end.min(start + t as usize);
        let mut lo = start;
        while lo < end {
            let mid = (lo + end) / 2;
            if self.label(mid) < t {
                lo = mid + 1
            } else {
                end = mid
            }
        }
        lo
    }

    pub fn degree(&self, rev: bool, x: u32) -> u32 {
        let i = x as usize;
        if rev == self.os {
            if i >= self.n {
                return 0;
            }
            return (self.begin(i + 1) - self.begin(i)) as u32;
        }
        if i >= self.t {
            return 0;
        }
        if self.t == self.m {
            return 1;
        }
        if self.t == 1 {
            return self.m as u32;
        }
        let meta = self.dg[i / 128];
        (meta as u32 >> 5)
            + read(
                &self.dg[(meta >> 32) as usize..],
                i % 128,
                (meta & 31) as usize,
            )
    }

    // Visit the coarse guide in increasing order, clipped to [lo,hi).
    // Only the stripe equality mask can prove that a particular label occurs.
    fn chunks(&self, x: u32, lo: usize, hi: usize, mut visit: impl FnMut(usize) -> bool) {
        let meta = self.directory[x as usize >> self.shift];
        let at = meta as u32 as usize;
        match meta >> 60 {
            0 => {
                for c in lo..hi {
                    if !visit(c) {
                        return;
                    }
                }
            }
            k @ 1..=3 => {
                for j in 0..k {
                    let c = ((meta >> (20 * j)) & LOW20) as usize;
                    if c >= hi {
                        return;
                    }
                    if c >= lo && !visit(c) {
                        return;
                    }
                }
            }
            4 => {
                for w in lo / 64..hi.div_ceil(64) {
                    let mut bits = self.a[at + w];
                    if w == lo / 64 {
                        bits &= u64::MAX << (lo % 64);
                    }
                    while bits != 0 {
                        let c = w * 64 + bits.trailing_zeros() as usize;
                        if c >= hi || !visit(c) {
                            return;
                        }
                        bits &= bits - 1;
                    }
                }
            }
            5 => {
                let np = ((meta >> 32) & 0xfff_ffff) as usize;
                let pages = &self.a[at..at + np];
                let first = pages.partition_point(|&p| (p & LOW20) < lo as u64);
                for &p in &pages[first..] {
                    let last = (p & LOW20) as usize;
                    let k = ((p >> 20) & 63) as usize + 1;
                    let width = ((p >> 26) & 31) as usize;
                    let nw = ((p >> 31) & 3) as usize + 1;
                    let body = &self.a[(p >> 33) as usize..];
                    let mut j = k;
                    for w in (0..nw).rev() {
                        let mut bits = body[w];
                        while bits != 0 {
                            let b = 63 - bits.leading_zeros() as usize;
                            bits ^= 1u64 << b;
                            j -= 1;
                            let distance =
                                ((w * 64 + b - j) << width) | read(&body[nw..], j, width) as usize;
                            let c = last - distance;
                            if c >= hi {
                                return;
                            }
                            if c >= lo && !visit(c) {
                                return;
                            }
                        }
                    }
                }
            }
            _ => unreachable!(),
        }
    }
    fn matches(&self, x: u32, lo: u32, hi: u32, mut consume: impl FnMut(usize, u64) -> bool) {
        let start = self.begin(lo as usize);
        let end = self.begin(hi as usize);
        if start >= end {
            return;
        }
        let skip = if x == self.hot { self.skip } else { 0 };
        let needle = if skip > 0 { u32::MAX } else { x };
        let stride = 1usize << (self.chunk - 6);
        self.chunks(x, start >> self.chunk, end.div_ceil(1 << self.chunk), |c| {
            let first = (c * stride).max(start / 64);
            let past = ((c + 1) * stride).min(end.div_ceil(64));
            for w in first..past {
                let mut bits = u64::MAX;
                if w == start / 64 {
                    bits <<= start % 64;
                }
                if w == (end - 1) / 64 {
                    bits &= mask((end - 1) % 64 + 1);
                }
                if self.width != 0 {
                    let high = self.width - 1;
                    let plane = self.data[w];
                    bits &= if needle & (1 << high) != 0 {
                        plane
                    } else {
                        !plane
                    };
                    if bits == 0 {
                        continue;
                    }
                    let at = self.m.div_ceil(64) + w * high;
                    for b in (skip..high).rev() {
                        let plane = self.data[at + b];
                        bits &= if needle & (1 << b) != 0 {
                            plane
                        } else {
                            !plane
                        };
                        if bits == 0 {
                            break;
                        }
                    }
                }
                if bits != 0 && !consume(w, bits) {
                    return false;
                }
            }
            true
        });
    }
    pub fn count(&self, rev: bool, x: u32, lo: u32, hi: u32) -> u32 {
        if lo >= hi {
            return 0;
        }
        if rev == self.os {
            if x as usize >= self.n || lo as usize >= self.t {
                return 0;
            }
            let a = self.begin(x as usize);
            let b = self.begin(x as usize + 1);
            return (self.lower(a, b, hi) - self.lower(a, b, lo)) as u32;
        }
        if x as usize >= self.t || lo as usize >= self.n {
            return 0;
        }
        if lo == 0 && hi as usize >= self.n {
            return self.degree(rev, x);
        }
        let mut count = 0;
        self.matches(x, lo, hi, |_, bits| {
            count += bits.count_ones();
            true
        });
        count
    }
    pub fn visit(&self, rev: bool, x: u32, lo: u32, hi: u32, mut f: impl FnMut(u32) -> bool) {
        if lo >= hi {
            return;
        }
        if rev == self.os {
            if x as usize >= self.n || lo as usize >= self.t {
                return;
            }
            let a = self.begin(x as usize);
            let b = self.begin(x as usize + 1);
            for i in self.lower(a, b, lo)..b {
                let v = self.label(i);
                if v >= hi || !f(v) {
                    return;
                }
            }
            return;
        }
        if x as usize >= self.t || lo as usize >= self.n {
            return;
        }
        self.matches(x, lo, hi, |w, mut bits| {
            let (origin, starts) = if self.n == self.m {
                ((w * 64) as u32, u64::MAX)
            } else {
                (get32(self.rank, w), self.a[H + w])
            };
            while bits != 0 {
                let j = bits.trailing_zeros() as usize;
                let y = origin + (starts & mask(j + 1)).count_ones() - 1;
                if !f(y) {
                    return false;
                }
                bits &= bits - 1;
            }
            true
        });
    }
}
