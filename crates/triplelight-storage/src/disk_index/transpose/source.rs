//! Sequential canonical V5, V6, V17 and V18 sources. Hash the directory in bounded slabs
//! and decode each selected frame with its immediately preceding fence.
//! A sorter may decline the plan. Damage during a pass is a hard error.
use super::{
    BLOCK_ROWS, Boundaries, Buckets, Format, HEADER, Key, ROWS, Router, TermId, block_codec,
    invalid, shared,
};
use crate::disk_index::{
    BlockMeta, MAGIC_V5, MAGIC_V6, MAGIC_V17, MAGIC_V18, decode_row, reader::READ_BYTES, v5_packing,
};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, BufReader, Read, Seek, SeekFrom},
    os::unix::fs::FileExt,
    path::Path,
};

const MAX: usize = 27 + ROWS * 24;
const ENTRY: usize = 36;
const SLAB: usize = 1024;

pub(super) fn directory(
    file: &File,
    header: [u8; HEADER as usize],
    at: u64,
    count: usize,
    mut visit: impl FnMut(usize, &[u8; ENTRY]) -> io::Result<()>,
) -> io::Result<[u8; 32]> {
    let mut digest = Sha256::new().chain_update(header);
    let mut bytes = vec![0; SLAB * ENTRY];
    for base in (0..count).step_by(SLAB) {
        let slice = &mut bytes[..(count - base).min(SLAB) * ENTRY];
        file.read_exact_at(slice, at + base as u64 * ENTRY as u64)?;
        digest.update(&*slice);
        for (i, entry) in slice.as_chunks::<ENTRY>().0.iter().enumerate() {
            visit(base + i, entry)?;
        }
    }
    Ok(digest.finalize().into())
}

pub(super) struct Source {
    file: File,
    header: [u8; HEADER as usize],
    codec: Format,
    footer: [u8; 32],
    at: u64,
    rows: u64,
}

struct Frame {
    meta: BlockMeta,
    rows: usize,
    previous: Option<Key>,
    last: Key,
}

impl Frame {
    fn decode(&self, codec: Format, bytes: &[u8], output: &mut Vec<Key>) -> io::Result<()> {
        if block_codec::crc32c(bytes) != self.meta.checksum {
            return Err(invalid("POS source checksum mismatch"));
        }
        codec.decode_into(bytes, self.rows, output)?;
        if output.last() != Some(&self.last)
            || self.previous.is_some_and(|last| output[0] <= last)
            || output.windows(2).any(|rows| rows[0] >= rows[1])
            || output.iter().flatten().any(|id| id.0 == 0)
        {
            return Err(invalid("invalid POS source order"));
        }
        Ok(())
    }
}

impl Source {
    pub(super) fn open(path: &Path) -> io::Result<Option<Self>> {
        let file = File::open(path)?;
        let mut header = [0; HEADER as usize];
        file.read_exact_at(&mut header, 0)?;
        let codec = match &header[..8] {
            magic if magic == MAGIC_V5 => Format::Rotated(v5_packing::<3>()),
            magic if magic == MAGIC_V6 => Format::Adaptive,
            magic if magic == MAGIC_V17 => Format::Stratified,
            magic if magic == MAGIC_V18 => Format::Lagged,
            _ => return Ok(None),
        };
        let rows = u64::from_le_bytes(header[8..16].try_into().unwrap());
        if header[16..] != BLOCK_ROWS.to_le_bytes() {
            return Err(invalid("invalid POS source block size"));
        }
        let blocks = rows.div_ceil(BLOCK_ROWS);
        if blocks > u64::from(u32::MAX) {
            return Ok(None);
        }
        let end = file.metadata()?.len();
        let at = end
            .checked_sub(32 + blocks * ENTRY as u64)
            .filter(|&n| n >= HEADER)
            .ok_or_else(|| invalid("invalid POS source length"))?;
        let mut footer = [0; 32];
        file.read_exact_at(&mut footer, end - 32)?;
        Ok(Some(Self {
            file,
            header,
            codec,
            footer,
            at,
            rows,
        }))
    }

    pub(super) fn rows(&self) -> u64 {
        self.rows
    }
    pub(super) fn blocks(&self) -> usize {
        self.rows.div_ceil(BLOCK_ROWS) as usize
    }

    pub(super) fn encoding(&self) -> io::Result<([u8; HEADER as usize], super::IndexVersion)> {
        super::projection_header(Some(self.codec), self.rows)
    }

    /// Validate the canonical reference once. The audit compares each
    /// complete frame at its exact position, including the directory entry.
    pub(super) fn canonical(&self, rows: u64, payload: u64) -> io::Result<()> {
        if self.rows != rows || self.at != HEADER + payload {
            return Err(invalid("independent POS geometry mismatch"));
        }
        self.walk(|_| Ok(()))
    }

