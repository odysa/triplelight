//! Experimental directory for dictionary-coded triples with ordinary V5 payloads.
//! The encoder omits repeated POS prefixes. Two bytes on the first repeat can
//! name both ends of the posting. The reader checks them against decoded rows
//! before using them to answer a subsequent range request.
use super::reserve;
use crate::disk_index::{BLOCK_ROWS, invalid};
use crate::model::TermId;
use std::{
    io,
    ops::Range,
    sync::atomic::{AtomicU64, Ordering},
};

#[cfg(test)]
mod tests;

const LITERAL: &[u8; 8] = b"TLSDIR01";
const REPEATED: &[u8; 8] = b"TLSDIR02";
const OFFSETS: &[u8; 8] = b"TLSDIR03";
const PAYLOAD: u64 = (1 << 29) - 1;
const PREFIX_FLAG: u8 = 128;
const HEADER: usize = crate::block_codec::header_len(3);
const _: () = assert!(BLOCK_ROWS == 256);
const WIDTH_UNIT: usize = BLOCK_ROWS as usize / 8;

const fn frame_len(width: u8) -> u64 {
    HEADER as u64 + WIDTH_UNIT as u64 * width as u64
}

/// A full frame has at least one nonconstant bit. The last short
/// frame can be a single triple with no lane payload.
pub(super) const fn minimum_payload(rows: u64) -> u64 {
    let tail = if rows.is_multiple_of(BLOCK_ROWS) {
        0
    } else {
        HEADER as u64
    };
    frame_len(1) * (rows / BLOCK_ROWS) + tail
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Layout {
    Literal,
    Repeated,
    Offsets,
}

impl Layout {
    /// Enforce the compact domain on the whole frame, even if every
    /// out-of-domain value is hidden before a representable fence.
    fn check_rows<const N: usize>(self, rows: &[[TermId; N]]) -> io::Result<()> {
        let pos = self != Self::Literal;
        if N != 3
            || rows.is_empty()
            || rows
                .iter()
                .any(|row| (pos && row[0].0 >> 60 != 1) || row.iter().any(|&id| !supported(id)))
        {
            return Err(invalid("unsupported compact directory IDs"));
        }
        Ok(())
    }

    pub(crate) fn requested() -> Option<Self> {
        match std::env::var("TL_SLIM_V5").as_deref() {
            Ok("offsets") => Some(Self::Offsets),
            Ok("repeat") => Some(Self::Repeated),
            Ok("literal") => Some(Self::Literal),
            _ => None,
        }
    }

    pub(crate) fn for_order(self, pos: bool) -> Self {
        if pos { self } else { Self::Literal }
    }

    pub(in crate::disk_index) fn from_magic(magic: &[u8]) -> Option<Self> {
        match magic {
            x if x == LITERAL => Some(Self::Literal),
            x if x == REPEATED => Some(Self::Repeated),
            x if x == OFFSETS => Some(Self::Offsets),
            _ => None,
        }
    }

    pub(in crate::disk_index) fn header(self, rows: u64, bytes: usize) -> [u8; 24] {
        let magic = match self {
            Self::Literal => LITERAL,
            Self::Repeated => REPEATED,
            Self::Offsets => OFFSETS,
        };
        let mut header = [0; 24];
        header[..8].copy_from_slice(magic);
        header[8..16].copy_from_slice(&rows.to_le_bytes());
        header[16..].copy_from_slice(&(bytes as u64).to_le_bytes());
        header
    }

    /// Bound an untrusted variable-length directory before allocating it.
    pub(in crate::disk_index) fn length(self, rows: u64, claimed: u64) -> io::Result<u64> {
        let frames = rows.div_ceil(BLOCK_ROWS);
        let extra = if rows.is_multiple_of(BLOCK_ROWS) {
            0
        } else {
            2
        };
        let min = if self == Self::Literal { 17 } else { 9 };
        if !(frames * min + extra..=frames * 17 + extra).contains(&claimed) {
            return Err(invalid("bad compact directory length"));
        }
        Ok(claimed)
    }
}

// Identical ID domain to the external builder's 12-byte scratch records.
// On disk use little endian, as for the original V5 directory.
fn supported(id: TermId) -> bool {
    let tag = id.0 >> 60;
    let ordinal = id.0 & ((1u64 << 60) - 1);
    (1..=4).contains(&tag) && ordinal <= PAYLOAD
}

fn compact(id: TermId) -> u32 {
    (((id.0 >> 60) << 29) | (id.0 & PAYLOAD)) as u32
}

fn unpack(word: u32) -> io::Result<TermId> {
    let tag = u64::from(word >> 29);
    if !(1..=4).contains(&tag) {
        return Err(invalid("bad compact fence tag"));
    }
    Ok(TermId((tag << 60) | (u64::from(word) & PAYLOAD)))
}

fn pair<const N: usize>(row: &[TermId; N]) -> [TermId; 2] {
    [row[0], row[1]]
}

fn suffix<const N: usize>(rows: &[[TermId; N]], key: [TermId; 2]) -> u8 {
    let start = rows.partition_point(|r| pair(r) < key);
    (rows.len() - start - 1) as u8
}

pub(in crate::disk_index) struct Encoder {
    layout: Layout,
    previous: Option<[TermId; 2]>,
    tail: u8,
    head_slot: Option<usize>,
}

impl Encoder {
    pub(in crate::disk_index) fn new(layout: Layout) -> Self {
        Self {
            layout,
            previous: None,
            tail: 0,
            head_slot: None,
        }
    }

    pub(in crate::disk_index) fn push<const N: usize>(
        &mut self,
        out: &mut Vec<u8>,
        rows: &[[TermId; N]],
        payload: &[u8],
    ) -> io::Result<()> {
        let pos = self.layout != Layout::Literal;
        self.layout.check_rows(rows)?;
        let last = rows.last().unwrap();
        let key = pair(last);
        let repeat = pos && self.previous == Some(key);
        // Each lane occupies exactly 32 bytes per bit on a full frame.
        // POS has <=29 delta bits and <=33 bits for each rotated lane.
        let width = if rows.len() == BLOCK_ROWS as usize {
            let body = payload
                .len()
                .checked_sub(HEADER)
                .ok_or_else(|| invalid("short V5 payload"))?;
            let max = if pos { 95 } else { 192 };
            if !body.is_multiple_of(WIDTH_UNIT) || !(1..=max).contains(&(body / WIDTH_UNIT)) {
                return Err(invalid("bad V5 lane widths"));
            }
            (body / WIDTH_UNIT) as u8
        } else {
            0
        };
        out.push(width | if repeat { PREFIX_FLAG } else { 0 });
        out.extend_from_slice(&crate::block_codec::crc32c(payload).to_le_bytes());
        out.extend_from_slice(&compact(last[2]).to_le_bytes());
        if !repeat {
            out.extend_from_slice(&compact(key[0]).to_le_bytes());
            out.extend_from_slice(&compact(key[1]).to_le_bytes());
        }
        if self.layout == Layout::Offsets {
            if repeat {
                if self.head_slot.is_none() {
                    out.push(self.tail);
                    self.head_slot = Some(out.len());
                    out.push(0); // End of file has no following head.
                }
            } else {
                if let Some(slot) = self.head_slot.take() {
                    let previous = self.previous.unwrap();
                    out[slot] = rows.partition_point(|r| pair(r) == previous) as u8;
                }
                self.tail = suffix(rows, key);
            }
        }
        if width == 0 {
            let len = u16::try_from(payload.len()).map_err(|_| invalid("oversize V5 tail"))?;
            out.extend_from_slice(&len.to_le_bytes());
        }
        self.previous = Some(key);
        Ok(())
    }
}

pub(in crate::disk_index) struct Decoder<'a> {
    layout: Layout,
    raw: &'a [u8],
    rows: u64,
    previous: Option<[TermId; 2]>,
    repeated: bool,
    head: u8,
    cells: Vec<[u8; 2]>,
}

