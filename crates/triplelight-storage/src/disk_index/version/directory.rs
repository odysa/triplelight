//! Opening is the format boundary. Validate the persisted directory once,
//! map projection slots to logical order and keep only searchable metadata.
//! Frame checksums and endpoint counters are verified later at block decode.
use super::{reserve, slim, v5_packing};
use crate::{
    block_codec::{Format, Packing},
    disk_index::{
        BLOCK_ROWS, BlockMeta, HEADER, MAGIC_V2, MAGIC_V6, MAGIC_V17, MAGIC_V18, META, ROW,
        SupportedWidth, Width, decode_row, invalid, read_exact_at, row_bytes, shared,
    },
    model::TermId,
};
use sha2::{Digest, Sha256};
use std::{fs::File, io, path::Path};

pub(in crate::disk_index) struct IndexDirectory<const N: usize> {
    pub(in crate::disk_index) osp: Option<File>,
    pub(in crate::disk_index) projection: bool,
    pub(in crate::disk_index) rows: u64,
    pub(in crate::disk_index) footer: [u8; 32],
    pub(in crate::disk_index) last_keys: Vec<[TermId; N]>,
    pub(in crate::disk_index) entries: Vec<BlockMeta>,
    pub(in crate::disk_index) compact: Option<slim::Layout>,
    pub(in crate::disk_index) run_offsets: Option<Box<slim::Offsets>>,
    pub(in crate::disk_index) legacy_sha256: Option<Vec<[u8; 32]>>,
    pub(in crate::disk_index) codec: Option<Format>,
}

