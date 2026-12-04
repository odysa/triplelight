//! `TAG_DELTA` (next-gen L2, #183/#177): a fourth v6 block layout for triple orders whose second and third columns
//! are sorted inside their group (pso, pos, osp). Generation-7 triple indexes write it on pso and osp (L2 gate arm
//! DE, Kaiming #177 9c906a17: pos stays v6 after round 6); `v6::Layout` dispatches to it by tag.
//!
//! The study (`notes/index143/l2width/`, #177 d8c9ceb6) found that coding a sorted column as gaps inside its group,
//! with a few patched exceptions, makes pso/pos/osp 23-39% smaller than v6, while fixed-position per-group bases give
//! 0-10%. The price: a seek decodes one run's column by prefix sum instead of a binary search on packed bits.
//!
//! Layout (all integers little-endian, every packed section byte-aligned):
//! - `[0]` tag 3; `[1..3]` run count `R` (u16); `[3..12]` column 0's run values header (base u64, width u8);
//!   `[12]` run starts width. Column 0 is always a run table (as `TAG_RUNS`).
//! - Per column 1 and 2, a kind byte then its header:
//!   - `KIND_FOR` (0): base u64, flag u8 (width | `ROTATED`): today's v6 column;
//!   - `KIND_DELTA` (1): firsts base u64, firsts width u8, gap width u8, exception count `E` u16; column 2 also a
//!     group-offset width u8. A group is a run of column 0 (for column 1) or of columns 0-1 (for column 2); the
//!     column is sorted inside it. Each group's first value is in `firsts`; every other row stores `value - previous`
//!     in `gap width` bits, or 0 plus an exception `(row u8, gap u64)` when the gap is wider. Group-start rows store 0.
//!     Column 2 also keeps, per run of column 0, the index of that run's first column-2 group (`group offsets`), so a
//!     seek inside one run finds its firsts without decoding the rows before it.
//! - Packed, in order: run values (R), run starts (R); then per column 1, 2: FOR: the rows; DELTA: firsts (G), gaps
//!   (rows), [column 2: group offsets (R)], exception rows (E x 8 bits), exception gaps (E x 64 bits).
//!
//! Reading: a scan is one pass per column (prefix sums restart at each group); a seek binary-searches the run table,
//! decodes column 1 of that one run (at most 256 rows) onto the stack, binary-searches it, then does the same for
//! column 2 inside the matching (column 0, column 1) group. Everything is allocation-free except the output `Vec`.
use std::io::{self, ErrorKind};

pub(crate) const TAG_DELTA: u8 = 3;
const KIND_FOR: u8 = 0;
const KIND_DELTA: u8 = 1;
const ROTATED: u8 = 0x80;
const TAG_BITS: u32 = 4;
const MAX_ROWS: usize = 256;
/// One exception costs its row (1 byte) and its gap (8 bytes).
const EXC_BYTES: usize = 9;

