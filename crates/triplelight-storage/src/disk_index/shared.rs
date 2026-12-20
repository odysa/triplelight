//! Physical format of a POS block projected from one or two OSP frames.
//! The encoder and decoder depend only on the immutable directory and
//! the block codec. They never re-enter the index's cached read path.
use super::{BLOCK_ROWS, DiskIndex, Format, HEADER, invalid, read_exact_at_traced};
use crate::{block_codec, model::TermId};
use std::{fs::File, io, path::Path};

const MAGIC: &[u8; 8] = b"RDFPOS01";
const ADAPTIVE: &[u8; 8] = b"RDFPOS02";
const FILTERED: &[u8; 8] = b"RDFPOS03";
const FILTERED_ADAPTIVE: &[u8; 8] = b"RDFPOS04";
const PARTIAL: &[u8; 8] = b"RDFPOS05";
const PARTIAL_ADAPTIVE: &[u8; 8] = b"RDFPOS06";
pub(super) const REFERENCE: usize = 22;
pub(super) const FILTER_REFERENCE: usize = REFERENCE + 2;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Projection {
    Direct,
    Filtered,
    Partial,
}

impl Projection {
    pub(super) fn magic(self, adaptive: bool) -> &'static [u8; 8] {
        match (self, adaptive) {
            (Self::Direct, false) => MAGIC,
            (Self::Direct, true) => ADAPTIVE,
            (Self::Filtered, false) => FILTERED,
            (Self::Filtered, true) => FILTERED_ADAPTIVE,
            (Self::Partial, false) => PARTIAL,
            (Self::Partial, true) => PARTIAL_ADAPTIVE,
        }
    }
}

pub(super) fn format(magic: &[u8]) -> Option<(Format, Projection)> {
    match magic {
        m if m == MAGIC => Some((Format::Rotated, Projection::Direct)),
        m if m == ADAPTIVE => Some((Format::Adaptive, Projection::Direct)),
        m if m == FILTERED => Some((Format::Rotated, Projection::Filtered)),
        m if m == FILTERED_ADAPTIVE => Some((Format::Adaptive, Projection::Filtered)),
        m if m == PARTIAL => Some((Format::Rotated, Projection::Partial)),
        m if m == PARTIAL_ADAPTIVE => Some((Format::Adaptive, Projection::Partial)),
        _ => None,
    }
}

const ROWS: usize = BLOCK_ROWS as usize;
pub(super) const MAX_BYTES: usize = 27 + ROWS * 24;
impl DiskIndex<3> {
    pub(super) fn projection_source(path: &Path) -> io::Result<Option<Self>> {
        let idx = Self::open(path)?;
        Ok(
            (idx.legacy_sha256.is_none() && idx.codec.is_some() && idx.osp.is_none())
                .then_some(idx),
        )
    }

    /// The first physical frame starts at a byte offset. Store each frame's
    /// encoded length and CRC, plus the index in the first and the row count
    /// in the last (both fit in one byte when counting the last from one).
    pub(super) fn reference(&self, start: u64, n: usize) -> [u8; REFERENCE] {
        let block = (start / BLOCK_ROWS) as usize;
        let skip = (start % BLOCK_ROWS) as usize;
        let mut data = [0; REFERENCE];
        data[..8].copy_from_slice(&self.blocks[block].offset.to_le_bytes());
        data[8] = skip as u8;
        let more = usize::from(skip + n > ROWS);
        data[9] = ((self.rows - (block + more) as u64 * BLOCK_ROWS).min(BLOCK_ROWS) - 1) as u8;
        for i in 0..=more {
            let meta = self.blocks[block + i];
            let at = 10 + i * 6;
            data[at..at + 2].copy_from_slice(&(meta.length as u16).to_le_bytes());
            data[at + 2..at + 6].copy_from_slice(&meta.checksum.to_le_bytes());
        }
        data
    }

    /// A homogeneous POS block is the stable subsequence of its predicate
    /// in OSP. The interval starts and ends on that predicate. A bounded
    /// span avoids a position list and needs at most two physical reads.
    pub(super) fn filtered_reference(&self, start: u64, span: usize) -> [u8; FILTER_REFERENCE] {
        let mut data = [0; FILTER_REFERENCE];
        data[..REFERENCE].copy_from_slice(&self.reference(start, span));
        data[REFERENCE..].copy_from_slice(&(span as u16).to_le_bytes());
        data
    }
}

/// Metadata of one POS projection. Both the ordinary row decoder and
/// the subject-only cursor use the same length, CRC and slicing rules.
struct Reference<'a> {
    data: &'a [u8],
    offset: u64,
    lengths: [usize; 2],
    skip: usize,
    rows: usize,
    last: usize,
    more: usize,
}

impl<'a> Reference<'a> {
    fn parse(bytes: &'a [u8], n: usize) -> io::Result<Self> {
        if !(1..=ROWS).contains(&n) {
            return Err(invalid("invalid POS row count"));
        }
        let span = match bytes.len() {
            REFERENCE => n,
            FILTER_REFERENCE => {
                let len = usize::from(u16::from_le_bytes(bytes[REFERENCE..].try_into().unwrap()));
                if len <= n {
                    return Err(invalid("invalid filtered OSP span"));
                }
                len
            }
            _ => return Err(invalid("invalid OSP descriptor length")),
        };
        let offset = u64::from_le_bytes(bytes[..8].try_into().unwrap());
        let skip = bytes[8] as usize;
        let last = bytes[9] as usize + 1;
        let total = span + skip;
        let more = usize::from(total > ROWS);
        let len = |at| u16::from_le_bytes(bytes[at..at + 2].try_into().unwrap()) as usize;
        let lengths = [len(10), len(16)];
        if offset < HEADER
            || total > ROWS * more + last
            || (more == 0 && bytes[16..REFERENCE].iter().any(|&b| b != 0))
            || lengths[..=more]
                .iter()
                .any(|size| !(27..=MAX_BYTES).contains(size))
            || offset
                .checked_add((lengths[0] + lengths[1]) as u64)
                .is_none()
        {
            return Err(invalid("invalid OSP reference"));
        }
        Ok(Self {
            data: bytes,
            offset,
            lengths,
            skip,
            rows: span,
            last,
            more,
        })
    }

