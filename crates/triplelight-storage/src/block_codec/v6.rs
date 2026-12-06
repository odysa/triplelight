//! `RDFIDX06`/`RDFQIX04` blocks: searchable in place (#143 round 2).
//!
//! Every column is fixed-width bit-packed, so row `i` of a column sits at bit `i * width` and a seek is a binary
//! search straight over the encoded bytes: no prefix sum and no decode. The microbenchmark on real LUBM-1000 and
//! BSBM-100M blocks (`notes/index143/micro/`) measured an in-block seek at 17-30 ns, against 42-51 ns for
//! `partition_point` over an already decoded block, and a full scan at 1.7-3.1 ns per row, against 6-14 ns for
//! today's decode, while a cached encoded block takes 0.6-1.9 KB instead of 6.1 KB.
//!
//! A block is one tag byte and then one of two layouts; the writer keeps whichever is smaller:
//! - `TAG_FOR`: `N` column headers (base `u64` LE, flag byte = width | `ROTATED`), then the `N` packed columns. Each
//!   value is `base + packed` (column 0 never rotated, so its packed values stay sorted).
//! - `TAG_RUNS`: column 0 as a run table, for blocks where it is long runs (spo subjects, pso/pos predicates): the run
//!   count (`u16` LE), a header for the run values and a flag byte for the run starts (base 0), the `N - 1` headers
//!   of the other columns, then the packed run values, run starts and other columns.
//!
//! Tag rotation (`ROTATED`) is as in today's codec: a column whose kinds mix is stored rotated when that is narrower.
use crate::model::TermId;
use std::io::{self, ErrorKind};

pub(crate) const TAG_FOR: u8 = 0;
pub(crate) const TAG_RUNS: u8 = 1;
const ROTATED: u8 = 0x80;
const TAG_BITS: u32 = 4;
const MAX_ROWS: usize = 256;
/// A slice this short (a probe join's few rows per key, #192 q1) is read row by row from the packed bytes: unpacking
/// every column from row 0 into 6 KB of zeroed stack arrays costs more than a handful of per-row reads.
const SHORT_SLICE: usize = 16;

