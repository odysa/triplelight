//! `RDFIDX06`/`RDFQIX04` blocks: searchable in place (#143 round 2).
//!
//! Every column is fixed-width bit-packed, so row `i` of a column sits at bit `i * width` and a seek is a binary
//! search straight over the encoded bytes: no prefix sum and no decode. The microbenchmark on real LUBM-1000 and
//! BSBM-100M blocks (`notes/index143/micro/`) measured an in-block seek at 17-30 ns, against 42-51 ns for
//! `partition_point` over an already decoded block, and a full scan at 1.7-3.1 ns per row, against 6-14 ns for
//! today's decode, while a cached encoded block takes 0.6-1.9 KB instead of 6.1 KB.
//!
//! A block is one tag byte and then one of three layouts; the writer keeps whichever is smallest:
//! - `TAG_FOR`: `N` column headers (base `u64` LE, flag byte = width | `ROTATED`), then the `N` packed columns. Each
//!   value is `base + packed` (column 0 never rotated, so its packed values stay sorted).
//! - `TAG_RUNS`: column 0 as a run table, for blocks where it is long runs (spo subjects, pso/pos predicates): the run
//!   count (`u16` LE), a header for the run values and a flag byte for the run starts (base 0), the `N - 1` headers
//!   of the other columns, then the packed run values, run starts and other columns.
//! - `TAG_DICT` (#143 round 3/4, aimed at spo): column 0 as a run table; column 1 as a small per-block dictionary
//!   (its distinct values, packed, and one index per row); column 2 frame-of-reference *per dictionary entry* (one
//!   base per distinct column-1 value, one shared width), since a predicate's objects are narrow even when the
//!   block's objects are not. Layout: the run table header as for `TAG_RUNS`, the dictionary size (`u16` LE), the
//!   dictionary's header, the per-entry bases' header, the index width byte, column 2's flag byte (width | `ROTATED`,
//!   base 0: the bases are per entry), the headers of columns 3.., then the packed run values, run starts,
//!   dictionary, bases, indexes, column 2 offsets and columns 3... Every row stays at a fixed bit position, so a seek
//!   is still a binary search.
//!
//! Tag rotation (`ROTATED`) is as in today's codec: a column whose kinds mix is stored rotated when that is narrower.
use crate::model::TermId;
use std::io::{self, ErrorKind};
use std::ops::Range;

pub(crate) const TAG_FOR: u8 = 0;
pub(crate) const TAG_RUNS: u8 = 1;
pub(crate) const TAG_DICT: u8 = 2;
pub(crate) use super::delta::TAG_DELTA;
const ROTATED: u8 = 0x80;
const TAG_BITS: u32 = 4;
const MAX_ROWS: usize = 256;