impl<'a> Decoder<'a> {
    pub(in crate::disk_index) fn new(
        layout: Layout,
        raw: &'a [u8],
        rows: u64,
        blocks: usize,
    ) -> io::Result<Self> {
        let mut cells = Vec::new();
        if layout == Layout::Offsets {
            cells = reserve(blocks)?;
            cells.resize(blocks, [0, 0]);
        }
        Ok(Self {
            layout,
            raw,
            rows,
            previous: None,
            repeated: false,
            head: 0,
            cells,
        })
    }

    fn take<const W: usize>(&mut self) -> io::Result<[u8; W]> {
        let (head, rest) = self
            .raw
            .split_first_chunk::<W>()
            .ok_or_else(|| invalid("short compact directory"))?;
        self.raw = rest;
        Ok(*head)
    }

    pub(in crate::disk_index) fn entry<const N: usize>(
        &mut self,
        i: usize,
    ) -> io::Result<([TermId; N], u32, u64)> {
        let [flags] = self.take()?;
        let pos = self.layout != Layout::Literal;
        let repeat = pos && flags & PREFIX_FLAG != 0;
        let width = if pos { flags & !PREFIX_FLAG } else { flags };
        let checksum = u32::from_le_bytes(self.take()?);
        let third = unpack(u32::from_le_bytes(self.take()?))?;
        let n = (self.rows - (i as u64) * BLOCK_ROWS).min(BLOCK_ROWS);
        let key = if repeat {
            let previous = self
                .previous
                .ok_or_else(|| invalid("first fence repeats"))?;
            if !self.repeated && self.layout == Layout::Offsets {
                let [tail, head] = self.take()?;
                self.cells[i - 1][0] = tail;
                self.head = head;
            }
            previous
        } else {
            let first = unpack(u32::from_le_bytes(self.take()?))?;
            let second = unpack(u32::from_le_bytes(self.take()?))?;
            let key = [first, second];
            if pos && (first.0 >> 60 != 1 || self.previous == Some(key)) {
                return Err(invalid("noncanonical POS fence"));
            }
            if self.layout == Layout::Offsets {
                if u64::from(self.head) >= n {
                    return Err(invalid("bad POS head length"));
                }
                self.cells[i][1] = self.head;
                self.head = 0;
            }
            key
        };
        self.previous = Some(key);
        self.repeated = repeat;
        let len = if n == BLOCK_ROWS {
            let max = if pos { 95 } else { 192 };
            if !(1..=max).contains(&width) {
                return Err(invalid("invalid compact frame width"));
            }
            frame_len(width)
        } else {
            let len = u64::from(u16::from_le_bytes(self.take()?));
            if width != 0 || !(HEADER as u64..=HEADER as u64 + n * 24).contains(&len) {
                return Err(invalid("invalid compact final length"));
            }
            len
        };
        let mut row = [TermId(0); N];
        row[..2].copy_from_slice(&key);
        row[2] = third;
        Ok((row, checksum, len))
    }

