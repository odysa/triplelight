// Single wavelet matrix per complete dense nonempty relation.
// Little endian words with EW1, flags (OS, repeats), m, ns, no in the header.
// A packed row boundary precedes all planes. Each plane contains u64 bits,
// cumulative u32 samples every 256 bits, and for m < 2^24 a 128-bit head
// population in the spare high byte of each sample. All padding is zero.

const MAGIC: u64 = 0x0031_5745;
const OS: u64 = 1 << 24;
const REPEAT: u64 = 1 << 25;
const HEADER: usize = 2;
const BLOCK: usize = 256;
const HALF: usize = 128;
const SHORT: u32 = 1 << 24;

#[inline]
fn read(a: &[u64], i: usize) -> u64 {
    u64::from_le(a[i])
}

#[inline]
fn field(a: &[u64], i: usize, narrow: bool) -> u32 {
    if narrow {
        (read(a, i / 4) >> ((i & 3) * 16)) as u16 as u32
    } else {
        (read(a, i / 2) >> ((i & 1) * 32)) as u32
    }
}

// Write each lane into a zeroed destination exactly once.
#[inline]
fn put(a: &mut [u64], i: usize, value: u32, narrow: bool) {
    let slots = if narrow { 4 } else { 2 };
    debug_assert!(!narrow || value <= u16::MAX as u32);
    a[i / slots] |= (u64::from(value) << ((i % slots) * (64 / slots))).to_le();
}

#[derive(Clone, Copy)]
struct Shape {
    ns: u32,
    no: u32,
    m: u32,
    os: bool,
    repeats: bool,
}
impl Shape {
    fn check(self) {
        assert!(self.ns > 0 && self.no > 0);
        assert!(self.m >= self.ns.max(self.no));
        assert!(u64::from(self.m) <= u64::from(self.ns) * u64::from(self.no));
    }
    fn roots(self) -> u32 {
        if self.os { self.no } else { self.ns }
    }
    fn labels(self) -> u32 {
        if self.os { self.ns } else { self.no }
    }
    fn orient(self, s: u32, o: u32) -> (u32, u32) {
        if self.os { (o, s) } else { (s, o) }
    }
    fn height(self) -> usize {
        (32 - (self.labels() - 1).leading_zeros()) as usize
    }
    fn narrow(self) -> bool {
        self.repeats && self.roots() <= 65536
    }
    fn boundary_words(self) -> usize {
        if self.repeats {
            let d = (self.m - self.roots()) as usize;
            d.div_ceil(if self.narrow() { 4 } else { 2 })
        } else {
            (self.roots() as usize + 1).div_ceil(2)
        }
    }
    fn bits(self) -> usize {
        (self.m as usize).div_ceil(64)
    }
    fn stride(self) -> usize {
        self.bits() + (self.m as usize).div_ceil(BLOCK * 2)
    }
    fn words(self) -> usize {
        HEADER + self.boundary_words() + self.height() * self.stride()
    }
    fn choose(ns: u32, no: u32, m: u32, layout: u8) -> Self {
        let so = Self {
            ns,
            no,
            m,
            os: false,
            repeats: false,
        };
        so.check();
        let os = Self { os: true, ..so };
        let mut pick = match layout {
            0 | 3 if os.words() < so.words() => os,
            0 | 1 | 3 => so,
            2 => os,
            _ => panic!("unknown edge layout"),
        };
        if layout == 0 {
            for axis in [so, os] {
                let candidate = Self {
                    repeats: true,
                    ..axis
                };
                if candidate.words() < pick.words() {
                    pick = candidate;
                }
            }
        }
        pick
    }
    fn write(self, a: &mut [u64]) {
        let flags = (if self.os { OS } else { 0 }) | (if self.repeats { REPEAT } else { 0 });
        a[0] = (MAGIC | flags | (u64::from(self.m) << 32)).to_le();
        a[1] = (u64::from(self.ns) | (u64::from(self.no) << 32)).to_le();
    }
    fn open(a: &[u64]) -> Self {
        assert!(a.len() >= HEADER);
        let (head, dims) = (read(a, 0), read(a, 1));
        assert_eq!(head & (u32::MAX as u64 & !(OS | REPEAT)), MAGIC);
        let shape = Self {
            ns: dims as u32,
            no: (dims >> 32) as u32,
            m: (head >> 32) as u32,
            os: head & OS != 0,
            repeats: head & REPEAT != 0,
        };
        shape.check();
        assert_eq!(a.len(), shape.words());
        shape
    }
}

