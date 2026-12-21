//! Pack the fence directory, leaving physical frame offsets and codecs unchanged.
//! Each page encodes its cumulative ends as the delta-coded first lane.
//! The next three lanes hold the physical fences, then the POS logical
//! ordinal plus one (constant one for every other order). CRCs stay literal.
//! Readers stream the old directory records to the same semantic checks.
use super::{BLOCK_ROWS, HEADER, MAGIC_V5, MAGIC_V6, decode_row, invalid, read_exact_at, shared};
use crate::{
    block_codec::{self, Format, Packing},
    model::TermId,
};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, Write},
};

const VERSIONS: [(&[u8; 8], &[u8; 8]); 4] = [
    (MAGIC_V5, b"RDFIDX07"),
    (MAGIC_V6, b"RDFIDX08"),
    (shared::MAGIC, b"RDFPOS13"),
    (shared::ADAPTIVE, b"RDFPOS14"),
];
const WIDTH: usize = 36;
const PAGE: usize = 256;
const MIN_FRAMES: u64 = 32;
const MAX_FRAME: u64 = 27 + BLOCK_ROWS * 24;

pub(super) fn writer_header(header: [u8; 24]) -> [u8; 24] {
    select(
        header,
        std::env::var("TL_PACK_FENCES").as_deref() == Ok("1"),
    )
}

fn select(mut header: [u8; 24], enabled: bool) -> [u8; 24] {
    let count = u64::from_le_bytes(header[8..16].try_into().unwrap());
    if enabled
        && count.div_ceil(BLOCK_ROWS) >= MIN_FRAMES
        && let Some((_, packed)) = VERSIONS.iter().find(|(plain, _)| header[..8] == **plain)
    {
        header[..8].copy_from_slice(*packed);
    }
    header
}

pub(super) fn payload_magic(header: &[u8; 24]) -> &[u8] {
    VERSIONS
        .iter()
        .find(|(_, packed)| header[..8] == **packed)
        .map_or(&header[..8], |(plain, _)| plain.as_slice())
}

// A page costs at most 47 + ceil(237n / 8) + 4 + 4n bytes. Payload
// lengths fit 13 bits, fences at most 3*64, slot spans at most 32.
// The four extra bytes cover independent lane padding. For >=32 entries
// the savings cover the eight-byte trailer even with a short final page.
fn encode_pages(meta: &[u8], mut append: impl FnMut(&[u8]) -> io::Result<()>) -> io::Result<()> {
    let mut rows = Vec::with_capacity(PAGE);
    let mut bytes = Vec::with_capacity(PAGE * WIDTH);
    let mut total = 8_u64;
    let (entries, trailing) = meta.as_chunks::<WIDTH>();
    if !trailing.is_empty() {
        return Err(invalid("misaligned fence directory"));
    }
    for page in entries.chunks(PAGE) {
        rows.clear();
        let mut end = 0;
        for item in page {
            let [a, b, c] = decode_row::<3>(item);
            let length = u32::from_le_bytes(item[28..32].try_into().unwrap());
            let slot = u32::from_le_bytes(item[32..36].try_into().unwrap());
            if !(1..=MAX_FRAME).contains(&u64::from(length)) {
                return Err(invalid("invalid frame length in fence page"));
            }
            end += u64::from(length);
            rows.push([TermId(end), a, b, c, TermId(1 + u64::from(slot))]);
        }
        let packed = block_codec::encode(&rows, true, Packing::Fast)?;
        bytes.clear();
        bytes.extend_from_slice(&(packed.len() as u16).to_le_bytes());
        bytes.extend_from_slice(&packed);
        for item in page {
            bytes.extend_from_slice(&item[24..28]);
        }
        total += bytes.len() as u64;
        append(&bytes)?;
    }
    if total >= meta.len() as u64 {
        return Err(invalid("packed directory size exceeded bound"));
    }
    append(&total.to_le_bytes())
}

pub(super) fn write(out: &mut dyn Write, header: [u8; 24], meta: &[u8]) -> io::Result<()> {
    let mut hash = Sha256::new().chain_update(header);
    let mut append = |bytes: &[u8]| {
        hash.update(bytes);
        out.write_all(bytes)
    };
    if payload_magic(&header) == &header[..8] {
        append(meta)?;
    } else {
        encode_pages(meta, append)?;
    }
    out.write_all(&hash.finalize())
}

/// Only the packed form of the directory is resident alongside the index's
/// native metadata. A single page of decoded rows is recycled by visit.
pub(super) struct Entries {
    data: Vec<u8>,
    width: usize,
    packed: bool,
    projected: bool,
    blocks: usize,
}