fn invalid(message: &'static str) -> io::Error { io::Error::new(ErrorKind::InvalidData, message) }
fn bit_width(span: u64) -> u8 { (64 - span.leading_zeros()) as u8 }
fn rot(v: u64, rotated: bool) -> u64 { if rotated { v.rotate_left(TAG_BITS) } else { v } }
fn unrot(v: u64, rotated: bool) -> u64 { if rotated { v.rotate_right(TAG_BITS) } else { v } }

/// One packed column inside a block: where its bits start and how to turn them back into an ID. 16 bytes, so a
/// `Layout` stays small enough to keep beside every cached block.
#[derive(Clone, Copy, Debug)]
struct Col { base: u64, at: u32, width: u8, rotated: bool }

impl Col {
    const EMPTY: Col = Col { base: 0, at: 0, width: 0, rotated: false };
    fn from_header(bytes: &[u8], at: usize) -> io::Result<(u64, u8, bool)> {
        let h = bytes.get(at..at + 9).ok_or_else(|| invalid("v6 block: truncated header"))?;
        let (width, rotated) = Self::from_flag(h[8])?;
        Ok((u64::from_le_bytes(h[..8].try_into().unwrap()), width, rotated))
    }
    fn from_flag(flag: u8) -> io::Result<(u8, bool)> {
        let width = flag & !ROTATED;
        if width > 64 { return Err(invalid("v6 block: column wider than 64 bits")) }
        Ok((width, flag & ROTATED != 0))
    }
    fn packed_len(&self, values: usize) -> usize { (values * self.width as usize).div_ceil(8) }
    /// The packed value of row `i`, without the base (bounds were checked when the layout was parsed).
    #[inline(always)]
    fn raw(&self, bytes: &[u8], i: usize) -> u64 {
        if self.width == 0 { return 0 }
        let bit = i * self.width as usize;
        let (at, shift) = (self.at as usize + bit / 8, (bit % 8) as u32);
        let v = match bytes.get(at..at + 16) {
            Some(w) => u128::from_le_bytes(w.try_into().unwrap()),
            None => { let mut buf = [0u8; 16]; buf[..bytes.len() - at].copy_from_slice(&bytes[at..]); u128::from_le_bytes(buf) }
        } >> shift;
        (v as u64) & (u64::MAX >> (64 - self.width))
    }
    #[inline(always)]
    fn get(&self, bytes: &[u8], i: usize) -> u64 { unrot(self.base.wrapping_add(self.raw(bytes, i)), self.rotated) }
    /// The packed values (without the base) of rows `from..from + out.len()`, column-at-a-time (#236): one loop per
    /// width, so the shift and mask are constants and no row branches. Rows whose 8-byte window would run past the
    /// block, and widths over 57 (a value can then straddle nine bytes), read through `raw`.
    fn unpack_into(&self, bytes: &[u8], from: usize, out: &mut [u64]) {
        let w = self.width as usize;
        if w == 0 { out.fill(0); return }
        let at = self.at as usize;
        // Row r's window starts at byte at + r*w/8 and needs 8 bytes: r <= ((len - at - 8 + 1) * 8 - 1) / w.
        let fast = match bytes.len().checked_sub(at + 8) {
            Some(room) if w <= 57 => (((room + 1) * 8 - 1) / w + 1).saturating_sub(from).min(out.len()),
            _ => 0,
        };
        unpack_fast(w, &bytes[at..], from, &mut out[..fast]);
        for (k, o) in out.iter_mut().enumerate().skip(fast) { *o = self.raw(bytes, from + k) }
    }
    /// Places the column at `*at` (for `values` values) and advances `*at` past it.
    fn place(&mut self, at: &mut usize, values: usize) { self.at = *at as u32; *at += self.packed_len(values) }
}

/// The `width`-bit values of rows `from..from + out.len()` of a column packed from byte `at` of `bytes` (#236): the
/// legacy codec's decode shares `Col::unpack_into`.
pub(super) fn unpack_column(bytes: &[u8], at: usize, width: u8, from: usize, out: &mut [u64]) {
    Col { base: 0, at: at as u32, width, rotated: false }.unpack_into(bytes, from, out)
}

/// `w`-bit values of rows `from..from + out.len()` from `src` (the column's first byte), every 8-byte window in
/// bounds (`Col::unpack_into` checks that), dispatched to a loop compiled for that width.
fn unpack_fast(w: usize, src: &[u8], from: usize, out: &mut [u64]) {
    // x86-64: 8 (AVX-512) or 4 (AVX2) rows per step, each lane gathering its own 8-byte window; the scalar loop
    // below finishes the tail. Same windows as the scalar loop, so the same bounds hold.
    #[cfg(target_arch = "x86_64")]
    let (from, out) = {
        let done = x86::unpack(w, src, from, out);
        (from + done, &mut out[done..])
    };
    #[inline(always)]
    fn by<const W: usize>(src: &[u8], from: usize, out: &mut [u64]) {
        let mask = u64::MAX >> (64 - W);
        for (k, o) in out.iter_mut().enumerate() {
            let bit = (from + k) * W;
            let word = u64::from_le_bytes(src[bit / 8..bit / 8 + 8].try_into().unwrap());
            *o = (word >> (bit % 8)) & mask;
        }
    }
    macro_rules! widths { ($($n:literal)*) => { match w { $($n => by::<$n>(src, from, out),)* _ => debug_assert!(out.is_empty()) } } }
    widths!(1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39
        40 41 42 43 44 45 46 47 48 49 50 51 52 53 54 55 56 57)
}

/// SIMD unpack for `unpack_fast` (#236): a lane per row reads the 8 little-endian bytes at `bit / 8` (a gather),
/// shifts right by `bit % 8` and masks to `w` bits, exactly as the scalar loop. Opt-in with `TRIPLELIGHT_SIMD=on`
/// (read once): on n2 (Cascade Lake) the gather was no faster than the width-specialised scalar loop.
#[cfg(target_arch = "x86_64")]
mod x86 {
    use std::arch::x86_64::*;
    use std::sync::OnceLock;

    #[derive(Clone, Copy, PartialEq)]
    enum Level { Off, Avx2, Avx512 }
    fn level() -> Level {
        static LEVEL: OnceLock<Level> = OnceLock::new();
        *LEVEL.get_or_init(|| {
            if std::env::var("TRIPLELIGHT_SIMD").as_deref() != Ok("on") { Level::Off }
            else if is_x86_feature_detected!("avx512f") { Level::Avx512 }
            else if is_x86_feature_detected!("avx2") { Level::Avx2 }
            else { Level::Off }
        })
    }
    /// Unpacks a prefix of `out` (a multiple of the lane count) and returns its length; `w` is 1..=57 and every
    /// row's 8-byte window is inside `src` (the caller's contract).
    pub(super) fn unpack(w: usize, src: &[u8], from: usize, out: &mut [u64]) -> usize {
        debug_assert!((1..=57).contains(&w));
        // SAFETY: the level was detected at run time; the windows are in bounds by the caller's contract.
        match level() {
            Level::Avx512 if out.len() >= 8 => unsafe { avx512(w, src, from, out) },
            Level::Avx2 | Level::Avx512 if out.len() >= 4 => unsafe { avx2(w, src, from, out) },
            _ => 0,
        }
    }
    #[target_feature(enable = "avx2")]
    unsafe fn avx2(w: usize, src: &[u8], from: usize, out: &mut [u64]) -> usize {
        let n = out.len() / 4 * 4;
        let (w64, f) = (w as i64, from as i64);
        let mask = _mm256_set1_epi64x((u64::MAX >> (64 - w)) as i64);
        let seven = _mm256_set1_epi64x(7);
        let step = _mm256_set1_epi64x(4 * w64);
        let mut bits = _mm256_setr_epi64x(f * w64, (f + 1) * w64, (f + 2) * w64, (f + 3) * w64);
        let base = src.as_ptr() as *const i64;
        let mut k = 0;
        while k < n {
            let words = unsafe { _mm256_i64gather_epi64::<1>(base, _mm256_srli_epi64::<3>(bits)) };
            let v = _mm256_and_si256(_mm256_srlv_epi64(words, _mm256_and_si256(bits, seven)), mask);
            unsafe { _mm256_storeu_si256(out.as_mut_ptr().add(k) as *mut __m256i, v) };
            bits = _mm256_add_epi64(bits, step);
            k += 4;
        }
        n
    }
    #[target_feature(enable = "avx512f")]
    unsafe fn avx512(w: usize, src: &[u8], from: usize, out: &mut [u64]) -> usize {
        let n = out.len() / 8 * 8;
        let (w64, f) = (w as i64, from as i64);
        let mask = _mm512_set1_epi64((u64::MAX >> (64 - w)) as i64);
        let seven = _mm512_set1_epi64(7);
        let step = _mm512_set1_epi64(8 * w64);
        let lane = _mm512_setr_epi64(0, 1, 2, 3, 4, 5, 6, 7);
        let mut bits = _mm512_add_epi64(_mm512_set1_epi64(f * w64), _mm512_mullo_epi64_emul(lane, w64));
        let base = src.as_ptr() as *const i64;
        let mut k = 0;
        while k < n {
            let words = unsafe { _mm512_i64gather_epi64::<1>(_mm512_srli_epi64::<3>(bits), base) };
            let v = _mm512_and_si512(_mm512_srlv_epi64(words, _mm512_and_si512(bits, seven)), mask);
            unsafe { _mm512_storeu_si512(out.as_mut_ptr().add(k) as *mut __m512i, v) };
            bits = _mm512_add_epi64(bits, step);
            k += 8;
        }
        n
    }
    /// `lane * w` for lanes 0..8 without AVX-512DQ's `vpmullq`: built once per call, so a scalar setr is enough.
    #[inline(always)]
    fn _mm512_mullo_epi64_emul(_lane: __m512i, w: i64) -> __m512i {
        unsafe { _mm512_setr_epi64(0, w, 2 * w, 3 * w, 4 * w, 5 * w, 6 * w, 7 * w) }
    }

    #[cfg(test)]
    mod tests {
        /// Every width 1..=57 and several start rows: the SIMD prefix equals the scalar windows.
        #[test]
        fn simd_unpack_matches_scalar() {
            let src: Vec<u8> = (0..4096u32).map(|i| (i.wrapping_mul(2654435761) >> 13) as u8).collect();
            for w in 1..=57usize {
                for from in [0usize, 1, 3, 7, 13] {
                    let rows = ((src.len() - 8) * 8 / w).saturating_sub(from).min(300);
                    // Both kernels directly (the dispatcher is opt-in), on the CPUs that have them.
                    let mut kernels: Vec<(&str, Vec<u64>, usize)> = Vec::new();
                    if is_x86_feature_detected!("avx2") {
                        let mut got = vec![0u64; rows];
                        let done = unsafe { super::avx2(w, &src, from, &mut got) };
                        kernels.push(("avx2", got, done));
                    }
                    if is_x86_feature_detected!("avx512f") {
                        let mut got = vec![0u64; rows];
                        let done = unsafe { super::avx512(w, &src, from, &mut got) };
                        kernels.push(("avx512", got, done));
                    }
                    for (name, got, done) in &kernels { for (k, g) in got[..*done].iter().enumerate() {
                        let bit = (from + k) * w;
                        let word = u64::from_le_bytes(src[bit / 8..bit / 8 + 8].try_into().unwrap());
                        assert_eq!(*g, (word >> (bit % 8)) & (u64::MAX >> (64 - w)), "{name} w={w} from={from} k={k}");
                    } }
                }
            }
        }
    }
}

/// Column 0 as a run table: run values, run starts (base 0) and the run count.
#[derive(Clone, Copy, Debug)]
struct Runs { vals: Col, starts: Col, n: u16 }
/// `TAG_DICT`: column 1's distinct values and column 2's per-entry bases (both `n` long). `cols[1]` then holds the
/// per-row dictionary indexes and `cols[2]` the per-row offsets from the entry's base (its `rotated` flag is column
/// 2's rotation; its base is unused).
#[derive(Clone, Copy, Debug)]
struct Dict { vals: Col, bases: Col, n: u16 }

/// Where each column of one block lives: parsed once from the block's headers, owned and `Copy` (under 200 bytes), so
/// a cache can keep it beside the block's bytes and build a `View` per hit for free (`Layout::view`). A block is one
/// of the fixed-position layouts (`TAG_FOR`, `TAG_RUNS`, `TAG_DICT`) or, in a generation-7 triple index, `TAG_DELTA`.
#[derive(Clone, Copy, Debug)]
pub(crate) enum Layout<const N: usize> {
    Packed(PackedLayout<N>),
    Delta(super::delta::Layout),
}

impl<const N: usize> Layout<N> {
    /// Parses the headers of a block of `rows` rows and checks that its sections exactly fill it. Values are not
    /// checked here; `View::decode` checks every one.
    pub(crate) fn parse(bytes: &[u8], rows: usize) -> io::Result<Self> {
        if bytes.first() == Some(&TAG_DELTA) {
            if N != 3 { return Err(invalid("v6 block: the delta layout holds triples only")) }
            return Ok(Layout::Delta(super::delta::Layout::parse(bytes, rows)?));
        }
        Ok(Layout::Packed(PackedLayout::parse(bytes, rows)?))
    }
    /// Rows in the block.
    pub(crate) fn rows(&self) -> usize {
        match self { Layout::Packed(l) => l.rows(), Layout::Delta(l) => l.rows() }
    }
    /// A view of `bytes`, which must be the block this layout was parsed from.
    pub(crate) fn view<'a>(&self, bytes: &'a [u8]) -> View<'a, N> {
        match self { Layout::Packed(l) => View::Packed(l.view(bytes)), Layout::Delta(l) => View::Delta(l.view(bytes)) }
    }
}