// Stable grouping preserves strict neighbor order in either orientation.
fn group(pairs: &[(u32, u32)], shape: Shape, boundary: &mut [u64]) -> Vec<u32> {
    let mut cursors = vec![0u32; shape.roots() as usize];
    let mut support = vec![0u64; (shape.labels() as usize).div_ceil(64)];
    for (i, &(s, o)) in pairs.iter().enumerate() {
        assert!(s < shape.ns && o < shape.no);
        assert!(i == 0 || pairs[i - 1] < (s, o));
        let (x, y) = shape.orient(s, o);
        cursors[x as usize] += 1;
        support[(y / 64) as usize] |= 1u64 << (y & 63);
    }
    assert_eq!(
        support.iter().map(|a| a.count_ones()).sum::<u32>(),
        shape.labels()
    );
    drop(support);
    let mut start = 0u32;
    for (x, cursor) in cursors.iter_mut().enumerate() {
        let len = *cursor;
        assert!(len > 0);
        *cursor = start;
        if shape.repeats {
            let first = start as usize - x;
            for i in first..first + (len - 1) as usize {
                put(boundary, i, x as u32, shape.narrow());
            }
        } else {
            put(boundary, x, start, false);
        }
        start += len;
    }
    if !shape.repeats {
        put(boundary, cursors.len(), start, false);
    }
    if shape.height() == 0 {
        return Vec::new();
    }
    let mut labels = vec![0u32; pairs.len()];
    for &(s, o) in pairs {
        let (x, y) = shape.orient(s, o);
        let i = &mut cursors[x as usize];
        labels[*i as usize] = y;
        *i += 1;
    }
    labels
}

fn paint(out: &mut [u64], labels: &[u32], shift: usize, short: bool) -> u32 {
    let (bits, samples) = out.split_at_mut(labels.len().div_ceil(64));
    let mut ones = 0u32;
    for (b, block) in labels.chunks(BLOCK).enumerate() {
        let mut head = 0;
        for (w, chunk) in block.chunks(64).enumerate() {
            let mut word = 0u64;
            for (j, &label) in chunk.iter().enumerate() {
                word |= u64::from((label >> shift) & 1) << j;
            }
            bits[4 * b + w] = word.to_le();
            let weight = word.count_ones();
            ones += weight;
            if w < 2 {
                head += weight;
            }
        }
        let code = if short { (head << 24) | ones } else { ones };
        put(samples, b, code, false);
    }
    ones
}

/// Encode dense, nonempty, lexicographically sorted, distinct (s,o) pairs.
/// Layout 0 minimizes total image bytes. Layouts 1 and 2 force SO and OS
/// pointers. Layout 3 minimizes over pointers. Ties prefer pointers, then SO.
pub fn encode(pairs: &[(u32, u32)], ns: u32, no: u32, layout: u8) -> Vec<u64> {
    let m = u32::try_from(pairs.len()).expect("edge count exceeds u32");
    let shape = Shape::choose(ns, no, m, layout);
    let mut image = vec![0u64; shape.words()];
    shape.write(&mut image);
    let (boundary, planes) = image[HEADER..].split_at_mut(shape.boundary_words());
    let mut seq = group(pairs, shape, boundary);
    let mut next = vec![0u32; if shape.height() > 1 { pairs.len() } else { 0 }];
    for (j, out) in planes.chunks_exact_mut(shape.stride()).enumerate() {
        let shift = shape.height() - 1 - j;
        let ones = paint(out, &seq, shift, m < SHORT);
        if shift != 0 {
            let mut cursor = [0usize, (m - ones) as usize];
            for &value in &seq {
                let p = &mut cursor[((value >> shift) & 1) as usize];
                next[*p] = value;
                *p += 1;
            }
            std::mem::swap(&mut seq, &mut next);
        }
    }
    image
}