fn invalid(message: &'static str) -> io::Error { io::Error::new(ErrorKind::InvalidData, message) }
fn bit_width(span: u64) -> u8 { (64 - span.leading_zeros()) as u8 }

/// One packed column inside a block: where its bits start and how to turn them back into an ID.
#[derive(Clone, Copy, Debug)]
struct Col { base: u64, width: u8, rotated: bool, at: usize }

impl Col {
    fn from_header(bytes: &[u8], at: usize) -> io::Result<(u64, u8, bool)> {
        let h = bytes.get(at..at + 9).ok_or_else(|| invalid("v6 block: truncated header"))?;
        let flag = h[8];
        let width = flag & !ROTATED;
        if width > 64 { return Err(invalid("v6 block: column wider than 64 bits")) }
        Ok((u64::from_le_bytes(h[..8].try_into().unwrap()), width, flag & ROTATED != 0))
    }
    fn packed_len(&self, values: usize) -> usize { (values * self.width as usize).div_ceil(8) }
    /// The packed value of row `i`, without the base (bounds were checked when the view was built).
    #[inline(always)]
    fn raw(&self, bytes: &[u8], i: usize) -> u64 {
        if self.width == 0 { return 0 }
        let bit = i * self.width as usize;
        let (at, shift) = (self.at + bit / 8, (bit % 8) as u32);
        let v = match bytes.get(at..at + 16) {
            Some(w) => u128::from_le_bytes(w.try_into().unwrap()),
            None => { let mut buf = [0u8; 16]; buf[..bytes.len() - at].copy_from_slice(&bytes[at..]); u128::from_le_bytes(buf) }
        } >> shift;
        (v as u64) & (u64::MAX >> (64 - self.width))
    }
    /// The first `n` values into `out[..n]`, each `base + packed` and untagged when rotated (`bits::unpack_bits`).
    #[inline]
    fn unpack(&self, bytes: &[u8], n: usize, out: &mut [u64; MAX_ROWS]) -> io::Result<()> {
        super::bits::unpack_bits(bytes, self.at, self.width, self.base, n, out)?;
        if self.rotated { for v in &mut out[..n] { *v = v.rotate_right(TAG_BITS) } }
        Ok(())
    }
    #[inline(always)]
    fn get(&self, bytes: &[u8], i: usize) -> u64 {
        let v = self.base.wrapping_add(self.raw(bytes, i));
        if self.rotated { v.rotate_right(TAG_BITS) } else { v }
    }
}

/// Where each column of one `RDFIDX06` block lives: parsed once from the block's headers, owned and `Copy` (about 100
/// bytes), so a cache can keep it beside the block's bytes and build a `View` per hit for free (`Layout::view`).
#[derive(Clone, Copy, Debug)]
pub(crate) struct Layout<const N: usize> {
    rows: usize,
    /// The block's byte length, checked again when a view is built.
    len: usize,
    /// `TAG_RUNS`: (run values, run starts, run count). `cols[0]` is unused then.
    runs: Option<(Col, Col, usize)>,
    cols: [Col; N],
}

impl<const N: usize> Layout<N> {
    /// Parses the headers of a block of `rows` rows and checks that the packed columns exactly fill it. Values are not
    /// checked here; `decode` checks every one.
    pub(crate) fn parse(bytes: &[u8], rows: usize) -> io::Result<Self> {
        if rows == 0 || rows > MAX_ROWS { return Err(invalid("v6 block: invalid row count")) }
        let tag = *bytes.first().ok_or_else(|| invalid("v6 block: empty"))?;
        let empty = Col { base: 0, width: 0, rotated: false, at: 0 };
        let mut cols = [empty; N];
        let (runs, mut at) = match tag {
            TAG_FOR => {
                let mut at = 1;
                for c in cols.iter_mut() {
                    let (base, width, rotated) = Col::from_header(bytes, at)?;
                    *c = Col { base, width, rotated, at: 0 };
                    at += 9;
                }
                if cols[0].rotated { return Err(invalid("v6 block: rotated first column")) }
                (None, at)
            }
            TAG_RUNS => {
                let n = u16::from_le_bytes(bytes.get(1..3).ok_or_else(|| invalid("v6 block: truncated run count"))?.try_into().unwrap()) as usize;
                if n == 0 || n > rows { return Err(invalid("v6 block: invalid run count")) }
                let (vbase, vwidth, vrot) = Col::from_header(bytes, 3)?;
                if vrot { return Err(invalid("v6 block: rotated first column")) }
                let swidth = *bytes.get(12).ok_or_else(|| invalid("v6 block: truncated header"))?;
                if swidth > 8 { return Err(invalid("v6 block: run starts wider than a row index")) }
                let mut at = 13;
                for c in cols.iter_mut().skip(1) {
                    let (base, width, rotated) = Col::from_header(bytes, at)?;
                    *c = Col { base, width, rotated, at: 0 };
                    at += 9;
                }
                let vals = Col { base: vbase, width: vwidth, rotated: false, at };
                at += vals.packed_len(n);
                let starts = Col { base: 0, width: swidth, rotated: false, at };
                at += starts.packed_len(n);
                (Some((vals, starts, n)), at)
            }
            _ => return Err(invalid("v6 block: unknown layout tag")),
        };
        let first = if runs.is_some() { 1 } else { 0 };
        for c in cols.iter_mut().skip(first) { c.at = at; at += c.packed_len(rows) }
        if at != bytes.len() { return Err(invalid("v6 block: columns do not fill the block")) }
        Ok(Layout { rows, len: bytes.len(), runs, cols })
    }

    /// Rows in the block.
    pub(crate) fn rows(&self) -> usize { self.rows }
    /// A view of `bytes`, which must be the block this layout was parsed from.
    pub(crate) fn view<'a>(&self, bytes: &'a [u8]) -> View<'a, N> {
        assert_eq!(bytes.len(), self.len, "v6 layout used with another block");
        View { bytes, rows: self.rows, runs: self.runs, cols: self.cols }
    }
}

/// A parsed `RDFIDX06` block: the bytes plus where each column lives.
#[derive(Clone, Debug)]
pub(crate) struct View<'a, const N: usize> {
    bytes: &'a [u8],
    rows: usize,
    runs: Option<(Col, Col, usize)>,
    cols: [Col; N],
}