/// A parsed block: its bytes plus where each column lives.
pub(crate) enum View<'a, const N: usize> {
    Packed(PackedView<'a, N>),
    Delta(super::delta::View<'a>),
}

/// A delta row (always three columns) as an `N`-column row; only built when `N` is 3 (`Layout::parse`).
fn triple<const N: usize>(r: [u64; 3]) -> [TermId; N] { std::array::from_fn(|c| TermId(r[c])) }

impl<'a, const N: usize> View<'a, N> {
    /// `Layout::parse` then `Layout::view`.
    #[cfg(test)]
    pub(crate) fn parse(bytes: &'a [u8], rows: usize) -> io::Result<Self> { Ok(Layout::<N>::parse(bytes, rows)?.view(bytes)) }
    /// Row `i`.
    pub(crate) fn row(&self, i: usize) -> [TermId; N] {
        match self { View::Packed(v) => v.row(i), View::Delta(v) => triple(v.row(i)) }
    }
    /// The first row whose first `key.len()` columns are `>= key` (`key.len() <= N`), as `partition_point`.
    pub(crate) fn lower_bound(&self, key: &[TermId]) -> usize {
        match self {
            View::Packed(v) => v.lower_bound(key),
            View::Delta(v) => {
                let mut k = [0u64; 3];
                for (d, id) in k.iter_mut().zip(key) { *d = id.0 }
                v.lower_bound(&k[..key.len().min(3)])
            }
        }
    }
    /// Every row, fully checked.
    pub(crate) fn decode(&self) -> io::Result<Vec<[TermId; N]>> {
        match self { View::Packed(v) => v.decode(), View::Delta(v) => Ok(v.decode()?.into_iter().map(triple).collect()) }
    }
    /// Rows `from..to` appended to `out`, read in place (`PackedView::rows_into`; a delta block reads row by row).
    pub(crate) fn rows_into(&self, from: usize, to: usize, out: &mut Vec<[TermId; N]>) {
        match self {
            View::Packed(v) => v.rows_into(from, to, out),
            View::Delta(v) => out.extend((from..to).map(|i| triple(v.row(i)))),
        }
    }
}

/// The fixed-position layouts: every row of every column at a fixed bit position.
#[derive(Clone, Copy, Debug)]
pub(crate) struct PackedLayout<const N: usize> {

    rows: u16,
    /// The block's byte length, checked again when a view is built.
    len: u32,
    /// `TAG_RUNS`/`TAG_DICT`: column 0's run table. `cols[0]` is unused then.
    runs: Option<Runs>,
    dict: Option<Dict>,
    cols: [Col; N],
}

impl<const N: usize> PackedLayout<N> {
    /// Parses the headers of a block of `rows` rows and checks that the packed columns exactly fill it. Values are not
    /// checked here; `decode` checks every one.
    fn parse(bytes: &[u8], rows: usize) -> io::Result<Self> {
        if rows == 0 || rows > MAX_ROWS { return Err(invalid("v6 block: invalid row count")) }
        if bytes.len() > u32::MAX as usize { return Err(invalid("v6 block: too large")) }
        let tag = *bytes.first().ok_or_else(|| invalid("v6 block: empty"))?;
        let mut cols = [Col::EMPTY; N];
        let header_cols = |cols: &mut [Col; N], from: usize, mut at: usize| -> io::Result<usize> {
            for c in cols.iter_mut().skip(from) {
                let (base, width, rotated) = Col::from_header(bytes, at)?;
                *c = Col { base, width, rotated, at: 0 };
                at += 9;
            }
            Ok(at)
        };
        // The run table header shared by `TAG_RUNS` and `TAG_DICT`: (run count, values, starts), after the tag.
        let run_header = || -> io::Result<(usize, Col, Col)> {
            let n = u16::from_le_bytes(bytes.get(1..3).ok_or_else(|| invalid("v6 block: truncated run count"))?.try_into().unwrap()) as usize;
            if n == 0 || n > rows { return Err(invalid("v6 block: invalid run count")) }
            let (vbase, vwidth, vrot) = Col::from_header(bytes, 3)?;
            if vrot { return Err(invalid("v6 block: rotated first column")) }
            let swidth = *bytes.get(12).ok_or_else(|| invalid("v6 block: truncated header"))?;
            if swidth > 8 { return Err(invalid("v6 block: run starts wider than a row index")) }
            Ok((n, Col { base: vbase, width: vwidth, rotated: false, at: 0 }, Col { base: 0, width: swidth, rotated: false, at: 0 }))
        };
        let (runs, dict, mut at, first) = match tag {
            TAG_FOR => {
                let at = header_cols(&mut cols, 0, 1)?;
                if cols[0].rotated { return Err(invalid("v6 block: rotated first column")) }
                (None, None, at, 0)
            }
            TAG_RUNS => {
                let (n, mut vals, mut starts) = run_header()?;
                let mut at = header_cols(&mut cols, 1, 13)?;
                vals.place(&mut at, n);
                starts.place(&mut at, n);
                (Some(Runs { vals, starts, n: n as u16 }), None, at, 1)
            }
            TAG_DICT => {
                if N < 3 { return Err(invalid("v6 block: dictionary layout needs three columns")) }
                let (n, mut vals, mut starts) = run_header()?;
                let nd = u16::from_le_bytes(bytes.get(13..15).ok_or_else(|| invalid("v6 block: truncated dictionary size"))?.try_into().unwrap()) as usize;
                if nd == 0 || nd > rows { return Err(invalid("v6 block: invalid dictionary size")) }
                let (dbase, dwidth, drot) = Col::from_header(bytes, 15)?;
                let (bbase, bwidth, brot) = Col::from_header(bytes, 24)?;
                if drot || brot { return Err(invalid("v6 block: rotated dictionary")) }
                let iwidth = *bytes.get(33).ok_or_else(|| invalid("v6 block: truncated header"))?;
                if iwidth > 8 || (1usize << iwidth) < nd { return Err(invalid("v6 block: invalid dictionary index width")) }
                let (owidth, orot) = Col::from_flag(*bytes.get(34).ok_or_else(|| invalid("v6 block: truncated header"))?)?;
                cols[1] = Col { base: 0, width: iwidth, rotated: false, at: 0 };
                cols[2] = Col { base: 0, width: owidth, rotated: orot, at: 0 };
                let mut at = header_cols(&mut cols, 3, 35)?;
                vals.place(&mut at, n);
                starts.place(&mut at, n);
                let mut dvals = Col { base: dbase, width: dwidth, rotated: false, at: 0 };
                let mut bases = Col { base: bbase, width: bwidth, rotated: false, at: 0 };
                dvals.place(&mut at, nd);
                bases.place(&mut at, nd);
                (Some(Runs { vals, starts, n: n as u16 }), Some(Dict { vals: dvals, bases, n: nd as u16 }), at, 1)
            }
            _ => return Err(invalid("v6 block: unknown layout tag")),
        };
        for c in cols.iter_mut().skip(first) { c.place(&mut at, rows) }
        if at != bytes.len() { return Err(invalid("v6 block: columns do not fill the block")) }
        Ok(PackedLayout { rows: rows as u16, len: bytes.len() as u32, runs, dict, cols })
    }

    fn rows(&self) -> usize { self.rows as usize }
    fn view<'a>(&self, bytes: &'a [u8]) -> PackedView<'a, N> {
        assert_eq!(bytes.len(), self.len as usize, "v6 layout used with another block");
        PackedView { bytes, rows: self.rows as usize, runs: self.runs, dict: self.dict, cols: self.cols }
    }
}