#[derive(Clone, Copy)]
struct Boundary<'a> {
    a: &'a [u64],
    shape: Shape,
}
impl Boundary<'_> {
    // Root x starts after x mandatory positions plus all extras below x.
    fn offset(self, x: u32) -> u32 {
        if !self.shape.repeats {
            return field(self.a, x as usize, false);
        }
        if x == 0 {
            return 0;
        }
        let n = self.shape.roots();
        if x == n {
            return self.shape.m;
        }
        let (mut l, mut r) = (0, self.shape.m - n);
        while l < r {
            let i = l + (r - l) / 2;
            if field(self.a, i as usize, self.shape.narrow()) < x {
                l = i + 1;
            } else {
                r = i;
            }
        }
        x + l
    }
    // Extra i appears at X[i]+i+1. These positions are strictly increasing.
    // Subtract the number of extras through position p to recover its root.
    fn row(self, p: u32) -> u32 {
        let n = self.shape.roots();
        if self.shape.repeats {
            let (mut l, mut r) = (0, (self.shape.m - n).min(p));
            while l < r {
                let i = l + (r - l) / 2;
                if field(self.a, i as usize, self.shape.narrow()) < p - i {
                    l = i + 1;
                } else {
                    r = i;
                }
            }
            p - l
        } else {
            let (mut l, mut r) = (0, n);
            while l < r {
                let i = l + (r - l) / 2;
                if field(self.a, i as usize + 1, false) <= p {
                    l = i + 1;
                } else {
                    r = i;
                }
            }
            l
        }
    }
}

#[derive(Clone, Copy)]
struct Plane<'a> {
    bits: &'a [u64],
    samples: &'a [u64],
    m: u32,
    short: bool,
}
impl Plane<'_> {
    fn blocks(self) -> usize {
        (self.m as usize).div_ceil(BLOCK)
    }
    fn sample(self, b: usize) -> u32 {
        field(self.samples, b, false)
    }
    fn ones_through(self, b: usize) -> u32 {
        let code = self.sample(b);
        if self.short { code & (SHORT - 1) } else { code }
    }
    fn zeros(self) -> u32 {
        self.m - self.ones_through(self.blocks() - 1)
    }
    fn bit(self, p: u32) -> u32 {
        ((read(self.bits, (p / 64) as usize) >> (p & 63)) & 1) as u32
    }

    // Number of ones in [0,p). Never read the word following a full tail.
    fn rank(self, p: u32) -> u32 {
        if p == self.m {
            return self.ones_through(self.blocks() - 1);
        }
        let p = p as usize;
        let b = p / BLOCK;
        let mut rank = if b == 0 { 0 } else { self.ones_through(b - 1) };
        let mut start = b * 4;
        if self.short && p % BLOCK >= HALF {
            rank += self.sample(b) >> 24;
            start += 2;
        }
        for i in start..p / 64 {
            rank += read(self.bits, i).count_ones();
        }
        if p % 64 != 0 {
            rank += (read(self.bits, p / 64) & ((1u64 << (p % 64)) - 1)).count_ones();
        }
        rank
    }
    fn through(self, bit: u32, b: usize) -> u32 {
        let ones = self.ones_through(b);
        if bit != 0 {
            ones
        } else {
            ((b + 1) * BLOCK).min(self.m as usize) as u32 - ones
        }
    }

    // Selects for one fixed label increase strictly at every level. First use
    // searches all checkpoints. Thereafter gallop from the last matching block.
    fn locate(self, bit: u32, k: u32, last: &mut u32) -> usize {
        let (mut l, mut r) = (0usize, self.blocks());
        if *last != u32::MAX {
            l = *last as usize;
            if self.through(bit, l) > k {
                return l;
            }
            l += 1;
            let mut step = 1;
            while l + step < r && self.through(bit, l + step - 1) <= k {
                l += step;
                step *= 2;
            }
            r = r.min(l + step);
        }
        while l < r {
            let mid = l + (r - l) / 2;
            if self.through(bit, mid) <= k {
                l = mid + 1;
            } else {
                r = mid;
            }
        }
        *last = l as u32;
        l
    }
    fn select(self, bit: u32, mut k: u32, last: &mut u32) -> u32 {
        let b = self.locate(bit, k, last);
        if b > 0 {
            k -= self.through(bit, b - 1);
        }
        let mut start = 4 * b;
        let mut end = (start + 4).min(self.bits.len());
        if self.short && end > start + 2 {
            let head = self.sample(b) >> 24;
            let first = if bit == 0 { HALF as u32 - head } else { head };
            if k < first {
                end = start + 2;
            } else {
                k -= first;
                start += 2;
            }
        }
        for w in start..end {
            let word = self.selected_word(bit, w);
            let weight = word.count_ones();
            if k < weight {
                return (w * 64) as u32 + select_word(word, k);
            }
            k -= weight;
        }
        unreachable!("invalid edge select")
    }
}
fn select_word(mut word: u64, mut k: u32) -> u32 {
    if k == 0 {
        return word.trailing_zeros();
    }
    let mut base = 0;
    for span in [32u32, 16, 8] {
        let before = (word & ((1u64 << span) - 1)).count_ones();
        if before <= k {
            word >>= span;
            base += span;
            k -= before;
        }
    }
    for _ in 0..k {
        word &= word - 1;
    }
    base + word.trailing_zeros()
}