    pub(in crate::disk_index) fn finish(self) -> io::Result<Option<Box<Offsets>>> {
        if !self.raw.is_empty() || self.head != 0 {
            return Err(invalid("invalid compact directory tail"));
        }
        if self.layout == Layout::Offsets {
            Ok(Some(Box::new(Offsets::new(self.cells)?)))
        } else {
            Ok(None)
        }
    }
}

/// A read-time choice only. The writing layout, frame codec and proof cache
/// are independent. Resolve it once per compact index, never per lookup.
#[derive(Clone, Copy)]
pub(in crate::disk_index) struct Validation {
    layout: Option<Layout>,
    mode: Mode,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Scalar,
    Fold,
    Group,
    Cuts,
    Both,
}

impl Validation {
    pub(in crate::disk_index) fn new(layout: Option<Layout>) -> Self {
        let requested = layout.and_then(|_| std::env::var("TL_SLIM_READ").ok());
        let mode = match requested.as_deref() {
            Some("fold") => Mode::Fold,
            Some("group") => Mode::Group,
            Some("cuts") => Mode::Cuts,
            Some("both") => Mode::Both,
            _ => Mode::Scalar,
        };
        Self { layout, mode }
    }

    /// Packed readers check the checksum, strict order and both fences.
    /// Can those checks alone prove every compact-directory obligation?
    /// Inside (previous, last] a common pair and tag confine every row
    /// to a single contiguous range of supported IDs. The directory
    /// parser assigns no head or suffix count to a repeated-pair frame.
    /// Otherwise use the ordinary decoder, including on a change of tag.
    #[inline]
    pub(in crate::disk_index) fn allows_packed(self, i: usize, fences: &[[TermId; 3]]) -> bool {
        if self.layout.is_none() {
            return true;
        }
        if i == 0 {
            return false;
        }
        let (previous, last) = (&fences[i - 1], &fences[i]);
        pair(previous) == pair(last) && previous[2].0 >> 60 == last[2].0 >> 60
    }