/// A parsed fixed-position block: the bytes plus where each column lives.
#[derive(Clone, Debug)]
pub(crate) struct PackedView<'a, const N: usize> {
    bytes: &'a [u8],
    rows: usize,
    runs: Option<Runs>,
    dict: Option<Dict>,
    cols: [Col; N],
}

impl<const N: usize> PackedView<'_, N> {

    /// Column `c` (`c >= 1`) of row `i`. Column 0 under a run table needs the run index: use `row`.
    #[inline(always)]
    fn other(&self, c: usize, i: usize) -> u64 {
        if let Some(d) = &self.dict && c <= 2 {
            let k = self.cols[1].raw(self.bytes, i) as usize;
            if c == 1 { return d.vals.get(self.bytes, k) }
            let t = d.bases.get(self.bytes, k).wrapping_add(self.cols[2].raw(self.bytes, i));
            return unrot(t, self.cols[2].rotated);
        }
        self.cols[c].get(self.bytes, i)
    }
    fn run_start(&self, r: &Runs, j: usize) -> usize { if j < r.n as usize { r.starts.get(self.bytes, j) as usize } else { self.rows } }

    /// Rows `from..to` appended to `out`, column-at-a-time straight from the encoded bytes (#144: a scan of a cached
    /// encoded block reads only the rows it needs and allocates nothing but its output, where a decode built the
    /// whole block first). The block was fully checked when it was cached, so this only reads (`to <= rows`).
    pub(crate) fn rows_into(&self, from: usize, to: usize, out: &mut Vec<[TermId; N]>) {
        debug_assert!(from <= to && to <= self.rows);
        let base = out.len();
        out.resize(base + (to - from), [TermId(0); N]);
        let dst = &mut out[base..];
        let mut buf = [0u64; MAX_ROWS];
        let col = &mut buf[..to - from];
        for c in 0..N {
            self.column_into(c, from..to, col);
            for (r, &v) in dst.iter_mut().zip(col.iter()) { r[c] = TermId(v) }
        }
    }

    /// The row-at-a-time `rows_into` this replaced (#236), kept for the decode microbenchmark's A/B only.
    #[cfg(feature = "bench")]
    pub(crate) fn rows_into_rowwise(&self, from: usize, to: usize, out: &mut Vec<[TermId; N]>) {
        let base = out.len();
        out.resize(base + (to - from), [TermId(0); N]);
        let dst = &mut out[base..];
        match &self.runs {
            None => for (k, r) in dst.iter_mut().enumerate() { r[0] = TermId(self.other(0, from + k)) },
            Some(_) => for (k, r) in dst.iter_mut().enumerate() { r[0] = self.row(from + k)[0] },
        }
        for c in 1..N { for (k, r) in dst.iter_mut().enumerate() { r[c] = TermId(self.other(c, from + k)) } }
    }

    /// Column `c` of rows `rows` as final IDs into `out` (`out.len() == rows.len()`), column-at-a-time from the
    /// encoded bytes (#236): run table and per-block dictionary expanded, base added, rotation undone, one
    /// width-specialised unpack per packed column and no per-row branch on the layout. Reads only (the block was
    /// fully checked when it was cached).
    pub(crate) fn column_into(&self, c: usize, rows: Range<usize>, out: &mut [u64]) {
        debug_assert!(c < N && rows.end <= self.rows && out.len() == rows.len());
        let from = rows.start;
        if c == 0 && let Some(runs) = &self.runs {
            // The run holding row `from`, then forward run by run.
            let (mut lo, mut hi) = (0usize, runs.n as usize);
            while hi - lo > 1 { let m = (lo + hi) / 2; if self.run_start(runs, m) <= from { lo = m } else { hi = m } }
            let (mut j, mut i) = (lo, from);
            while i < rows.end {
                let end = self.run_start(runs, j + 1).min(rows.end);
                out[i - from..end - from].fill(runs.vals.get(self.bytes, j));
                i = end;
                j += 1;
            }
            return
        }
        if let Some(d) = &self.dict && c <= 2 {
            // Column 1 is one table lookup per row and column 2 one add per row, both tables unpacked once.
            let n = d.n as usize;
            let mut idx = [0u64; MAX_ROWS];
            let idx = &mut idx[..out.len()];
            self.cols[1].unpack_into(self.bytes, from, idx);
            let mut table = [0u64; MAX_ROWS];
            if c == 1 {
                d.vals.unpack_into(self.bytes, 0, &mut table[..n]);
                for (o, &k) in out.iter_mut().zip(idx.iter()) { *o = d.vals.base.wrapping_add(table[k as usize & (MAX_ROWS - 1)]) }
            } else {
                d.bases.unpack_into(self.bytes, 0, &mut table[..n]);
                let off = self.cols[2];
                off.unpack_into(self.bytes, from, out);
                let b0 = d.bases.base;
                for (o, &k) in out.iter_mut().zip(idx.iter()) { *o = b0.wrapping_add(table[k as usize & (MAX_ROWS - 1)]).wrapping_add(*o) }
                if off.rotated { for o in out.iter_mut() { *o = o.rotate_right(TAG_BITS) } }
            }
            return
        }
        let col = self.cols[c];
        col.unpack_into(self.bytes, from, out);
        for o in out.iter_mut() { *o = col.base.wrapping_add(*o) }
        if col.rotated { for o in out.iter_mut() { *o = o.rotate_right(TAG_BITS) } }
    }

    /// Row `i`.
    pub(crate) fn row(&self, i: usize) -> [TermId; N] {
        let first = match &self.runs {
            None => self.cols[0].get(self.bytes, i),
            Some(r) => {
                // The run holding row i: the last start <= i.
                let (mut lo, mut hi) = (0usize, r.n as usize);
                while hi - lo > 1 { let m = (lo + hi) / 2; if self.run_start(r, m) <= i { lo = m } else { hi = m } }
                r.vals.get(self.bytes, lo)
            }
        };
        std::array::from_fn(|c| TermId(if c == 0 { first } else { self.other(c, i) }))
    }

    /// The first row whose first `key.len()` columns are `>= key` (`key.len() <= N`): `partition_point` over the
    /// rows, by binary search on the encoded bytes.
    pub(crate) fn lower_bound(&self, key: &[TermId]) -> usize {
        debug_assert!(key.len() <= N);
        if key.is_empty() { return 0 }
        let (lo, hi, from) = match &self.runs {
            None => (0, self.rows, 0),
            Some(r) => {
                let n = r.n as usize;
                let (mut lo, mut hi) = (0usize, n);
                while lo < hi { let m = (lo + hi) / 2; if r.vals.get(self.bytes, m) < key[0].0 { lo = m + 1 } else { hi = m } }
                let start = self.run_start(r, lo);
                if lo == n || r.vals.get(self.bytes, lo) > key[0].0 || key.len() == 1 { return start }
                (start, self.run_start(r, lo + 1), 1)
            }
        };
        let less = |i: usize| -> bool {
            for (c, k) in key.iter().enumerate().skip(from) {
                let v = if c == 0 { self.cols[0].get(self.bytes, i) } else { self.other(c, i) };
                if v != k.0 { return v < k.0 }
            }
            false
        };
        let (mut lo, mut hi) = (lo, hi);
        while lo < hi {
            let m = (lo + hi) / 2;
            if less(m) { lo = m + 1 } else { hi = m }
        }
        lo
    }

    /// Every row, fully checked: IDs nonzero and in range, rows strictly increasing, run starts well formed,
    /// dictionary indexes in range, padding zero.
    pub(crate) fn decode(&self) -> io::Result<Vec<[TermId; N]>> {
        let mut out = vec![[TermId(0); N]; self.rows];
        match &self.runs {
            None => for (i, r) in out.iter_mut().enumerate() { r[0] = TermId(self.cols[0].get(self.bytes, i)) },
            Some(r) => {
                if r.starts.get(self.bytes, 0) != 0 { return Err(invalid("v6 block: first run does not start at row 0")) }
                for j in 0..r.n as usize {
                    let (s, e) = (self.run_start(r, j), self.run_start(r, j + 1));
                    if s >= e || e > self.rows { return Err(invalid("v6 block: run starts not increasing")) }
                    let v = r.vals.get(self.bytes, j);
                    for row in &mut out[s..e] { row[0] = TermId(v) }
                }
            }
        }
        let mut packed: Vec<(Col, usize)> = Vec::with_capacity(N + 4);
        if let Some(r) = &self.runs { packed.push((r.vals, r.n as usize)); packed.push((r.starts, r.n as usize)) }
        if let Some(d) = &self.dict {
            let n = d.n as usize;
            // Column-at-a-time (#143 round 4): the dictionary and the per-entry bases unpacked once, then column 1 is
            // one table lookup per row and column 2 one add per row. Round 5 (#177): both tables live on the stack
            // (a block has at most MAX_ROWS rows, so at most MAX_ROWS entries), so a hit allocates nothing for them.
            if n > MAX_ROWS { return Err(invalid("v6 block: dictionary larger than the block")) }
            let (mut vals, mut bases) = ([0u64; MAX_ROWS], [0u64; MAX_ROWS]);
            for k in 0..n { vals[k] = d.vals.get(self.bytes, k); bases[k] = d.bases.get(self.bytes, k) }
            let (idx, off) = (self.cols[1], self.cols[2]);
            for (i, row) in out.iter_mut().enumerate() {
                let k = idx.raw(self.bytes, i) as usize;
                if k >= n { return Err(invalid("v6 block: dictionary index out of range")) }
                let t = bases[k].checked_add(off.raw(self.bytes, i)).ok_or_else(|| invalid("v6 block: ID overflow"))?;
                row[1] = TermId(vals[k]);
                row[2] = TermId(unrot(t, off.rotated));
            }
            packed.push((d.vals, n));
            packed.push((d.bases, n));
            packed.push((idx, self.rows));
            packed.push((Col { base: 0, ..off }, self.rows));
            for c in 3..N { for (i, r) in out.iter_mut().enumerate() { r[c] = TermId(self.cols[c].get(self.bytes, i)) } }
            for c in 3..N { packed.push((self.cols[c], self.rows)) }
        } else {
            for c in 1..N { for (i, r) in out.iter_mut().enumerate() { r[c] = TermId(self.cols[c].get(self.bytes, i)) } }
            let first = if self.runs.is_some() { 1 } else { 0 };
            for c in first..N { packed.push((self.cols[c], self.rows)) }
        }
        // Padding after each packed column is zero, and no value overflows its base.
        for (col, values) in packed {
            let used = values * col.width as usize;
            let at = col.at as usize;
            if !used.is_multiple_of(8) && self.bytes[at + used / 8] >> (used % 8) != 0 { return Err(invalid("v6 block: nonzero padding")) }
            if (0..values).any(|i| col.base.checked_add(col.raw(self.bytes, i)).is_none()) { return Err(invalid("v6 block: ID overflow")) }
        }
        if out.iter().any(|r| r.iter().any(|id| id.0 == 0)) || !out.windows(2).all(|w| w[0] < w[1]) {
            return Err(invalid("v6 block: rows not nonzero and strictly increasing"))
        }
        Ok(out)
    }
}