/// Borrowed reader. Opening and querying allocate no heap memory.
#[derive(Clone, Copy)]
pub struct View<'a> {
    boundary: Boundary<'a>,
    planes: &'a [u64],
}
impl<'a> View<'a> {
    /// Open trusted immutable encoder output. Checks framing and length only.
    pub fn new(a: &'a [u64]) -> Self {
        let shape = Shape::open(a);
        let (a, planes) = a[HEADER..].split_at(shape.boundary_words());
        Self {
            boundary: Boundary { a, shape },
            planes,
        }
    }
    /// (subject count, object count, pair count, physically OS, uses repeats)
    pub fn shape(&self) -> (u32, u32, u32, bool, bool) {
        let s = self.boundary.shape;
        (s.ns, s.no, s.m, s.os, s.repeats)
    }
    fn plane(&self, j: usize) -> Plane<'_> {
        let s = self.boundary.shape;
        let stride = s.stride();
        let (bits, samples) = self.planes[j * stride..(j + 1) * stride].split_at(s.bits());
        Plane {
            bits,
            samples,
            m: s.m,
            short: s.m < SHORT,
        }
    }
    fn less(&self, bound: u32, mut l: u32, mut r: u32) -> u32 {
        let s = self.boundary.shape;
        if bound == 0 {
            return 0;
        }
        if bound >= s.labels() {
            return r - l;
        }
        let h = s.height();
        let mut less = 0;
        for j in 0..h {
            if l == r {
                break;
            }
            let plane = self.plane(j);
            let (a, b) = (plane.rank(l), plane.rank(r));
            if (bound >> (h - 1 - j)) & 1 != 0 {
                less += (r - l) - (b - a);
                let z = plane.zeros();
                l = z + a;
                r = z + b;
            } else {
                l -= a;
                r -= b;
            }
        }
        less
    }

    // A direct row is sorted at the top. Inverse matches are contiguous at
    // the bottom after taking the exact label path through a root interval.
    fn span(&self, rev: bool, x: u32, lo: u32, hi: u32) -> (u32, u32) {
        let s = self.boundary.shape;
        let (roots, labels) = if rev { (s.no, s.ns) } else { (s.ns, s.no) };
        let hi = hi.min(labels);
        if x >= roots || lo >= hi {
            return (0, 0);
        }
        if rev == s.os {
            let l = self.boundary.offset(x);
            let r = self.boundary.offset(x + 1);
            return (l + self.less(lo, l, r), l + self.less(hi, l, r));
        }
        let mut l = self.boundary.offset(lo);
        let mut r = self.boundary.offset(hi);
        let h = s.height();
        for j in 0..h {
            if l == r {
                break;
            }
            let plane = self.plane(j);
            let (a, b) = (plane.rank(l), plane.rank(r));
            if (x >> (h - 1 - j)) & 1 != 0 {
                let z = plane.zeros();
                l = z + a;
                r = z + b;
            } else {
                l -= a;
                r -= b;
            }
        }
        (l, r)
    }
    /// Full degree. A root outside its local domain has no neighbors.
    pub fn degree(&self, rev: bool, x: u32) -> u32 {
        self.count(rev, x, 0, u32::MAX)
    }
    /// Count neighbors in [lo,hi). Neither path decodes matching labels.
    pub fn count(&self, rev: bool, x: u32, lo: u32, hi: u32) -> u32 {
        let (l, r) = self.span(rev, x, lo, hi);
        r - l
    }
    fn access(&self, mut p: u32) -> u32 {
        let mut value = 0;
        for j in 0..self.boundary.shape.height() {
            let plane = self.plane(j);
            let bit = plane.bit(p);
            value = (value << 1) | bit;
            let rank = plane.rank(p);
            p = if bit == 0 {
                p - rank
            } else {
                plane.zeros() + rank
            };
        }
        value
    }
    /// Visit ascending local ranks. True rev binds an object. Stop immediately
    /// when f returns false. A one-hit callback implements inclusive seek.
    pub fn scalar(&self, rev: bool, x: u32, lo: u32, hi: u32, mut f: impl FnMut(u32) -> bool) {
        let (l, r) = self.span(rev, x, lo, hi);
        if l == r {
            return;
        }
        let shape = self.boundary.shape;
        if rev == shape.os {
            for p in l..r {
                if !f(self.access(p)) {
                    return;
                }
            }
        } else {
            // A single label path for the entire interval. One u32 finger per
            // level, with stack space for all 32 possible levels.
            let h = shape.height();
            let mut last = [u32::MAX; 32];
            for p in l..r {
                let mut i = p;
                for (shift, hint) in last[..h].iter_mut().enumerate() {
                    let plane = self.plane(h - 1 - shift);
                    let bit = (x >> shift) & 1;
                    let k = if bit == 0 { i } else { i - plane.zeros() };
                    i = plane.select(bit, k, hint);
                }
                if !f(self.boundary.row(i)) {
                    return;
                }
            }
        }
    }
    pub fn visit(&self, rev: bool, x: u32, lo: u32, hi: u32, mut f: impl FnMut(u32) -> bool) {
        let (l, r) = self.span(rev, x, lo, hi);
        if l == r {
            return;
        }
        let shape = self.boundary.shape;
        if rev == shape.os {
            for p in l..r {
                if !f(self.access(p)) {
                    return;
                }
            }
        } else {
            // The first result follows the scalar path. No batch or later
            // result is touched if its callback stops the stream.
            let h = shape.height();
            let mut hints = [u32::MAX; 32];
            let mut p = l;
            for (shift, hint) in hints[..h].iter_mut().enumerate() {
                let plane = self.plane(h - 1 - shift);
                let bit = (x >> shift) & 1;
                let k = if bit == 0 { p } else { p - plane.zeros() };
                p = plane.select(bit, k, hint);
            }
            let root = self.boundary.row(p);
            if !f(root) || l + 1 == r {
                return;
            }
            self.reverse_tail(x, l + 1..r, &mut hints[..h], (p, root), &mut f);
        }
    }
}