    fn length(&self) -> usize {
        self.lengths[0] + self.lengths[1]
    }
    fn start(&self) -> u64 {
        self.offset
    }

    fn read<'b>(&self, source: &File, buf: &'b mut [u8]) -> io::Result<&'b [u8]> {
        let body = &mut buf[..self.length()];
        read_exact_at_traced(source, body, self.offset, Some(4))?;
        Ok(body)
    }

    fn visit(
        &self,
        body: &[u8],
        mut accept: impl FnMut(u64, &[u8], usize, std::ops::Range<usize>) -> io::Result<bool>,
    ) -> io::Result<bool> {
        for i in 0..=self.more {
            let at = 12 + 6 * i;
            let crc = u32::from_le_bytes(self.data[at..at + 4].try_into().unwrap());
            let begin = i * self.lengths[0];
            let frame = &body[begin..begin + self.lengths[i]];
            if block_codec::crc32c(frame) != crc {
                return Err(invalid("shared OSP checksum mismatch"));
            }
            let count = if i == self.more { self.last } else { ROWS };
            let from = if i == 0 { self.skip } else { 0 };
            let to = (self.skip + self.rows - i * ROWS).min(count);
            if !accept(self.offset + begin as u64, frame, count, from..to)? {
                return Ok(false);
            }
        }
        Ok(true)
    }
}

pub(super) fn project<const N: usize>(
    source: &File,
    bytes: &[u8],
    n: usize,
    codec: block_codec::Format,
    out: &mut Vec<[TermId; N]>,
) -> io::Result<()> {
    if N != 3 {
        return Err(invalid("invalid OSP reference"));
    }
    let reference = Reference::parse(bytes, n)?;
    let mut buf = [0; 2 * MAX_BYTES];
    let body = reference.read(source, &mut buf)?;
    let mut temp = Vec::with_capacity(ROWS);
    out.clear();
    out.reserve(n);
    let filtered = bytes.len() == FILTER_REFERENCE;
    let mut last_predicate = None;
    reference.visit(body, |_, frame, count, range| {
        codec.decode_into::<3>(frame, count, &mut temp)?;
        for &[o, s, p] in &temp[range] {
            last_predicate = Some(p);
            if filtered && out.first().is_some_and(|r| r[0] != p) {
                continue;
            }
            let mut row = [TermId(0); N];
            row[..3].copy_from_slice(&[p, o, s]);
            out.push(row);
        }
        Ok(true)
    })?;
    if filtered && last_predicate != out.first().map(|r| r[0]) {
        return Err(invalid("filtered OSP span ends on another predicate"));
    }
    if out.len() != n {
        return Err(invalid("wrong OSP projection cardinality"));
    }
    Ok(())
}

/// One prefix walk may cross the same OSP frame twice when POS and OSP
/// boundaries differ. Keep only a bounded contiguous byte window and
/// the last subject column. A physical hit still checks the source CRC
/// against the current reference. No data survives the query.
pub(super) struct Subjects<'a> {
    source: &'a File,
    codec: block_codec::Format,
    length: u64,
    start: u64,
    window: Vec<u8>,
    previous: Option<(u64, usize, usize)>,
    column: [[TermId; 1]; ROWS],
    output: Vec<[TermId; 1]>,
    key: [TermId; 2],
}

impl<'a> Subjects<'a> {
    pub(super) fn new(
        source: &'a File,
        codec: block_codec::Format,
        key: [TermId; 2],
    ) -> io::Result<Self> {
        Ok(Self {
            source,
            codec,
            length: source.metadata()?.len(),
            start: 0,
            window: Vec::new(),
            previous: None,
            column: [[TermId(0)]; ROWS],
            output: Vec::with_capacity(ROWS),
            key,
        })
    }

    pub(super) fn project(&mut self, bytes: &[u8]) -> io::Result<Option<&[[TermId; 1]]>> {
        const READ_AHEAD: usize = 64 << 10;
        // A filtered span may contain unrelated predicates. Only the
        // full projection decoder can establish the cardinality there.
        if bytes.len() != REFERENCE {
            return Ok(None);
        }
        let reference = Reference::parse(bytes, ROWS)?;
        let offset = reference.start();
        if offset < self.start
            || offset + reference.length() as u64 > self.start + self.window.len() as u64
        {
            let available = self.length.saturating_sub(offset).min(READ_AHEAD as u64) as usize;
            if available < reference.length() {
                return Err(io::ErrorKind::UnexpectedEof.into());
            }
            self.start = offset;
            self.window.resize(available, 0);
            read_exact_at_traced(self.source, &mut self.window, offset, Some(4))?;
        }
        let begin = (offset - self.start) as usize;
        self.output.clear();
        let ok = reference.visit(&self.window[begin..], |at, frame, count, range| {
            let identity = (at, frame.len(), count);
            if self.previous != Some(identity) {
                self.previous = None;
                if !self
                    .codec
                    .ordered_column(frame, self.key, true, &mut self.column[..count])?
                {
                    return Ok(false);
                }
                self.previous = Some(identity);
            }
            self.output.extend_from_slice(&self.column[range]);
            Ok(true)
        })?;
        Ok(ok.then_some(&self.output))
    }
}