    /// A false result keeps the original scalar checks and diagnostics.
    /// Only a complete proof replaces the order, zero and ID-domain loops.
    #[inline]
    pub(in crate::disk_index) fn folded<const N: usize>(self, rows: &[[TermId; N]]) -> bool {
        if matches!(self.mode, Mode::Scalar | Mode::Cuts) || N != 3 || rows.is_empty() {
            return false;
        }
        let Some(layout) = self.layout else {
            return false;
        };
        let first = rows[0];
        let last = rows[rows.len() - 1];
        // Equal endpoints only select a kernel. Each interior row must
        // still prove equality in every supposedly constant column.
        if self.mode == Mode::Fold || first[0] != last[0] {
            ordered::<0, N>(layout, rows)
        } else if first[1] != last[1] {
            ordered::<1, N>(layout, rows)
        } else {
            ordered::<2, N>(layout, rows)
        }
    }

    /// A sorted frame has a unique transition for these prefix predicates.
    /// Check both neighbors of the claimed cut. A bad hint or a disabled
    /// fast path still computes the exact cut for the caller's comparison.
    fn boundary<const N: usize>(
        self,
        rows: &[[TermId; N]],
        hint: Option<usize>,
        before: impl Fn(&[TermId; N]) -> bool,
    ) -> usize {
        if matches!(self.mode, Mode::Cuts | Mode::Both)
            && let Some(cut) = hint
            && cut < rows.len()
            && !before(&rows[cut])
            && (cut == 0 || before(&rows[cut - 1]))
        {
            return cut;
        }
        rows.partition_point(before)
    }

    pub(in crate::disk_index) fn check_domain<const N: usize>(
        self,
        rows: &[[TermId; N]],
    ) -> io::Result<()> {
        if let Some(layout) = self.layout {
            layout.check_rows(rows)?;
        }
        Ok(())
    }
}

/// Subtracting one tag unit maps legal tags 1..=4 onto two bits. Tag
/// zero wraps to 15 and fails, including the all-zero ID. The remaining
/// allowed bits are exactly the 29 ordinal bits. OR-reduction cannot
/// cancel a violation. POS additionally requires a leading tag of one.
#[inline]
fn ordered<const FIXED: usize, const N: usize>(layout: Layout, rows: &[[TermId; N]]) -> bool {
    const TAG: u64 = 1 << 60;
    const ALLOWED: u64 = (3 << 60) | PAYLOAD;
    let first = rows[0];
    let mut leading = first[0].0.wrapping_sub(TAG);
    let mut other = first[1].0.wrapping_sub(TAG) | first[2].0.wrapping_sub(TAG);
    let mut bad = 0;
    for [prev, row] in rows.array_windows() {
        let mut disorder = prev[2] >= row[2];
        other |= row[2].0.wrapping_sub(TAG);
        if FIXED >= 2 {
            bad |= first[1].0 ^ row[1].0;
        } else {
            other |= row[1].0.wrapping_sub(TAG);
            disorder = (prev[1] > row[1]) | ((prev[1] == row[1]) & disorder);
        }
        if FIXED >= 1 {
            bad |= first[0].0 ^ row[0].0;
        } else {
            leading |= row[0].0.wrapping_sub(TAG);
            disorder = (prev[0] > row[0]) | ((prev[0] == row[0]) & disorder);
        }
        bad |= u64::from(disorder);
    }
    let allowed_leading = if layout == Layout::Literal {
        ALLOWED
    } else {
        PAYLOAD
    };
    (bad | (leading & !allowed_leading) | (other & !ALLOWED)) == 0
}

/// Each frame can end one run and start another. Store its suffix minus one
/// and its leading continuation in that order. Only repeated runs use them.
/// Keep the vectors separate from the shared and legacy block metadata.
pub(in crate::disk_index) struct Offsets {
    cells: Box<[[u8; 2]]>,
    checked: Box<[AtomicU64]>,
}