/// Packed bytes of one column of `values` values with `width` bits each.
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
        let rotated = span(&|v| v.rotate_left(TAG_BITS));
        if rotated.1 < plain.1 { return (rotated.0, rotated.1, true) }
    }
    (plain.0, plain.1, false)
}

fn header(out: &mut Vec<u8>, (base, width, rotated): (u64, u8, bool)) {
    out.extend_from_slice(&base.to_le_bytes());
    out.push(if rotated { width | ROTATED } else { width });
}

fn stored((base, _, rotated): (u64, u8, bool), v: u64) -> u64 { rot(v, rotated) - base }

/// `TAG_DICT` for `rows` (run table already computed), if column 2's per-entry widths allow it.
fn encode_dict<const N: usize>(rows: &[[TermId; N]], frames: &[(u64, u8, bool); N], run_vals: &[u64], run_starts: &[u64], rotate: bool) -> Vec<u8> {
    let mut dict: Vec<u64> = rows.iter().map(|r| r[1].0).collect();
    dict.sort_unstable();
    dict.dedup();
    let index = |v: u64| dict.binary_search(&v).unwrap();
    // Per-entry frame of column 2: one base per dictionary entry, one width for the block; rotated if narrower.
    let per_entry = |rotated: bool| -> (Vec<u64>, u8) {
        let mut lo = vec![u64::MAX; dict.len()];
        let mut hi = vec![0u64; dict.len()];
        for r in rows {
            let (k, v) = (index(r[1].0), rot(r[2].0, rotated));
            lo[k] = lo[k].min(v);
            hi[k] = hi[k].max(v);
        }
        let width = lo.iter().zip(&hi).map(|(l, h)| bit_width(h - l)).max().unwrap_or(0);
        (lo, width)
    };
    let (mut bases, mut owidth, mut orot) = { let (b, w) = per_entry(false); (b, w, false) };
    if rotate {
        let (b, w) = per_entry(true);
        if w < owidth { (bases, owidth, orot) = (b, w, true) }
    }
    let vf = frame(run_vals.iter().copied(), false);
    let sw = bit_width(*run_starts.last().unwrap());
    let df = frame(dict.iter().copied(), false);
    let bf = frame(bases.iter().copied(), false);
    let iw = bit_width(dict.len() as u64 - 1);
    let mut out = vec![TAG_DICT];
    out.extend_from_slice(&(run_vals.len() as u16).to_le_bytes());
    header(&mut out, vf);
    out.push(sw);
    out.extend_from_slice(&(dict.len() as u16).to_le_bytes());
    header(&mut out, df);
    header(&mut out, bf);
    out.push(iw);
    out.push(if orot { owidth | ROTATED } else { owidth });
    for f in &frames[3..] { header(&mut out, *f) }
    packed(&mut out, run_vals.iter().map(|&v| v - vf.0), vf.1);
    packed(&mut out, run_starts.iter().copied(), sw);
    packed(&mut out, dict.iter().map(|&v| v - df.0), df.1);
    packed(&mut out, bases.iter().map(|&v| v - bf.0), bf.1);
    packed(&mut out, rows.iter().map(|r| index(r[1].0) as u64), iw);
    packed(&mut out, rows.iter().map(|r| rot(r[2].0, orot) - bases[index(r[1].0)]), owidth);
    for (c, f) in frames.iter().enumerate().skip(3) { packed(&mut out, rows.iter().map(|r| stored(*f, r[c].0)), f.1) }
    out
}