fn invalid(m: &'static str) -> io::Error { io::Error::new(ErrorKind::InvalidData, m) }
fn bw(x: u64) -> u8 { (64 - x.leading_zeros()) as u8 }
fn rot(v: u64, r: bool) -> u64 { if r { v.rotate_left(TAG_BITS) } else { v } }
fn unrot(v: u64, r: bool) -> u64 { if r { v.rotate_right(TAG_BITS) } else { v } }

/// A packed section: where its bytes start, its width, its base.
#[derive(Clone, Copy, Debug, Default)]
struct Packed { at: u32, width: u8, base: u64 }
impl Packed {
    fn len(&self, values: usize) -> usize { (values * self.width as usize).div_ceil(8) }
    #[inline(always)]
    fn raw(&self, b: &[u8], i: usize) -> u64 {
        if self.width == 0 { return 0 }
        let bit = i * self.width as usize;
        let at = self.at as usize + bit / 8;
        let v = match b.get(at..at + 16) {
            Some(w) => u128::from_le_bytes(w.try_into().unwrap()),
            None => { let mut buf = [0u8; 16]; buf[..b.len() - at].copy_from_slice(&b[at..]); u128::from_le_bytes(buf) }
        } >> (bit % 8);
        (v as u64) & (u64::MAX >> (64 - self.width))
    }
    #[inline(always)]
    fn get(&self, b: &[u8], i: usize) -> u64 { self.base.wrapping_add(self.raw(b, i)) }
    /// `raw` for a width of 1-56 bits, from one 8-byte load (the common gap widths; #177 cheaper delta decode).
    #[inline(always)]
    fn raw_narrow(&self, b: &[u8], i: usize) -> u64 {
        let bit = i * self.width as usize;
        let at = self.at as usize + bit / 8;
        let v = match b.get(at..at + 8) {
            Some(w) => u64::from_le_bytes(w.try_into().unwrap()),
            None => { let tail = b.get(at..).unwrap_or(&[]); let mut buf = [0u8; 8]; buf[..tail.len()].copy_from_slice(tail); u64::from_le_bytes(buf) }
        } >> (bit % 8);
        v & (u64::MAX >> (64 - self.width))
    }
}

#[derive(Clone, Copy, Debug)]
enum Column {
    For { p: Packed, rotated: bool },
    /// `goff`: column 2 only (`width` 0 and unused for column 1).
    Delta { firsts: Packed, groups: u16, gaps: Packed, exc: u16, exc_rows: u32, exc_vals: u32, goff: Packed },
}

/// Parsed `TAG_DELTA` block: `Copy`, so a cache keeps it beside the bytes as it does v6's `Layout`.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Layout { rows: u16, len: u32, runs: u16, vals: Packed, starts: Packed, cols: [Column; 2] }

fn rd<const K: usize>(b: &[u8], at: usize) -> io::Result<[u8; K]> {
    b.get(at..at + K).map(|s| s.try_into().unwrap()).ok_or_else(|| invalid("delta block: truncated header"))
}

impl Layout {
    pub(crate) fn parse(b: &[u8], rows: usize) -> io::Result<Self> {
        if rows == 0 || rows > MAX_ROWS { return Err(invalid("delta block: invalid row count")) }
        if b.len() > u32::MAX as usize { return Err(invalid("delta block: too large")) }
        if b.first() != Some(&TAG_DELTA) { return Err(invalid("delta block: wrong tag")) }
        let runs = u16::from_le_bytes(rd(b, 1)?) as usize;
        if runs == 0 || runs > rows { return Err(invalid("delta block: invalid run count")) }
        let vw = rd::<1>(b, 11)?[0];
        let sw = rd::<1>(b, 12)?[0];
        if vw > 64 || sw > 8 { return Err(invalid("delta block: bad run table widths")) }
        let mut vals = Packed { at: 0, width: vw, base: u64::from_le_bytes(rd(b, 3)?) };
        let mut starts = Packed { at: 0, width: sw, base: 0 };
        let mut h = 13;
        // Headers first, then place the packed sections in order.
        let mut kinds = [(0u8, 0u64, 0u8, 0u8, 0u16, 0u8); 2];
        for (c, k) in kinds.iter_mut().enumerate() {
            let kind = rd::<1>(b, h)?[0];
            h += 1;
            match kind {
                KIND_FOR => { *k = (kind, u64::from_le_bytes(rd(b, h)?), rd::<1>(b, h + 8)?[0], 0, 0, 0); h += 9 }
                KIND_DELTA => {
                    let base = u64::from_le_bytes(rd(b, h)?);
                    let fw = rd::<1>(b, h + 8)?[0];
                    let gw = rd::<1>(b, h + 9)?[0];
                    let e = u16::from_le_bytes(rd(b, h + 10)?);
                    let ow = if c == 1 { rd::<1>(b, h + 12)?[0] } else { 0 };
                    if fw > 64 || gw > 64 || ow > 8 || e as usize > rows { return Err(invalid("delta block: bad delta header")) }
                    *k = (kind, base, fw, gw, e, ow);
                    h += if c == 1 { 13 } else { 12 };
                }
                _ => return Err(invalid("delta block: unknown column kind")),
            }
        }
        let mut at = h;
        fn place(at: &mut usize, p: &mut Packed, n: usize) { p.at = *at as u32; *at += p.len(n) }
        place(&mut at, &mut vals, runs);
        place(&mut at, &mut starts, runs);
        // Column 1's groups are column 0's runs. Column 2's group count is only known after decoding column 1, so a
        // delta column 2 stores it (u16) at the start of its packed sections.
        let mut cols = [Column::For { p: Packed::default(), rotated: false }; 2];
        for (c, &(kind, base, w1, w2, e, ow)) in kinds.iter().enumerate() {
            cols[c] = if kind == KIND_FOR {
                if w1 & !ROTATED > 64 { return Err(invalid("delta block: column wider than 64 bits")) }
                let mut p = Packed { at: 0, width: w1 & !ROTATED, base };
                place(&mut at, &mut p, rows);
                Column::For { p, rotated: w1 & ROTATED != 0 }
            } else {
                let groups = if c == 0 { runs } else {
                    let g = u16::from_le_bytes(rd(b, at)?) as usize;
                    at += 2;
                    g
                };
                if groups == 0 || groups > rows { return Err(invalid("delta block: invalid group count")) }
                let mut firsts = Packed { at: 0, width: w1, base };
                let mut gaps = Packed { at: 0, width: w2, base: 0 };
                let mut goff = Packed { at: 0, width: ow, base: 0 };
                place(&mut at, &mut firsts, groups);
                place(&mut at, &mut gaps, rows);
                if c == 1 { place(&mut at, &mut goff, runs) }
                let exc_rows = at as u32;
                at += e as usize;
                let exc_vals = at as u32;
                at += e as usize * 8;
                Column::Delta { firsts, groups: groups as u16, gaps, exc: e, exc_rows, exc_vals, goff }
            };
        }
        if at != b.len() { return Err(invalid("delta block: sections do not fill the block")) }
        Ok(Layout { rows: rows as u16, len: b.len() as u32, runs: runs as u16, vals, starts, cols })
    }

    pub(crate) fn rows(&self) -> usize { self.rows as usize }

    pub(crate) fn view<'a>(&self, b: &'a [u8]) -> View<'a> {
        assert_eq!(b.len(), self.len as usize, "delta layout used with another block");
        View { b, l: *self }
    }
}