impl<const N: usize> IndexDirectory<N>
where
    Width<N>: SupportedWidth<N>,
{
    pub(in crate::disk_index) fn read(file: &File, path: &Path) -> io::Result<Self> {
        let mut header = [0; 24];
        read_exact_at(file, &mut header, 0)?;
        // Match each ordinary index and its POS projection together. Only
        // the latter can contain descriptors pointing into the OSP file.
        let layout = slim::Layout::from_magic(&header[..8]);
        let (codec, use_crc32c, projection) = match &header[..8] {
            _ if N == 3 && layout.is_some() => {
                (Some(Format::Rotated(v5_packing::<N>())), true, false)
            }
            m if N == 3 && (m == MAGIC_V6 || m == shared::ADAPTIVE) => {
                (Some(Format::Adaptive), true, m == shared::ADAPTIVE)
            }
            m if N == 3 && (m == MAGIC_V17 || m == shared::STRATIFIED) => {
                (Some(Format::Stratified), true, m == shared::STRATIFIED)
            }
            m if N == 3 && (m == MAGIC_V18 || m == shared::LAGGED) => {
                (Some(Format::Lagged), true, m == shared::LAGGED)
            }
            m if N == 3 && m == shared::MAGIC => {
                (Some(Format::Rotated(v5_packing::<N>())), true, true)
            }
            m if N == 3 && m == MAGIC_V2 => (None, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::OLDER => (Some(Format::Plain), false, false),
            m if m == <Width<N> as SupportedWidth<N>>::ROTATED_SHA => {
                (Some(Format::Rotated(Packing::Standard)), false, false)
            }
            m if m == <Width<N> as SupportedWidth<N>>::MAGIC => {
                (Some(Format::Rotated(v5_packing::<N>())), true, false)
            }
            _ => return Err(invalid("bad index magic or version")),
        };
        let compressed = codec.is_some();
        let rows = u64::from_le_bytes(header[8..16].try_into().unwrap());
        let parameter = u64::from_le_bytes(header[16..24].try_into().unwrap());
        if layout.is_none() && parameter != BLOCK_ROWS {
            return Err(invalid("bad block size"));
        }
        let blocks = rows.div_ceil(BLOCK_ROWS);
        let entry_size = if !compressed {
            META
        } else if use_crc32c {
            row_bytes(N) + 12
        } else {
            row_bytes(N) + 40
        };
        let meta_len = match layout {
            Some(kind) => kind.length(rows, parameter)?,
            None => blocks
                .checked_mul(entry_size)
                .ok_or_else(|| invalid("index length overflow"))?,
        };
        let file_len = file.metadata()?.len();
        let offset = file_len
            .checked_sub(32)
            .and_then(|n| n.checked_sub(meta_len))
            .filter(|n| *n >= HEADER)
            .ok_or_else(|| invalid("index length mismatch"))?;
        if !compressed
            && offset
                != HEADER
                    .checked_add(
                        rows.checked_mul(row_bytes(N))
                            .ok_or_else(|| invalid("index length overflow"))?,
                    )
                    .ok_or_else(|| invalid("index length overflow"))?
        {
            return Err(invalid("index length mismatch"));
        }
        let size = usize::try_from(meta_len).map_err(|_| invalid("block directory too large"))?;
        if layout.is_some() && offset < HEADER + slim::minimum_payload(rows) {
            return Err(invalid("truncated compact index payload"));
        }
        let mut raw = reserve(size)?;
        raw.resize(size, 0u8);
        read_exact_at(file, &mut raw, offset)?;
        let mut footer = [0u8; 32];
        read_exact_at(file, &mut footer, offset + meta_len)?;
        let mut check = Sha256::new();
        check.update(header);
        check.update(&raw);
        if check.finalize().as_slice() != footer {
            return Err(invalid("index header/directory checksum mismatch"));
        }
        let block_count =
            usize::try_from(blocks).map_err(|_| invalid("block directory too large"))?;
        let mut last_keys = reserve(block_count)?;
        let mut entries = reserve(block_count)?;
        let mut legacy_sha256 = (!use_crc32c).then(|| reserve(block_count)).transpose()?;
        let mut data_pos = HEADER;
        if projection {
            entries.resize(
                block_count,
                BlockMeta {
                    offset: 0,
                    length: 0,
                    checksum: 0,
                },
            );
            last_keys.resize(block_count, [TermId(0); N]);
        }
        let mut osp = None;
        let mut compact = layout
            .map(|kind| slim::Decoder::new(kind, &raw, rows, block_count))
            .transpose()?;
        let mut items = raw.chunks_exact(entry_size as usize);
        for i in 0..block_count {
            let mut slot = None;
            let (last, checksum, len) = if let Some(decoder) = &mut compact {
                decoder.entry::<N>(i)?
            } else {
                let item = items
                    .next()
                    .ok_or_else(|| invalid("short block directory"))?;
                let w = row_bytes(N) as usize;
                let last = decode_row::<N>(&item[..w]);
                let checksum = if use_crc32c {
                    u32::from_le_bytes(item[w..w + 4].try_into().unwrap())
                } else {
                    legacy_sha256
                        .as_mut()
                        .unwrap()
                        .push(item[w..w + 32].try_into().unwrap());
                    0
                };
                let len = if !compressed {
                    (rows - (i as u64) * BLOCK_ROWS).min(BLOCK_ROWS) * ROW
                } else if projection {
                    u64::from(u32::from_le_bytes(item[w + 4..w + 8].try_into().unwrap()))
                } else if use_crc32c {
                    u64::from_le_bytes(item[w + 4..w + 12].try_into().unwrap())
                } else {
                    u64::from_le_bytes(item[w + 32..w + 40].try_into().unwrap())
                };
                if projection {
                    slot =
                        Some(u32::from_le_bytes(item[w + 8..w + 12].try_into().unwrap()) as usize);
                }
                (last, checksum, len)
            };
            if last.iter().any(|x| x.0 == 0)
                || !projection && last_keys.last().is_some_and(|prev| *prev >= last)
            {
                return Err(invalid("invalid block directory"));
            }
            let codec_header = crate::block_codec::header_len(N) as u64;
            if projection && len == shared::REFERENCE as u64 {
                if osp.is_none() {
                    let sibling = path.with_file_name("osp");
                    osp = Some(File::open(sibling)?);
                }
            } else if compressed
                && !(codec_header..=codec_header + BLOCK_ROWS * row_bytes(N)).contains(&len)
            {
                return Err(invalid("invalid compressed block length"));
            }
            let next = data_pos
                .checked_add(len)
                .filter(|n| *n <= offset)
                .ok_or_else(|| invalid("block offset out of range"))?;
            let entry = BlockMeta {
                offset: data_pos,
                length: u32::try_from(len).map_err(|_| invalid("block too large"))?,
                checksum,
            };
            if let Some(slot) = slot {
                if slot >= block_count || entries[slot].length != 0 {
                    return Err(invalid("invalid POS directory permutation"));
                }
                last_keys[slot] = last;
                entries[slot] = entry;
            } else {
                last_keys.push(last);
                entries.push(entry);
            }
            data_pos = next;
        }
        let run_offsets = match compact {
            Some(decoder) => decoder.finish()?,
            None => None,
        };
        if projection && last_keys.windows(2).any(|w| w[0] >= w[1]) {
            return Err(invalid("invalid POS directory order"));
        }
        if data_pos != offset {
            return Err(invalid("index data length mismatch"));
        }

        Ok(Self {
            osp,
            projection,
            rows,
            footer,
            last_keys,
            entries,
            compact: layout,
            run_offsets,
            legacy_sha256,
            codec,
        })
    }
}