// Cursor-local upper bound search over [lo,hi). The sentinel hi is never read.
// Galloping probes first exploit a nearby hit. Binary search closes the gap.
#[inline]
fn frontier(mut lo: u32, mut hi: u32, before: impl Fn(u32) -> bool) -> u32 {
    let mut step = 1u32;
    while lo < hi {
        let end = lo + step.min(hi - lo);
        if !before(end - 1) {
            hi = end - 1;
            break;
        }
        lo = end;
        step = step.saturating_mul(2);
    }
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if before(mid) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    lo
}

impl Boundary<'_> {
    // Valid only for successive matches of a fixed label. Distinct pairs and
    // the stable wavelet partition imply strictly increasing physical roots.
    #[inline]
    fn row_after(self, p: u32, prev_p: u32, prev_x: u32) -> u32 {
        debug_assert!(prev_x <= prev_p && prev_p < p);
        let n = self.shape.roots();
        if n == self.shape.m {
            return p;
        }
        let first = prev_x + 1;
        let skipped = prev_p - prev_x;
        if p == prev_p + 1 {
            return first;
        }
        if self.shape.repeats {
            // At least skipped extras are behind us. There can be at most
            // p-first extras through p, including those already skipped.
            let end = (self.shape.m - n).min(p - first);
            let narrow = self.shape.narrow();
            p - frontier(skipped, end, |i| field(self.a, i as usize, narrow) < p - i)
        } else {
            let end = (n - 1).min(p - skipped);
            frontier(first, end, |x| field(self.a, x as usize + 1, false) <= p)
        }
    }
}

const LIFT_BATCH: usize = 64;

// Remap the sorted positions below end by translation. The input and result
// may overlap numerically. Only the untouched suffix is interpreted as ranks.
#[inline]
fn translate(pos: &mut [u32], mut i: usize, start: u32, end: u32, dest: u32) -> usize {
    while i < pos.len() && pos[i] < end {
        pos[i] = dest + (pos[i] - start);
        i += 1;
    }
    i
}