/// The layouts a writer may choose beyond `TAG_FOR` and `TAG_RUNS`, which every searchable file may hold. An
/// `RDFIDX06`/`RDFQIX04` file holds only those two, so readers of that format can read it; the generation-7 index
/// (`RDFIDX07`, next-gen L2 #177) adds the dictionary and delta layouts where the L2 gate's rulings put them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Layouts { dict: bool, delta: bool }
impl Layouts {
    /// `RDFIDX06`/`RDFQIX04`: `TAG_FOR` and `TAG_RUNS` only.
    pub(crate) const V6: Layouts = Layouts { dict: false, delta: false };
    /// Every layout (tests).
    #[cfg(test)]
    pub(crate) const ALL: Layouts = Layouts { dict: true, delta: true };
    /// Generation 7's choice for one triple order: `TAG_DICT` on spo (arm D; round 5: 4.11/4.23 B/t) and `TAG_DELTA`
    /// on pso, pos and osp (arm DE; round 6: pso+osp 23-26% smaller; round 7 passed pos after the cheaper decode:
    /// 29-36% smaller, scan 1.12-1.14x the fastest layout; its seeks guarded by the gate).
    pub(crate) fn generation7(order: crate::model::Perm) -> Layouts {
        use crate::model::Perm;
        Layouts { dict: order == Perm::Spo, delta: matches!(order, Perm::Pso | Perm::Pos | Perm::Osp) }
    }
}