pub(super) fn read(
    file: &File,
    header: [u8; 24],
    blocks: u64,
    width: u64,
) -> io::Result<(u64, [u8; 32], Entries)> {
    let magic = payload_magic(&header);
    let packed = magic != &header[..8];
    let projected = magic == shared::MAGIC || magic == shared::ADAPTIVE;
    let raw = blocks
        .checked_mul(width)
        .ok_or_else(|| invalid("index length overflow"))?;
    let end = file
        .metadata()?
        .len()
        .checked_sub(32)
        .filter(|n| *n >= HEADER)
        .ok_or_else(|| invalid("index length mismatch"))?;
    let len = if packed {
        if width != WIDTH as u64 || blocks < MIN_FRAMES || end < HEADER + 8 {
            return Err(invalid("invalid packed directory dimensions"));
        }
        let mut trailer = [0; 8];
        read_exact_at(file, &mut trailer, end - 8)?;
        let length = u64::from_le_bytes(trailer);
        if length < blocks * 4 + 8 || length >= raw {
            return Err(invalid("invalid packed directory length"));
        }
        length
    } else {
        raw
    };
    let start = end
        .checked_sub(len)
        .filter(|n| *n >= HEADER)
        .ok_or_else(|| invalid("index length mismatch"))?;
    // Reject impossible frame counts before reserving the native entry arrays.
    if packed {
        let minimum = if projected {
            shared::REFERENCE as u64
        } else {
            27
        };
        if start - HEADER < blocks * minimum {
            return Err(invalid("impossible packed frame count"));
        }
    }
    let size = usize::try_from(len).map_err(|_| invalid("block directory too large"))?;
    let mut data = Vec::new();
    data.try_reserve_exact(size)
        .map_err(|_| invalid("block directory too large"))?;
    data.resize(size, 0);
    read_exact_at(file, &mut data, start)?;
    let mut footer = [0; 32];
    read_exact_at(file, &mut footer, end)?;
    let expected = Sha256::new()
        .chain_update(header)
        .chain_update(&data)
        .finalize();
    if expected.as_slice() != footer {
        return Err(invalid("index header/directory checksum mismatch"));
    }
    if packed {
        data.truncate(size - 8);
    }
    Ok((
        start,
        footer,
        Entries {
            data,
            width: width as usize,
            packed,
            projected,
            blocks: blocks as usize,
        },
    ))
}

fn take<'a>(input: &mut &'a [u8], n: usize) -> io::Result<&'a [u8]> {
    let (data, tail) = input
        .split_at_checked(n)
        .ok_or_else(|| invalid("truncated fence page"))?;
    *input = tail;
    Ok(data)
}

impl Entries {
    pub(super) fn visit(
        self,
        mut emit: impl FnMut(usize, &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        if !self.packed {
            for (i, item) in self.data.chunks_exact(self.width).enumerate() {
                emit(i, item)?;
            }
            return Ok(());
        }
        let mut input = self.data.as_slice();
        let mut rows = Vec::<[TermId; 5]>::with_capacity(PAGE);
        let mut item = [0; WIDTH];
        for first in (0..self.blocks).step_by(PAGE) {
            let n = PAGE.min(self.blocks - first);
            let bytes = usize::from(u16::from_le_bytes(take(&mut input, 2)?.try_into().unwrap()));
            let page = take(&mut input, bytes)?;
            Format::Rotated(Packing::Fast).decode_into(page, n, &mut rows)?;
            // The delta lane starts with zero. A change to its base and
            // first delta must not cancel out in the reconstructed offsets.
            if page[..8] != rows[0][0].0.to_le_bytes() || page[40] > 13 || page[44] > 32 {
                return Err(invalid("invalid packed fence header"));
            }
            let mut prev = 0_u64;
            for (i, &[end, a, b, c, slot]) in rows.iter().enumerate() {
                let len = end
                    .0
                    .checked_sub(prev)
                    .filter(|n| (1..=MAX_FRAME).contains(n))
                    .ok_or_else(|| invalid("invalid cumulative frame offset"))?;
                prev = end.0;
                if slot.0 == 0
                    || slot.0 > 1 + u64::from(u32::MAX)
                    || (!self.projected && slot.0 != 1)
                {
                    return Err(invalid("invalid fence slot"));
                }
                for (dest, term) in item[..24].as_chunks_mut::<8>().0.iter_mut().zip([a, b, c]) {
                    dest.copy_from_slice(&term.0.to_le_bytes());
                }
                item[24..28].copy_from_slice(take(&mut input, 4)?);
                item[28..32].copy_from_slice(&(len as u32).to_le_bytes());
                item[32..].copy_from_slice(&((slot.0 - 1) as u32).to_le_bytes());
                emit(first + i, &item)?;
            }
        }
        if !input.is_empty() {
            return Err(invalid("trailing fence directory bytes"));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