// All still-unmapped ranks below end belong to this word. Consecutive ranks
// require only a trailing-zero count and removal of the lowest set bit.
#[inline]
fn lift_word(
    pos: &mut [u32],
    mut i: usize,
    mut rank: u32,
    end: u32,
    dest: u32,
    mut mask: u64,
) -> usize {
    let first = mask.trailing_zeros();
    if first + (end - rank) + mask.leading_zeros() == 64 {
        return translate(pos, i, rank, end, dest + first);
    }
    while i < pos.len() && pos[i] < end {
        let want = pos[i];
        let skip = want - rank;
        if skip >= 4 {
            mask &= u64::MAX << select_word(mask, skip);
        } else {
            for _ in 0..skip {
                mask &= mask - 1;
            }
        }
        pos[i] = dest + mask.trailing_zeros();
        mask &= mask - 1;
        rank = want + 1;
        i += 1;
    }
    i
}

impl Plane<'_> {
    #[inline]
    fn selected_word(self, bit: u32, w: usize) -> u64 {
        let word = read(self.bits, w);
        if bit != 0 {
            return word;
        }
        let valid = (self.m as usize - w * 64).min(64);
        !word & (u64::MAX >> (64 - valid))
    }

    // Stable partition places the bit-one interval after all zeros. Input
    // positions are absolute child coordinates in that interval or the zero
    // interval. Output positions are absolute parent coordinates, still sorted.
    fn lift(self, bit: u32, pos: &mut [u32], hint: &mut u32) {
        let shift = if bit == 0 { 0 } else { self.zeros() };
        if pos.len() == 1 {
            pos[0] = self.select(bit, pos[0] - shift, hint);
            return;
        }
        let mut i = 0;
        while i < pos.len() {
            let b = self.locate(bit, pos[i] - shift, hint);
            let mut rank = shift + if b == 0 { 0 } else { self.through(bit, b - 1) };
            let limit = shift + self.through(bit, b);
            debug_assert!(rank <= pos[i] && pos[i] < limit);
            let base = (b * BLOCK) as u32;
            if limit - rank == (self.m - base).min(BLOCK as u32) {
                i = translate(pos, i, rank, limit, base);
                continue;
            }
            let mut start = 4 * b;
            let end = (start + 4).min(self.bits.len());
            if self.short && end > start + 2 {
                let ones = self.sample(b) >> 24;
                let head = if bit == 0 { HALF as u32 - ones } else { ones };
                if pos[i] >= rank + head {
                    start += 2;
                    rank += head;
                }
            }
            for w in start..end {
                let mask = self.selected_word(bit, w);
                let through = rank + mask.count_ones();
                if pos[i] < through {
                    i = lift_word(pos, i, rank, through, (64 * w) as u32, mask);
                    if i == pos.len() || pos[i] >= limit {
                        break;
                    }
                }
                rank = through;
            }
        }
    }
}

impl View<'_> {
    // Keep the fixed-size working buffer outside the first-hit path. Once
    // resumed, at most LIFT_BATCH-1 later physical positions are prepared.
    // Roots are resolved individually, immediately before each callback.
    #[inline(never)]
    fn reverse_tail(
        &self,
        x: u32,
        range: std::ops::Range<u32>,
        hints: &mut [u32],
        mut prev: (u32, u32),
        f: &mut impl FnMut(u32) -> bool,
    ) {
        if hints.is_empty() {
            // Singleton label alphabet and complete support imply one
            // physical occurrence per root. Its position is its root.
            for p in range {
                if !f(p) {
                    return;
                }
            }
            return;
        }
        let mut batch = [0u32; LIFT_BATCH];
        let h = hints.len();
        let mut next = range.start;
        while next < range.end {
            let take = (range.end - next).min(LIFT_BATCH as u32);
            let pos = &mut batch[..take as usize];
            for (i, value) in pos.iter_mut().enumerate() {
                *value = next + i as u32;
            }
            for (shift, hint) in hints.iter_mut().enumerate() {
                let plane = self.plane(h - 1 - shift);
                plane.lift((x >> shift) & 1, pos, hint);
            }
            for &p in pos.iter() {
                let root = self.boundary.row_after(p, prev.0, prev.1);
                if !f(root) {
                    return;
                }
                prev = (p, root);
            }
            next += take;
        }
    }
}