impl<'a, const N: usize> View<'a, N> {
    /// `Layout::parse` then `Layout::view`.
    #[cfg(test)]
    pub(crate) fn parse(bytes: &'a [u8], rows: usize) -> io::Result<Self> { Ok(Layout::<N>::parse(bytes, rows)?.view(bytes)) }


    /// Column `c` of row `i`. Column 0 under `TAG_RUNS` needs the run index: use `row`.
    #[inline(always)]
    fn other(&self, c: usize, i: usize) -> u64 { self.cols[c].get(self.bytes, i) }
    fn run_start(&self, starts: &Col, j: usize, n: usize) -> usize { if j < n { starts.get(self.bytes, j) as usize } else { self.rows } }

    /// Rows `from..to` appended to `out`, column-at-a-time straight from the encoded bytes (#144: a scan of a cached
    /// encoded block reads only the rows it needs and allocates nothing but its output, where a decode built the
    /// whole block first). The block was fully checked when it was cached, so this only reads (`to <= rows`).
    pub(crate) fn rows_into(&self, from: usize, to: usize, out: &mut Vec<[TermId; N]>) {
        debug_assert!(from <= to && to <= self.rows);
        if from == to { return }
        if to - from <= SHORT_SLICE { out.extend((from..to).map(|i| self.row(i))); return }
        let c = self.unpack_to(to);
        out.extend((from..to).map(|i| std::array::from_fn(|k| TermId(c[k][i]))));
    }

    /// Rows `from..to` appended to one `Vec` per column (#192 fix 3: a scan batch is columnar, so the rows are never
    /// built). As `rows_into` otherwise.
    pub(crate) fn cols_into(&self, from: usize, to: usize, out: &mut [Vec<TermId>; N]) {
        debug_assert!(from <= to && to <= self.rows);
        if from == to { return }
        if to - from <= SHORT_SLICE {
            for i in from..to { for (col, v) in out.iter_mut().zip(self.row(i)) { col.push(v) } }
            return
        }
        let c = self.unpack_to(to);
        for (col, values) in out.iter_mut().zip(&c) { col.extend(values[from..to].iter().map(|&v| TermId(v))) }
    }

    /// Each column's first `to` values, column at a time (#192 scan bandwidth), as `decode`: unpacked once into a stack
    /// array (a block has at most 256 rows, so unpacking from row 0 costs little). The block was checked when it was
    /// cached, so unpacking cannot fail here.
    #[inline]
    fn unpack_to(&self, to: usize) -> [[u64; MAX_ROWS]; N] {
        let mut c = [[0u64; MAX_ROWS]; N];
        match &self.runs {
            None => { let r = self.cols[0].unpack(self.bytes, to, &mut c[0]); debug_assert!(r.is_ok()) }
            Some((vals, starts, n)) => {
                let n = *n;
                let (mut v, mut st) = ([0u64; MAX_ROWS], [0u64; MAX_ROWS]);
                let (a, b) = (vals.unpack(self.bytes, n, &mut v), starts.unpack(self.bytes, n, &mut st));
                debug_assert!(a.is_ok() && b.is_ok());
                for j in 0..n {
                    let (s, e) = ((st[j] as usize).min(to), if j + 1 < n { (st[j + 1] as usize).min(to) } else { to });
                    if s < e { c[0][s..e].fill(v[j]) }
                }
            }
        }
        for (k, col) in c.iter_mut().enumerate().skip(1) {
            let r = self.cols[k].unpack(self.bytes, to, col);
            debug_assert!(r.is_ok());
        }
        c
    }

    /// Row `i`.
    #[cfg_attr(not(test), allow(dead_code))]
    pub(crate) fn row(&self, i: usize) -> [TermId; N] {
        let first = match &self.runs {
            None => self.other(0, i),
            Some((vals, starts, n)) => {
                // The run holding row i: the last start <= i.
                let (mut lo, mut hi) = (0usize, *n);
                while hi - lo > 1 { let m = (lo + hi) / 2; if self.run_start(starts, m, *n) <= i { lo = m } else { hi = m } }
                vals.get(self.bytes, lo)
            }
        };
        std::array::from_fn(|c| TermId(if c == 0 { first } else { self.other(c, i) }))
    }

    #[cfg_attr(not(test), allow(dead_code))]
    /// The first row whose first `key.len()` columns are `>= key` (`key.len() <= N`): `partition_point` over the
    /// rows, by binary search on the encoded bytes.
    pub(crate) fn lower_bound(&self, key: &[TermId]) -> usize {
        debug_assert!(key.len() <= N);
        if key.is_empty() { return 0 }
        let less_from = |i: usize, from: usize| -> bool {
            for (c, k) in key.iter().enumerate().skip(from) {
                let v = self.other(c, i);
                if v != k.0 { return v < k.0 }
            }
            false
        };
        let (lo, hi) = match &self.runs {
            None => (0, self.rows),
            Some((vals, starts, n)) => {
                let (mut lo, mut hi) = (0usize, *n);
                while lo < hi { let m = (lo + hi) / 2; if vals.get(self.bytes, m) < key[0].0 { lo = m + 1 } else { hi = m } }
                let start = self.run_start(starts, lo, *n);
                if lo == *n || vals.get(self.bytes, lo) > key[0].0 || key.len() == 1 { return start }
                (start, self.run_start(starts, lo + 1, *n))
            }
        };
        let from = if self.runs.is_some() { 1 } else { 0 };
        let (mut lo, mut hi) = (lo, hi);
        while lo < hi {
            let m = (lo + hi) / 2;
            let less = if from == 0 { less_from(m, 0) } else { less_from(m, 1) };
            if less { lo = m + 1 } else { hi = m }
        }
        lo
    }

    /// Every row, fully checked: IDs nonzero and in range, rows strictly increasing, run starts well formed, padding
    /// zero.
    pub(crate) fn decode(&self) -> io::Result<Vec<[TermId; N]>> {
        let rows = self.rows;
        if rows > MAX_ROWS { return Err(invalid("v6 block: invalid row count")) }
        // Column at a time (#192 scan bandwidth): every column unpacked once into a stack array (`Col::unpack`, which
        // also checks that no value overflows its base), the row order checked on those arrays, then the rows emitted.
        let mut c = [[0u64; MAX_ROWS]; N];
        let mut packed: [(Col, usize); 8] = [(Col { base: 0, width: 0, rotated: false, at: 0 }, 0); 8];
        let mut np = 0;
        let mut note = |col: Col, values: usize| { packed[np] = (col, values); np += 1 };
        match &self.runs {
            None => { self.cols[0].unpack(self.bytes, rows, &mut c[0])?; note(self.cols[0], rows) }
            Some((vals, starts, n)) => {
                let n = *n;
                let (mut v, mut st) = ([0u64; MAX_ROWS], [0u64; MAX_ROWS]);
                vals.unpack(self.bytes, n, &mut v)?;
                starts.unpack(self.bytes, n, &mut st)?;
                if st[0] != 0 { return Err(invalid("v6 block: first run does not start at row 0")) }
                for j in 0..n {
                    let (s, e) = (st[j] as usize, if j + 1 < n { st[j + 1] as usize } else { rows });
                    if s >= e || e > rows { return Err(invalid("v6 block: run starts not increasing")) }
                    c[0][s..e].fill(v[j]);
                }
                note(*vals, n);
                note(*starts, n);
            }
        }
        for (k, col) in c.iter_mut().enumerate().skip(1) {
            self.cols[k].unpack(self.bytes, rows, col)?;
            note(self.cols[k], rows);
        }
        // Padding after each packed column is zero, so no bit of the block goes unread.
        for &(col, values) in &packed[..np] {
            let used = values * col.width as usize;
            if !used.is_multiple_of(8) && self.bytes[col.at + used / 8] >> (used % 8) != 0 { return Err(invalid("v6 block: nonzero padding")) }
        }
        // Rows nonzero and strictly increasing, branch-free over the column arrays.
        let mut bad = false;
        for col in &c { bad |= col[..rows].contains(&0) }
        for i in 1..rows {
            let mut less = false;
            for col in c.iter().rev() { less = (col[i - 1] < col[i]) | ((col[i - 1] == col[i]) & less) }
            bad |= !less;
        }
        if bad { return Err(invalid("v6 block: rows not nonzero and strictly increasing")) }
        Ok((0..rows).map(|i| std::array::from_fn(|k| TermId(c[k][i]))).collect())
    }
}

/// Header + packed bytes of one column of `values` values with `width` bits each.
fn packed(out: &mut Vec<u8>, values: impl Iterator<Item = u64>, width: u8) {
    let (mut acc, mut bits) = (0u128, 0usize);
    for v in values {
        acc |= (v as u128) << bits;
        bits += width as usize;
        while bits >= 8 { out.push(acc as u8); acc >>= 8; bits -= 8 }
    }
    if bits != 0 { out.push(acc as u8) }
}

/// (base, width, rotated) for a column: frame of reference over the values, or over the tag-rotated values when
/// `may_rotate` and that is narrower (ties keep the plain IDs).
fn frame(values: impl Iterator<Item = u64> + Clone, may_rotate: bool) -> (u64, u8, bool) {
    let span = |f: &dyn Fn(u64) -> u64| {
        let (lo, hi) = values.clone().fold((u64::MAX, 0), |(l, h), v| (l.min(f(v)), h.max(f(v))));
        (lo, bit_width(hi - lo))
    };
    let plain = span(&|v| v);
    if may_rotate {
        let rot = span(&|v| v.rotate_left(TAG_BITS));
        if rot.1 < plain.1 { return (rot.0, rot.1, true) }
    }
    (plain.0, plain.1, false)
}

fn header(out: &mut Vec<u8>, (base, width, rotated): (u64, u8, bool)) {
    out.extend_from_slice(&base.to_le_bytes());
    out.push(if rotated { width | ROTATED } else { width });
}

fn stored((base, _, rotated): (u64, u8, bool), v: u64) -> u64 { (if rotated { v.rotate_left(TAG_BITS) } else { v }) - base }

/// Encodes 1-256 sorted, unique rows, keeping the smaller of the two layouts (`rotate`: columns after the first may be
/// tag-rotated).
pub(crate) fn encode<const N: usize>(rows: &[[TermId; N]], rotate: bool) -> io::Result<Vec<u8>> {
    if rows.is_empty() || rows.len() > MAX_ROWS { return Err(invalid("invalid block row count")) }
    if !rows.windows(2).all(|w| w[0] < w[1]) { return Err(invalid("unsorted block")) }
    let col = |c: usize| rows.iter().map(move |r| r[c].0);
    let frames: [(u64, u8, bool); N] = std::array::from_fn(|c| frame(col(c), c > 0 && rotate));
    let mut for_all = vec![TAG_FOR];
    for f in frames { header(&mut for_all, f) }
    for (c, f) in frames.iter().enumerate() { packed(&mut for_all, col(c).map(|v| stored(*f, v)), f.1) }

    let mut run_vals = Vec::new();
    let mut run_starts = Vec::new();
    for (i, r) in rows.iter().enumerate() { if i == 0 || r[0] != rows[i - 1][0] { run_vals.push(r[0].0); run_starts.push(i as u64) } }
    if run_vals.len() == rows.len() { return Ok(for_all) }
    let vf = frame(run_vals.iter().copied(), false);
    let sw = bit_width(*run_starts.last().unwrap());
    let mut runs = vec![TAG_RUNS];
    runs.extend_from_slice(&(run_vals.len() as u16).to_le_bytes());
    header(&mut runs, vf);
    runs.push(sw);
    for f in &frames[1..] { header(&mut runs, *f) }
    packed(&mut runs, run_vals.iter().map(|&v| v - vf.0), vf.1);
    packed(&mut runs, run_starts.iter().copied(), sw);
    for (c, f) in frames.iter().enumerate().skip(1) { packed(&mut runs, col(c).map(|v| stored(*f, v)), f.1) }
    Ok(if runs.len() < for_all.len() { runs } else { for_all })
}


#[cfg(test)]
mod tests {
    use super::*;