pub(crate) struct View<'a> { b: &'a [u8], l: Layout }

impl View<'_> {
    fn run_start(&self, j: usize) -> usize { if j < self.l.runs as usize { self.l.starts.raw(self.b, j) as usize } else { self.l.rows as usize } }
    fn exc_row(&self, at: u32, k: usize) -> usize { self.b[at as usize + k] as usize }
    fn exc_val(&self, at: u32, k: usize) -> u64 { u64::from_le_bytes(self.b[at as usize + 8 * k..at as usize + 8 * k + 8].try_into().unwrap()) }

    /// Column `c` (0 = the block's column 1) of rows `s..e` into `out[..e - s]`, where `s` starts a group of that
    /// column with group index `g`, and `brk(i)` says whether row `i` (in `s+1..e`) starts a new group. Checked: no
    /// overflow, group-start rows store gap 0.
    #[inline(always)]
    fn col_range(&self, c: usize, s: usize, e: usize, mut g: usize, brk: impl Fn(usize) -> bool, out: &mut [u64]) -> io::Result<()> {
        match self.l.cols[c] {
            Column::For { p, rotated } => for i in s..e { out[i - s] = unrot(p.base.checked_add(p.raw(self.b, i)).ok_or_else(|| invalid("delta block: ID overflow"))?, rotated) },
            Column::Delta { firsts, groups, gaps, exc, exc_rows, exc_vals, .. } => {
                // First exception at or after s (exception rows are strictly increasing; checked by `decode`).
                let mut k = (0..exc as usize).find(|&k| self.exc_row(exc_rows, k) >= s).unwrap_or(exc as usize);
                let mut v = 0u64;
                let narrow = gaps.width > 0 && gaps.width <= 56;
                for i in s..e {
                    let mut gap = if narrow { gaps.raw_narrow(self.b, i) } else { gaps.raw(self.b, i) };
                    if k < exc as usize && self.exc_row(exc_rows, k) == i {
                        if gap != 0 { return Err(invalid("delta block: nonzero slot under an exception")) }
                        gap = self.exc_val(exc_vals, k);
                        k += 1;
                    }
                    if i == s || brk(i) {
                        if gap != 0 { return Err(invalid("delta block: gap at a group start")) }
                        if g >= groups as usize { return Err(invalid("delta block: more groups than firsts")) }
                        v = firsts.base.checked_add(firsts.raw(self.b, g)).ok_or_else(|| invalid("delta block: ID overflow"))?;
                        g += 1;
                    } else {
                        v = v.checked_add(gap).ok_or_else(|| invalid("delta block: ID overflow"))?;
                    }
                    out[i - s] = v;
                }
            }
        }
        Ok(())
    }

    /// Column `c` (0 = the block's column 1) of every row into `out[..rows]`, with `brk(i)` as in `col_range`: the full
    /// decode's path (#192), which unpacks the gaps and firsts once with `v6::unpack_bits` and patches the
    /// exceptions in, then runs the prefix sums. Same checks as `col_range`.
    fn col_full(&self, c: usize, brk: impl Fn(usize) -> bool, out: &mut [u64; MAX_ROWS]) -> io::Result<()> {
        let n = self.l.rows as usize;
        match self.l.cols[c] {
            Column::For { p, rotated } => {
                super::bits::unpack_bits(self.b, p.at as usize, p.width, p.base, n, out)?;
                if rotated { for v in &mut out[..n] { *v = unrot(*v, true) } }
            }
            Column::Delta { firsts, groups, gaps, exc, exc_rows, exc_vals, .. } => {
                let mut gv = [0u64; MAX_ROWS];
                super::bits::unpack_bits(self.b, gaps.at as usize, gaps.width, 0, n, &mut gv)?;
                for k in 0..exc as usize {
                    let i = self.exc_row(exc_rows, k);
                    if i >= n { return Err(invalid("delta block: exception past the block")) }
                    if gv[i] != 0 { return Err(invalid("delta block: nonzero slot under an exception")) }
                    gv[i] = self.exc_val(exc_vals, k);
                }
                let ng = groups as usize;
                let mut fv = [0u64; MAX_ROWS];
                super::bits::unpack_bits(self.b, firsts.at as usize, firsts.width, firsts.base, ng, &mut fv)?;
                let (mut g, mut v) = (0usize, 0u64);
                for i in 0..n {
                    let gap = gv[i];
                    if i == 0 || brk(i) {
                        if gap != 0 { return Err(invalid("delta block: gap at a group start")) }
                        if g >= ng { return Err(invalid("delta block: more groups than firsts")) }
                        v = fv[g];
                        g += 1;
                    } else {
                        v = v.checked_add(gap).ok_or_else(|| invalid("delta block: ID overflow"))?;
                    }
                    out[i] = v;
                }
            }
        }
        Ok(())
    }

    /// Every row, fully checked: run table well formed, a first for every group, exceptions in order and
    /// never at a group start, no overflow, rows nonzero and strictly increasing.
    pub(crate) fn decode(&self) -> io::Result<Vec<[u64; 3]>> {
        let n = self.l.rows as usize;
        let mut out = vec![[0u64; 3]; n];
        if self.run_start(0) != 0 { return Err(invalid("delta block: first run does not start at row 0")) }
        for j in 0..self.l.runs as usize {
            let (s, e) = (self.run_start(j), self.run_start(j + 1));
            if s >= e || e > n { return Err(invalid("delta block: run starts not increasing")) }
            let v = self.l.vals.base.checked_add(self.l.vals.raw(self.b, j)).ok_or_else(|| invalid("delta block: ID overflow"))?;
            for r in &mut out[s..e] { r[0] = v }
        }
        let mut buf = [0u64; MAX_ROWS];
        // Column 1: groups are column 0's runs.
        self.col_full(0, |i| out[i][0] != out[i - 1][0], &mut buf)?;
        for i in 0..n { out[i][1] = buf[i] }
        // Column 2: groups are runs of (column 0, column 1); check the per-run group offsets on the way.
        if let Column::Delta { goff, .. } = self.l.cols[1] {
            let mut g = 0usize;
            for j in 0..self.l.runs as usize {
                let s = self.run_start(j);
                if goff.raw(self.b, j) as usize != g { return Err(invalid("delta block: wrong group offset")) }
                g += 1 + (s + 1..self.run_start(j + 1)).filter(|&i| out[i][1] != out[i - 1][1]).count();
            }
        }
        self.col_full(1, |i| out[i][0] != out[i - 1][0] || out[i][1] != out[i - 1][1], &mut buf)?;
        for i in 0..n { out[i][2] = buf[i] }
        // A delta column's firsts past its last group are never read, so they cannot change a row: no check (a
        // corrupted block is the block checksum's to catch). Fewer firsts than groups fails in `col_range`.
        for c in 0..2 {
            if let Column::Delta { exc, exc_rows, .. } = self.l.cols[c] {
                if (1..exc as usize).any(|k| self.exc_row(exc_rows, k - 1) >= self.exc_row(exc_rows, k)) { return Err(invalid("delta block: exceptions out of order")) }
                if exc > 0 && self.exc_row(exc_rows, exc as usize - 1) >= n { return Err(invalid("delta block: exception past the block")) }
            }
        }
        // Padding after every packed section is zero, so no bit of the block goes unread.
        let runs = self.l.runs as usize;
        let mut sections = vec![(self.l.vals, runs), (self.l.starts, runs)];
        for c in self.l.cols {
            match c {
                Column::For { p, .. } => sections.push((p, n)),
                Column::Delta { firsts, groups, gaps, goff, .. } => {
                    sections.extend([(firsts, groups as usize), (gaps, n)]);
                    if goff.width > 0 { sections.push((goff, runs)) }
                }
            }
        }
        for (p, values) in sections {
            let used = values * p.width as usize;
            if !used.is_multiple_of(8) && self.b[p.at as usize + used / 8] >> (used % 8) != 0 { return Err(invalid("delta block: nonzero padding")) }
        }
        if out.iter().any(|r| r.contains(&0)) || !out.windows(2).all(|w| w[0] < w[1]) {
            return Err(invalid("delta block: rows not nonzero and strictly increasing"));
        }
        Ok(out)
    }

    /// Row `i` (`i` below the row count): the run table's binary search, then column 1 of that run and column 2 of
    /// row `i`'s group decoded onto the stack, as a seek does. Damaged bytes give some row (never a panic); `decode` is
    /// the checked path.
    pub(crate) fn row(&self, i: usize) -> [u64; 3] {
        let (runs, rows) = (self.l.runs as usize, self.l.rows as usize);
        let (mut lo, mut hi) = (0usize, runs);
        while hi - lo > 1 { let m = (lo + hi) / 2; if self.run_start(m) <= i { lo = m } else { hi = m } }
        let v0 = self.l.vals.get(self.b, lo);
        let s = self.run_start(lo).min(i);
        let e = self.run_start(lo + 1).min(rows).max(i + 1);
        let mut c1 = [0u64; MAX_ROWS];
        if self.col_range(0, s, e, lo, |_| false, &mut c1).is_err() { return [v0, 0, 0] }
        let c1 = &c1[..e - s];
        let v1 = c1[i - s];
        // Row `i`'s column-2 group starts at the first row of this run with the same column-1 value.
        let a = s + c1[..=i - s].partition_point(|&v| v < v1);
        let g = match self.l.cols[1] {
            Column::Delta { goff, .. } => goff.raw(self.b, lo) as usize + (s + 1..=a).filter(|&k| c1[k - s] != c1[k - s - 1]).count(),
            Column::For { .. } => 0,
        };
        let mut c2 = [0u64; MAX_ROWS];
        if self.col_range(1, a, i + 1, g, |_| false, &mut c2).is_err() { return [v0, v1, 0] }
        [v0, v1, c2[i - a]]
    }

    /// The first row whose first `key.len()` columns are `>= key`, as `partition_point`. Damaged bytes give some
    /// position (never a panic); `decode` is the checked path.
    pub(crate) fn lower_bound(&self, key: &[u64]) -> usize {
        if key.is_empty() { return 0 }
        let runs = self.l.runs as usize;
        let (mut lo, mut hi) = (0usize, runs);
        while lo < hi { let m = (lo + hi) / 2; if self.l.vals.get(self.b, m) < key[0] { lo = m + 1 } else { hi = m } }
        let s = self.run_start(lo);
        if lo == runs || self.l.vals.get(self.b, lo) > key[0] || key.len() == 1 { return s }
        let (r, e) = (lo, self.run_start(lo + 1).min(self.l.rows as usize).max(s));
        let mut c1 = [0u64; MAX_ROWS];
        if self.col_range(0, s, e, r, |_| false, &mut c1).is_err() { return s }
        let c1 = &c1[..e - s];
        let a = s + c1.partition_point(|&v| v < key[1]);
        if a == e || c1[a - s] > key[1] || key.len() == 2 { return a }
        let z = s + c1.partition_point(|&v| v <= key[1]);
        // Column 2's group index for row `a`: this run's first group plus the column-1 changes in `s+1..=a`.
        let g = match self.l.cols[1] {
            Column::Delta { goff, .. } => goff.raw(self.b, r) as usize + (s + 1..=a).filter(|&i| c1[i - s] != c1[i - s - 1]).count(),
            Column::For { .. } => 0,
        };
        let mut c2 = [0u64; MAX_ROWS];
        if self.col_range(1, a, z, g, |_| false, &mut c2).is_err() { return a }
        a + c2[..z - a].partition_point(|&v| v < key[2])
    }
}