    pub(super) fn compare(
        &self,
        id: u32,
        offset: u64,
        rows: &[Key],
        local: &[u8],
        decoded: &mut Vec<Key>,
    ) -> io::Result<()> {
        let mut entry = [0; ENTRY];
        self.file
            .read_exact_at(&mut entry, self.at + u64::from(id) * ENTRY as u64)?;
        let mut payload = [0; MAX];
        let bytes = &mut payload[..local.len()];
        self.file.read_exact_at(bytes, HEADER + offset)?;
        let length = u64::from_le_bytes(entry[28..36].try_into().unwrap());
        let crc = u32::from_le_bytes(entry[24..28].try_into().unwrap());
        if length != local.len() as u64
            || bytes != local
            || block_codec::crc32c(bytes) != crc
            || rows.last() != Some(&decode_row(entry.as_slice()))
        {
            return Err(invalid("independent POS payload mismatch"));
        }
        self.codec.decode_into(bytes, rows.len(), decoded)?;
        if decoded != rows {
            return Err(invalid("independent POS row mismatch"));
        }
        Ok(())
    }

    pub(super) fn verify_donor(
        &self,
        bytes: &[u8],
        rows: &[Key],
        decoded: &mut Vec<Key>,
    ) -> io::Result<()> {
        shared::project(&self.file, bytes, rows.len(), self.codec, decoded)?;
        if decoded != rows {
            return Err(invalid("borrowed POS row mismatch"));
        }
        Ok(())
    }

    /// OSP bytes and PSO boundaries are checked before publication. Reject
    /// a changed directory even if every individually supplied CRC matches.
    fn walk(&self, mut visit: impl FnMut(Frame) -> io::Result<()>) -> io::Result<()> {
        let mut previous = None;
        let mut offset = HEADER;
        let digest = directory(
            &self.file,
            self.header,
            self.at,
            self.blocks(),
            |i, entry| {
                let last = decode_row::<3>(entry);
                let length = u64::from_le_bytes(entry[28..36].try_into().unwrap());
                if !(27..=MAX as u64).contains(&length)
                    || length > self.at - offset
                    || last.contains(&TermId(0))
                    || previous.is_some_and(|key| last <= key)
                {
                    return Err(invalid("invalid POS source directory"));
                }
                let checksum = u32::from_le_bytes(entry[24..28].try_into().unwrap());
                let meta = BlockMeta {
                    offset,
                    length: length as u32,
                    checksum,
                };
                let rows = (self.rows - i as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
                visit(Frame {
                    meta,
                    rows,
                    previous,
                    last,
                })?;
                offset += length;
                previous = Some(last);
                Ok(())
            },
        )?;
        if digest != self.footer || offset != self.at {
            return Err(invalid("invalid POS source footer"));
        }
        Ok(())
    }

    /// Decode PSO only at predicate boundaries. The directory determines
    /// when the unchanged head covers an entire block.
    pub(super) fn buckets(&self, limit: usize) -> io::Result<Option<(Buckets, u64)>> {
        let mut boundaries = Boundaries::default();
        let mut decoded = Vec::with_capacity(ROWS);
        let mut payload = [0; MAX];
        let mut selected = 0;
        let mut admitted = true;
        self.walk(|frame| {
            if admitted && !boundaries.skip(frame.last[0], self.rows) {
                let bytes = &mut payload[..frame.meta.length as usize];
                self.file.read_exact_at(bytes, frame.meta.offset)?;
                frame.decode(self.codec, bytes, &mut decoded)?;
                selected += u64::from(frame.meta.length);
                admitted = boundaries.insert(&decoded, self.rows, limit);
            }
            Ok(())
        })?;
        Ok(admitted.then_some((boundaries.ranges, selected)))
    }

    /// A borrow ends at the OSP rank that completes the POS frame.
    /// Its first row can be at most 255 positions earlier, so a single
    /// preceding descriptor covers every cross-frame continuation.
    pub(super) fn scatter(
        &self,
        ranges: Buckets,
        mut emit: impl FnMut(u32, &[Key], Option<[u8; shared::REFERENCE]>, bool) -> io::Result<()>,
    ) -> io::Result<usize> {
        let mut router = Router::new(ranges, self.rows);
        let mut file = &self.file;
        file.seek(SeekFrom::Start(HEADER))?;
        let mut body = BufReader::with_capacity(READ_BYTES, file.take(self.at - HEADER));
        let mut payload = [0; MAX];
        let mut previous = None;
        let mut decoded = Vec::with_capacity(ROWS);
        self.walk(|frame| {
            let bytes = &mut payload[..frame.meta.length as usize];
            body.read_exact(bytes)?;
            frame.decode(self.codec, bytes, &mut decoded)?;
            router.push(&decoded, |id, rows, source, continues| {
                let reference = if let Some(start) = source {
                    let skip = (start % BLOCK_ROWS) as usize;
                    if skip + rows.len() <= ROWS {
                        Some(shared::reference(skip, frame.rows, &[frame.meta]))
                    } else {
                        let first =
                            previous.ok_or_else(|| invalid("missing previous OSP frame"))?;
                        Some(shared::reference(skip, frame.rows, &[first, frame.meta]))
                    }
                } else {
                    None
                };
                emit(id, rows, reference, continues)
            })?;
            previous = Some(frame.meta);
            Ok(())
        })?;
        router.finish()
    }
}