    fn rng(seed: &mut u64) -> u64 { *seed ^= *seed << 13; *seed ^= *seed >> 7; *seed ^= *seed << 17; *seed }

    /// Sorted unique rows shaped like real orders: `runs` distinct first values (spo-like when few), second and third
    /// columns drawn from `spread`, some with the high tag bits of literals so rotation is exercised.
    fn block<const N: usize>(seed: &mut u64, len: usize, runs: u64, spread: u64) -> Vec<[TermId; N]> {
        let mut v: Vec<[TermId; N]> = (0..len * 2).map(|_| std::array::from_fn(|c| {
            let x = match c { 0 => 1000 + rng(seed) % runs, _ => 1 + rng(seed) % spread };
            TermId(if c == N - 1 && rng(seed).is_multiple_of(3) { x | (3u64 << 60) } else { x })
        })).collect();
        v.sort_unstable(); v.dedup(); v.truncate(len); v
    }

    fn check<const N: usize>(rows: &[[TermId; N]]) -> u8 {
        let bytes = encode(rows, true).unwrap();
        // A cache keeps the owned layout beside the bytes and builds a view per hit (#144).
        let layout = Layout::<N>::parse(&bytes, rows.len()).unwrap();
        assert!(std::mem::size_of::<Layout<N>>() <= 200, "layout stays small: {}", std::mem::size_of::<Layout<N>>());
        let view = layout.view(&bytes);
        assert_eq!(view.decode().unwrap(), rows);
        for (i, r) in rows.iter().enumerate() { assert_eq!(view.row(i), *r) }
        let mut keys: Vec<Vec<TermId>> = Vec::new();
        for r in rows.iter().step_by(7) {
            for k in 1..=N { keys.push(r[..k].to_vec()); let mut up = r[..k].to_vec(); up[k - 1] = TermId(up[k - 1].0 + 1); keys.push(up) }
        }
        keys.push(vec![TermId(1)]);
        keys.push(vec![TermId(u64::MAX)]);
        for k in &keys { assert_eq!(view.lower_bound(k), rows.partition_point(|r| r[..k.len()] < k[..]), "{k:?}") }
        // Any slice read in place equals the same slice of the decoded rows (#144).
        for (from, to) in [(0, rows.len()), (0, 1), (rows.len() - 1, rows.len()), (rows.len() / 3, rows.len() / 2), (5.min(rows.len()), rows.len()), (rows.len(), rows.len())] {
            let mut got = vec![[TermId(7); N]];
            view.rows_into(from, to, &mut got);
            assert_eq!(&got[1..], &rows[from..to], "{from}..{to}");
        }
        bytes[0]
    }