// ---------------------------------------------------------------- writer

fn put(out: &mut Vec<u8>, vals: impl Iterator<Item = u64>, width: u8) {
    let (mut acc, mut bits) = (0u128, 0usize);
    for v in vals { acc |= (v as u128) << bits; bits += width as usize; while bits >= 8 { out.push(acc as u8); acc >>= 8; bits -= 8 } }
    if bits != 0 { out.push(acc as u8) }
}

/// FOR frame of `v`: (base, width, rotated), rotated when narrower (ties keep plain).
fn frame(v: &[u64], may_rotate: bool) -> (u64, u8, bool) {
    let span = |r: bool| { let lo = v.iter().map(|&x| rot(x, r)).min().unwrap(); let hi = v.iter().map(|&x| rot(x, r)).max().unwrap(); (lo, bw(hi - lo)) };
    let p = span(false);
    if may_rotate { let q = span(true); if q.1 < p.1 { return (q.0, q.1, true) } }
    (p.0, p.1, false)
}

/// Gap width that minimises packed bytes + exceptions.
fn gap_width(gaps: &[u64]) -> u8 {
    let mut hist = [0usize; 65];
    for &g in gaps { hist[bw(g) as usize] += 1 }
    let n = gaps.len();
    let (mut best, mut best_w, mut above) = (usize::MAX, 64u8, 0usize);
    for w in (0..=64u8).rev() {
        let cost = (n * w as usize).div_ceil(8) + above * EXC_BYTES;
        if cost <= best { best = cost; best_w = w }   // ties: narrower width, so fewer bits to unpack
        above += hist[w as usize];
    }
    best_w
}