/// Encodes 1-256 sorted, unique rows, keeping the smallest layout `layouts` allows (`rotate`: columns after the first
/// may be tag-rotated).
pub(crate) fn encode<const N: usize>(rows: &[[TermId; N]], rotate: bool, layouts: Layouts) -> io::Result<Vec<u8>> {
    let [f, r, d] = encode_each(rows, rotate)?;
    let f = f.expect("TAG_FOR always encodes");
    let d = d.filter(|_| layouts.dict);
    let e = if layouts.delta && N == 3 { Some(super::delta::encode(&rows.iter().map(|r| [r[0].0, r[1].0, r[2].0]).collect::<Vec<_>>())?) } else { None };
    // Ties keep the earlier layout (FOR, then runs, then dictionary, then delta), as before.
    Ok([r, d, e].into_iter().flatten().fold(f, |best, x| if x.len() < best.len() { x } else { best }))
}

/// Every layout `rows` can be written in: `[TAG_FOR, TAG_RUNS if column 0 has a repeat, TAG_DICT if N >= 3]`.
/// `encode` keeps the smallest; the round 5 microbenchmark (#177, `bench` feature) times each one.
pub(crate) fn encode_each<const N: usize>(rows: &[[TermId; N]], rotate: bool) -> io::Result<[Option<Vec<u8>>; 3]> {
    if rows.is_empty() || rows.len() > MAX_ROWS { return Err(invalid("invalid block row count")) }
    if !rows.windows(2).all(|w| w[0] < w[1]) { return Err(invalid("unsorted block")) }
    let col = |c: usize| rows.iter().map(move |r| r[c].0);
    let frames: [(u64, u8, bool); N] = std::array::from_fn(|c| frame(col(c), c > 0 && rotate));
    let mut plain = vec![TAG_FOR];
    for f in frames { header(&mut plain, f) }
    for (c, f) in frames.iter().enumerate() { packed(&mut plain, col(c).map(|v| stored(*f, v)), f.1) }

    let mut run_vals = Vec::new();
    let mut run_starts = Vec::new();
    for (i, r) in rows.iter().enumerate() { if i == 0 || r[0] != rows[i - 1][0] { run_vals.push(r[0].0); run_starts.push(i as u64) } }
    let mut out = [Some(plain), None, None];
    if run_vals.len() < rows.len() {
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
        out[1] = Some(runs);
    }
    if N >= 3 { out[2] = Some(encode_dict(rows, &frames, &run_vals, &run_starts, rotate)) }
    Ok(out)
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

    /// spo-shaped rows: few subjects, a handful of predicates, and each predicate's objects in its own narrow range
    /// far from the others' (so a per-entry base pays off), some of them literals.
    fn spo_block(seed: &mut u64, len: usize, subjects: u64, preds: u64) -> Vec<[TermId; 3]> {
        let mut v: Vec<[TermId; 3]> = (0..len * 2).map(|_| {
            let p = 1 + rng(seed) % preds;
            let o = (p << 40) + rng(seed) % 4096;
            let o = if p.is_multiple_of(3) { o | (5u64 << 60) } else { o };
            [TermId(1 << 20 | (rng(seed) % subjects)), TermId(p), TermId(o)]
        }).collect();
        v.sort_unstable(); v.dedup(); v.truncate(len); v
    }

    fn check<const N: usize>(rows: &[[TermId; N]]) -> u8 {
        let bytes = encode(rows, true, Layouts::ALL).unwrap();
        // A cache keeps the owned layout beside the bytes and builds a view per hit (#144).
        let layout = Layout::<N>::parse(&bytes, rows.len()).unwrap();
        assert!(std::mem::size_of::<Layout<N>>() <= 200, "layout stays small: {}", std::mem::size_of::<Layout<N>>());
        assert_eq!(layout.rows(), rows.len());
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
        // Column-at-a-time (#236): every column of every slice equals that column of the rows.
        if let View::Packed(p) = &view {
            for c in 0..N {
                for (from, to) in [(0, rows.len()), (rows.len() / 3, rows.len()), (rows.len() - 1, rows.len()), (1.min(rows.len()), (rows.len() * 2 / 3).max(1))] {
                    let mut got = vec![7u64; to - from];
                    p.column_into(c, from..to, &mut got);
                    assert!(got.iter().zip(&rows[from..to]).all(|(g, r)| *g == r[c].0), "column {c} rows {from}..{to}");
                }
            }
        }
        bytes[0]
    }

    /// Every layout round-trips, and `lower_bound` on the encoded bytes equals `partition_point` on the rows for every
    /// prefix length, keys inside and between runs, before the first row and past the last, triples and quads.
    #[test]
    fn blocks_round_trip_and_seek_like_partition_point() {
        let mut seed = 0x9e37_79b9_7f4a_7c15;
        let mut tags = [0usize; 4];
        // (256, 256, 1 << 62): columns wider than 57 bits, which `unpack_into` reads through `raw`.
        for (len, runs, spread) in [(256, 3, 50_000), (256, 40, 1 << 40), (256, 256, 300), (1, 1, 10), (37, 5, 9), (200, 1, 1 << 20), (256, 256, 1 << 62)] {
            tags[check::<3>(&block::<3>(&mut seed, len, runs, spread)) as usize] += 1;
            tags[check::<4>(&block::<4>(&mut seed, len, runs, spread)) as usize] += 1;
        }
        for (len, subjects, preds) in [(256, 4, 6), (256, 30, 12), (100, 2, 2), (256, 1, 1), (2, 1, 2)] {
            tags[check::<3>(&spo_block(&mut seed, len, subjects, preds)) as usize] += 1;
        }
        assert!(tags.iter().all(|&n| n > 0), "every layout exercised: {tags:?}");
    }

    /// The dictionary layout is what makes spo small: on spo-shaped blocks it beats both other layouts.
    #[test]
    fn dictionary_layout_is_smallest_on_spo_shaped_blocks() {
        let mut seed = 11;
        let rows = spo_block(&mut seed, 256, 8, 10);
        let bytes = encode(&rows, true, Layouts::ALL).unwrap();
        assert_eq!(bytes[0], TAG_DICT, "{} bytes", bytes.len());
        assert!(bytes.len() * 2 < 256 * 9, "well under half of a FOR-all block: {} bytes", bytes.len());
    }

    /// A damaged block is rejected, never decoded into wrong rows: every single-byte change either fails `parse` or
    /// `decode`, or (if it lands in a value) breaks the strict order, which `decode` checks.
    #[test]
    fn damaged_blocks_are_rejected_or_detected() {
        let mut seed = 7;
        let spo = spo_block(&mut seed, 256, 4, 6);
        for rows in [block::<3>(&mut seed, 256, 3, 50_000), block::<3>(&mut seed, 256, 256, 1 << 30), spo] {
            let bytes = encode(&rows, true, Layouts::ALL).unwrap();
            assert!(View::<3>::parse(&bytes[..bytes.len() - 1], rows.len()).is_err(), "truncated");
            assert!(View::<3>::parse(&bytes, rows.len() + 1).is_err(), "wrong row count");
            let mut bad_tag = bytes.clone(); bad_tag[0] = 9;
            assert!(View::<3>::parse(&bad_tag, rows.len()).is_err(), "unknown tag");
            for at in 0..bytes.len() {
                let mut b = bytes.clone(); b[at] ^= 0x40;
                if let Ok(v) = View::<3>::parse(&b, rows.len()) && let Ok(got) = v.decode() { assert_ne!(got, rows, "byte {at} changed but decoded the same rows") }
            }
        }
        assert!(encode::<3>(&[[TermId(2), TermId(1), TermId(1)], [TermId(1), TermId(1), TermId(1)]], true, Layouts::ALL).is_err(), "unsorted");
    }
}