impl Offsets {
    fn new(cells: Vec<[u8; 2]>) -> io::Result<Self> {
        let enabled = std::env::var("TL_SLIM_RANGES").as_deref() == Ok("1");
        let words = if enabled { cells.len().div_ceil(32) } else { 0 };
        let mut checked = reserve(words)?;
        checked.resize_with(words, AtomicU64::default);
        Ok(Self {
            cells: cells.into_boxed_slice(),
            checked: checked.into_boxed_slice(),
        })
    }

    /// Called only after checksum, full-key order and fence checks. Verify
    /// both the starting suffix and the following continuation independently.
    pub(in crate::disk_index) fn verify<const N: usize>(
        &self,
        i: usize,
        fences: &[[TermId; N]],
        rows: &[[TermId; N]],
        validation: Validation,
    ) -> io::Result<()> {
        let [tail, head] = self.cells[i];
        let key = pair(&fences[i]);
        let mut expected = [0, 0];
        if i == 0 || pair(&fences[i - 1]) != key {
            if i + 1 < fences.len() && pair(&fences[i + 1]) == key {
                let hint = rows.len().checked_sub(usize::from(tail) + 1);
                let start = validation.boundary(rows, hint, |r| pair(r) < key);
                expected[0] = (rows.len() - start - 1) as u8;
            }
            if i >= 2 && pair(&fences[i - 2]) == pair(&fences[i - 1]) {
                let previous = pair(&fences[i - 1]);
                expected[1] = validation
                    .boundary(rows, Some(usize::from(head)), |r| pair(r) == previous)
                    as u8;
            }
        }
        if self.cells[i] != expected {
            return Err(invalid("POS offsets disagree with payload"));
        }
        Ok(())
    }

    /// Every word holds a 32-bit cache epoch and 32 checked ranks. A reader
    /// that raced clear_cache can only publish under its original epoch.
    /// Once the epoch exceeds 32 bits the shortcut stays disabled.
    pub(in crate::disk_index) fn mark(&self, i: usize, epoch: u64) {
        let Some(word) = self.checked.get(i / 32) else {
            return;
        };
        if epoch > u64::from(u32::MAX) {
            return;
        }
        let bit = 1u64 << (i % 32);
        let mut seen = word.load(Ordering::Relaxed);
        loop {
            let generation = seen >> 32;
            if generation > epoch || (generation == epoch && seen & bit != 0) {
                return;
            }
            let next = if generation == epoch {
                seen | bit
            } else {
                (epoch << 32) | bit
            };
            match word.compare_exchange_weak(seen, next, Ordering::Release, Ordering::Relaxed) {
                Ok(_) => return,
                Err(actual) => seen = actual,
            }
        }
    }

    fn valid(&self, i: usize, epoch: u64) -> bool {
        self.checked.get(i / 32).is_some_and(|word| {
            let value = word.load(Ordering::Acquire);
            value >> 32 == epoch && value & (1u64 << (i % 32)) != 0
        })
    }

    /// For equal projected fences [first,end), the first frame ends with
    /// the posting, every interior frame consists of it, and frame end
    /// starts with its remainder. A gap or a lone fence needs normal search.
    pub(in crate::disk_index) fn range<const N: usize>(
        &self,
        first: usize,
        key: &[TermId],
        fences: &[[TermId; N]],
        rows: u64,
        epoch: u64,
    ) -> Option<Range<u64>> {
        if self.checked.is_empty()
            || key.len() != 2
            || first + 1 >= fences.len()
            || &fences[first][..2] != key
            || &fences[first + 1][..2] != key
            || !self.valid(first, epoch)
        {
            return None;
        }
        let mut lo = first + 2;
        let mut step = 1;
        while lo < fences.len() && &fences[lo][..2] == key {
            lo += 1;
            let hi = (lo + step).min(fences.len());
            if hi > lo && &fences[hi - 1][..2] != key {
                lo += fences[lo..hi].partition_point(|r| &r[..2] == key);
                break;
            }
            lo = hi;
            step *= 2;
        }
        let end = if lo == fences.len() {
            rows
        } else {
            if !self.valid(lo, epoch) {
                return None;
            }
            lo as u64 * BLOCK_ROWS + u64::from(self.cells[lo][1])
        };
        let start = (first as u64 + 1) * BLOCK_ROWS - 1 - u64::from(self.cells[first][0]);
        Some(start..end)
    }
}