/// Column `c` (1 or 2) as a delta column: (header bytes, packed bytes).
fn delta_col(rows: &[[u64; 3]], c: usize, run_starts: &[usize]) -> (Vec<u8>, Vec<u8>) {
    let brk = |i: usize| i == 0 || rows[i][0] != rows[i - 1][0] || (c == 2 && rows[i][1] != rows[i - 1][1]);
    let firsts: Vec<u64> = (0..rows.len()).filter(|&i| brk(i)).map(|i| rows[i][c]).collect();
    let gaps: Vec<u64> = (0..rows.len()).map(|i| if brk(i) { 0 } else { rows[i][c] - rows[i - 1][c] }).collect();
    let (fb, fw, _) = frame(&firsts, false);
    let gw = gap_width(&gaps);
    let exc: Vec<(usize, u64)> = gaps.iter().enumerate().filter(|(_, g)| bw(**g) > gw).map(|(i, &g)| (i, g)).collect();
    let goff: Vec<u64> = if c == 2 { run_starts.iter().map(|&s| (0..=s).filter(|&i| brk(i)).count() as u64 - 1).collect() } else { Vec::new() };
    let ow = goff.iter().map(|&g| bw(g)).max().unwrap_or(0);
    let mut h = vec![KIND_DELTA];
    h.extend_from_slice(&fb.to_le_bytes());
    h.push(fw);
    h.push(gw);
    h.extend_from_slice(&(exc.len() as u16).to_le_bytes());
    if c == 2 { h.push(ow) }
    let mut p = Vec::new();
    if c == 2 { p.extend_from_slice(&(firsts.len() as u16).to_le_bytes()) }
    put(&mut p, firsts.iter().map(|&f| f - fb), fw);
    put(&mut p, gaps.iter().map(|&g| if bw(g) > gw { 0 } else { g }), gw);
    if c == 2 { put(&mut p, goff.iter().copied(), ow) }
    for &(i, _) in &exc { p.push(i as u8) }
    for &(_, g) in &exc { p.extend_from_slice(&g.to_le_bytes()) }
    (h, p)
}