    /// Both layouts round-trip, and `lower_bound` on the encoded bytes equals `partition_point` on the rows for every
    /// prefix length, keys inside and between runs, before the first row and past the last, triples and quads.
    #[test]
    fn blocks_round_trip_and_seek_like_partition_point() {
        let mut seed = 0x9e37_79b9_7f4a_7c15;
        let mut tags = [0usize; 2];
        for (len, runs, spread) in [(256, 3, 50_000), (256, 40, 1 << 40), (256, 256, 300), (1, 1, 10), (37, 5, 9), (200, 1, 1 << 20)] {
            tags[check::<3>(&block::<3>(&mut seed, len, runs, spread)) as usize] += 1;
            tags[check::<4>(&block::<4>(&mut seed, len, runs, spread)) as usize] += 1;
        }
        assert!(tags[0] > 0 && tags[1] > 0, "both layouts exercised: {tags:?}");
    }

    /// A damaged block is rejected, never decoded into wrong rows: every single-byte change either fails `parse` or
    /// `decode`, or (if it lands in a value) breaks the strict order, which `decode` checks.
    #[test]
    fn damaged_blocks_are_rejected_or_detected() {
        let mut seed = 7;
        for rows in [block::<3>(&mut seed, 256, 3, 50_000), block::<3>(&mut seed, 256, 256, 1 << 30)] {
            let bytes = encode(&rows, true).unwrap();
            assert!(View::<3>::parse(&bytes[..bytes.len() - 1], rows.len()).is_err(), "truncated");
            assert!(View::<3>::parse(&bytes, rows.len() + 1).is_err(), "wrong row count");
            let mut bad_tag = bytes.clone(); bad_tag[0] = 9;
            assert!(View::<3>::parse(&bad_tag, rows.len()).is_err(), "unknown tag");
            for at in 0..bytes.len() {
                let mut b = bytes.clone(); b[at] ^= 0x40;
                if let Ok(v) = View::<3>::parse(&b, rows.len()) && let Ok(got) = v.decode() { assert_ne!(got, rows, "byte {at} changed but decoded the same rows") }
            }
        }
        assert!(encode::<3>(&[[TermId(2), TermId(1), TermId(1)], [TermId(1), TermId(1), TermId(1)]], true).is_err(), "unsorted");
    }
}
