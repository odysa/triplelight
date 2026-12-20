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
const SLICED: &[u8; 8] = b"RDFPOS07";
const SLICED_ADAPTIVE: &[u8; 8] = b"RDFPOS08";
const CAPPED: &[u8; 8] = b"RDFPOS09";
const CAPPED_ADAPTIVE: &[u8; 8] = b"RDFPOS10";
const GUARDED: &[u8; 8] = b"RDFPOS11";
const GUARDED_ADAPTIVE: &[u8; 8] = b"RDFPOS12";
pub(super) const REFERENCE: usize = 22;
pub(super) const FILTER_REFERENCE: usize = REFERENCE + 2;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Projection {
    Direct,
    Filtered,
    Partial,
    Sliced,
    Capped,
    Guarded,
}

impl Projection {
    pub(super) fn partial(self) -> bool {
        matches!(
            self,
            Self::Partial | Self::Sliced | Self::Capped | Self::Guarded
        )
    }

    pub(super) fn accepts_slice(self, data: &[u8]) -> bool {
        match self {
            Self::Sliced => block_codec::slice::encoded(data),
            Self::Guarded if block_codec::slice::endpoint(data) => true,
            Self::Capped | Self::Guarded => {
                block_codec::slice::encoded(data) || block_codec::slice::merged(data)
            }
            _ => false,
        }
    }

    pub(super) fn magic(self, adaptive: bool) -> &'static [u8; 8] {
        match (self, adaptive) {
            (Self::Direct, false) => MAGIC,
            (Self::Direct, true) => ADAPTIVE,
            (Self::Filtered, false) => FILTERED,
            (Self::Filtered, true) => FILTERED_ADAPTIVE,
            (Self::Partial, false) => PARTIAL,
            (Self::Partial, true) => PARTIAL_ADAPTIVE,
            (Self::Sliced, false) => SLICED,
            (Self::Sliced, true) => SLICED_ADAPTIVE,
            (Self::Capped, false) => CAPPED,
            (Self::Capped, true) => CAPPED_ADAPTIVE,
            (Self::Guarded, false) => GUARDED,
            (Self::Guarded, true) => GUARDED_ADAPTIVE,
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
        m if m == SLICED => Some((Format::Rotated, Projection::Sliced)),
        m if m == SLICED_ADAPTIVE => Some((Format::Adaptive, Projection::Sliced)),
        m if m == CAPPED => Some((Format::Rotated, Projection::Capped)),
        m if m == CAPPED_ADAPTIVE => Some((Format::Adaptive, Projection::Capped)),
        m if m == GUARDED => Some((Format::Rotated, Projection::Guarded)),
        m if m == GUARDED_ADAPTIVE => Some((Format::Adaptive, Projection::Guarded)),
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

pub(super) fn project<const N: usize>(
    source: &File,
    bytes: &[u8],
    n: usize,
    codec: block_codec::Format,
    out: &mut Vec<[TermId; N]>,
) -> io::Result<()> {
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
    let sizes = [len(10), len(16)];
    if N != 3
        || offset < HEADER
        || total > ROWS * more + last
        || (more == 0 && bytes[16..REFERENCE].iter().any(|&b| b != 0))
        || offset.checked_add((sizes[0] + sizes[1]) as u64).is_none()
        || sizes[..=more]
            .iter()
            .any(|size| !(27..=MAX_BYTES).contains(size))
    {
        return Err(invalid("invalid OSP reference"));
    }
    let mut buf = [0; 2 * MAX_BYTES];
    read_exact_at_traced(source, &mut buf[..sizes[0] + sizes[1]], offset, Some(4))?;
    let mut temp = Vec::with_capacity(ROWS);
    out.clear();
    out.reserve(n);
    for i in 0..=more {
        let at = 12 + 6 * i;
        let crc = u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap());
        let begin = i * sizes[0];
        let frame = &buf[begin..begin + sizes[i]];
        if block_codec::crc32c(frame) != crc {
            return Err(invalid("shared OSP checksum mismatch"));
        }
        codec.decode_into::<3>(frame, if i == more { last } else { ROWS }, &mut temp)?;
        let from = if i == 0 { skip } else { 0 };
        let to = (total - i * ROWS).min(temp.len());
        for &[o, s, p] in &temp[from..to] {
            // The predicate is implicit in the first selected row. The
            // directory's final key independently checks the other end.
            if span != n && !out.is_empty() && p != out[0][0] {
                continue;
            }
            let mut row = [TermId(0); N];
            row[..3].copy_from_slice(&[p, o, s]);
            out.push(row);
        }
        if i == more && span != n && temp[to - 1][2] != out[0][0] {
            return Err(invalid("filtered OSP span ends on another predicate"));
        }
    }
    if out.len() != n {
        return Err(invalid("wrong OSP projection cardinality"));
    }
    Ok(())
}