fn for_col(rows: &[[u64; 3]], c: usize) -> (Vec<u8>, Vec<u8>) {
    let v: Vec<u64> = rows.iter().map(|r| r[c]).collect();
    let (base, w, r) = frame(&v, true);
    let mut h = vec![KIND_FOR];
    h.extend_from_slice(&base.to_le_bytes());
    h.push(if r { w | ROTATED } else { w });
    let mut p = Vec::new();
    put(&mut p, v.iter().map(|&x| rot(x, r) - base), w);
    (h, p)
}

/// Encodes 1-256 sorted, unique triples as `TAG_DELTA`, each of columns 1 and 2 as FOR or delta, whichever is
/// smaller (ties keep FOR, which seeks without a prefix sum).
pub(crate) fn encode(rows: &[[u64; 3]]) -> io::Result<Vec<u8>> {
    if rows.is_empty() || rows.len() > MAX_ROWS { return Err(invalid("invalid block row count")) }
    if !rows.windows(2).all(|w| w[0] < w[1]) { return Err(invalid("unsorted block")) }
    let run_starts: Vec<usize> = (0..rows.len()).filter(|&i| i == 0 || rows[i][0] != rows[i - 1][0]).collect();
    let run_vals: Vec<u64> = run_starts.iter().map(|&s| rows[s][0]).collect();
    let (vb, vw, _) = frame(&run_vals, false);
    let sw = bw(*run_starts.last().unwrap() as u64);
    let mut out = vec![TAG_DELTA];
    out.extend_from_slice(&(run_vals.len() as u16).to_le_bytes());
    out.extend_from_slice(&vb.to_le_bytes());
    out.push(vw);
    out.push(sw);
    let cols: Vec<(Vec<u8>, Vec<u8>)> = [1usize, 2].iter().map(|&c| {
        let (f, d) = (for_col(rows, c), delta_col(rows, c, &run_starts));
        if d.0.len() + d.1.len() < f.0.len() + f.1.len() { d } else { f }
    }).collect();
    for (h, _) in &cols { out.extend_from_slice(h) }
    put(&mut out, run_vals.iter().map(|&v| v - vb), vw);
    put(&mut out, run_starts.iter().map(|&s| s as u64), sw);
    for (_, p) in &cols { out.extend_from_slice(p) }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn rng(s: &mut u64) -> u64 { *s ^= *s << 13; *s ^= *s >> 7; *s ^= *s << 17; *s }

    /// Sorted unique rows: `runs` distinct column-0 values, column 1 dense from `base1` with gaps up to `g1` (plus
    /// rare far jumps), column 2 from `spread`, some literals (high tag bits).
    fn block(s: &mut u64, len: usize, runs: u64, g1: u64, spread: u64) -> Vec<[u64; 3]> {
        let mut v: Vec<[u64; 3]> = (0..len * 2).map(|_| {
            let c1 = 1 + rng(s) % (g1 * len as u64) + if rng(s).is_multiple_of(50) { 1 << 40 } else { 0 };
            let c2 = 1 + rng(s) % spread;
            [100 + rng(s) % runs, c1, if rng(s).is_multiple_of(4) { c2 | 3 << 60 } else { c2 }]
        }).collect();
        v.sort_unstable(); v.dedup(); v.truncate(len); v
    }

    fn check(rows: &[[u64; 3]]) -> [bool; 2] {
        let b = encode(rows).unwrap();
        let l = Layout::parse(&b, rows.len()).unwrap();
        let v = l.view(&b);
        assert_eq!(v.decode().unwrap(), rows);
        let mut keys: Vec<Vec<u64>> = vec![vec![1], vec![u64::MAX], vec![rows[0][0], 0], vec![rows[0][0], u64::MAX, 0]];
        for r in rows.iter().step_by(3) {
            for k in 1..=3 {
                keys.push(r[..k].to_vec());
                let mut up = r[..k].to_vec(); up[k - 1] = up[k - 1].saturating_add(1); keys.push(up);
                let mut dn = r[..k].to_vec(); dn[k - 1] -= 1; keys.push(dn);
            }
        }
        for k in &keys { assert_eq!(v.lower_bound(k), rows.partition_point(|r| r[..k.len()] < k[..]), "{k:?}") }
        [matches!(l.cols[0], Column::Delta { .. }), matches!(l.cols[1], Column::Delta { .. })]
    }

    #[test]
    fn delta_blocks_round_trip_and_seek_like_partition_point() {
        let mut s = 0x9e37_79b9_7f4a_7c15;
        let mut seen = [[false; 2]; 2];
        for (len, runs, g1, spread) in [(256, 1, 3, 1 << 30), (256, 2, 40, 1 << 20), (256, 30, 2, 7), (256, 256, 5, 1 << 40), (1, 1, 1, 9), (37, 3, 1, 4), (200, 1, 1000, 3)] {
            let d = check(&block(&mut s, len, runs, g1, spread));
            for c in 0..2 { seen[c][d[c] as usize] = true }
        }
        // pos-shaped: one predicate, objects dense, few subjects per object, subjects dense.
        let mut pos: Vec<[u64; 3]> = Vec::new();
        let mut o = 5000u64;
        while pos.len() < 256 { o += 1 + rng(&mut s) % 3; let mut sub = 77 + rng(&mut s) % 50; for _ in 0..1 + rng(&mut s) % 4 { pos.push([7, o, sub]); sub += 1 + rng(&mut s) % 5 } }
        pos.truncate(256);
        let d = check(&pos);
        assert!(d[0] && d[1], "pos-shaped block takes delta on both columns");
        assert!(seen[0][0] && seen[0][1] && seen[1][0], "FOR and delta both exercised: {seen:?}");
    }

    #[test]
    fn delta_is_smaller_than_for_on_dense_sorted_columns() {
        let rows: Vec<[u64; 3]> = (0..256u64).map(|i| [9, 1_000_000 + 3 * i, 42]).collect();
        let b = encode(&rows).unwrap();
        assert!(b.len() < 13 + 2 * 10 + 80 + 10, "{} bytes", b.len());
    }

    #[test]
    fn damaged_delta_blocks_are_rejected_or_detected() {
        let mut s = 3;
        for rows in [block(&mut s, 256, 1, 3, 1 << 20), block(&mut s, 256, 4, 2, 1 << 40)] {
            let b = encode(&rows).unwrap();
            assert!(Layout::parse(&b[..b.len() - 1], rows.len()).is_err(), "truncated");
            assert!(Layout::parse(&b, rows.len() + 1).is_err() || Layout::parse(&b, rows.len() + 1).unwrap().view(&b).decode().is_err());
            for at in 0..b.len() {
                for bit in [0x01u8, 0x40] {
                    let mut x = b.clone(); x[at] ^= bit;
                    if let Ok(l) = Layout::parse(&x, rows.len()) {
                        let v = l.view(&x);
                        if let Ok(got) = v.decode() { assert_ne!(got, rows, "byte {at} bit {bit:#x} changed but decoded the same rows") }
                        let _ = v.lower_bound(&[rows[0][0], rows[0][1], rows[0][2]]);   // never panics
                    }
                }
            }
        }
    }
}
