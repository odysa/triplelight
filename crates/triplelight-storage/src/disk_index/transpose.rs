//! Build a POS projection of an immutable OSP stream. Within a predicate,
//! OSP is already in (object, subject) order. PSO supplies exact bucket
//! boundaries. Scatter to one partial block per predicate and flush full
//! blocks immediately. The directory maps physical order back to POS.
//!
//! If every row of a logical POS block is a contiguous OSP interval, the
//! block can instead name that interval. A reference checksums both source
//! frames, including any unprojected rows. No references to references.
use super::{BLOCK_ROWS, BlockIdBuildHasher, DiskIndex, Format, HEADER, IndexVersion, balance, invalid, shared};
use crate::{block_codec, model::TermId};
use sha2::{Digest, Sha256};
type HashMap<K, V> = std::collections::HashMap<K, V, BlockIdBuildHasher>;
use std::{
    fs::OpenOptions,
    io::{self, BufWriter, Write},
    ops::Range,
    path::Path,
};

const ROWS: usize = BLOCK_ROWS as usize;
type Key = [TermId; 3];
// Retain one restart rank per predicate to replay without a second map.
type Buckets = HashMap<TermId, (u64, Range<u64>)>;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum PosLayout {
    Transpose,
    Share,
    Filter,
    Budget(u32),
    Balance(u32),
    Slice(u32),
    Cap(u32, u16),
    Guard(u32, u16),
}

fn read_rate(input: Option<&str>) -> io::Result<u32> {
    input.map_or(Ok(1000), |s| {
        s.parse::<u32>().map_err(|_| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                "TL_POS_READS_PER_K must be an unsigned 32-bit integer",
            )
        })
    })
}

fn call_limit(input: Option<&str>) -> io::Result<u16> {
    input
        .unwrap_or("1000")
        .parse::<u16>()
        .ok()
        .filter(|&v| v <= 2000)
        .ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                "TL_POS_CALLS_PER_K must be an integer between 0 and 2000",
            )
        })
}

impl PosLayout {
    pub(crate) fn selected() -> io::Result<Option<Self>> {
        let rate = || {
            let value = std::env::var_os("TL_POS_READS_PER_K");
            read_rate(value.as_ref().map(|s| s.to_string_lossy()).as_deref())
        };
        Ok(match std::env::var("TL_SHARED_POS").as_deref() {
            Ok("transpose") => Some(Self::Transpose),
            Ok("share") => Some(Self::Share),
            Ok("filter") => Some(Self::Filter),
            Ok("budget") => Some(Self::Budget(rate()?)),
            Ok("balance") => Some(Self::Balance(rate()?)),
            Ok("slice") => Some(Self::Slice(rate()?)),
            Ok(mode @ ("cap" | "guard")) => {
                let value = std::env::var_os("TL_POS_CALLS_PER_K");
                let limit = call_limit(value.as_ref().map(|s| s.to_string_lossy()).as_deref())?;
                Some(if mode == "guard" { Self::Guard(rate()?, limit) } else { Self::Cap(rate()?, limit) })
            }
            _ => None,
        })
    }

    fn format(self) -> shared::Projection {
        match self {
            Self::Transpose | Self::Share => shared::Projection::Direct,
            Self::Filter | Self::Budget(_) => shared::Projection::Filtered,
            Self::Balance(_) => shared::Projection::Partial,
            Self::Slice(_) => shared::Projection::Sliced,
            Self::Cap(_, _) => shared::Projection::Capped,
            Self::Guard(_, _) => shared::Projection::Guarded,
        }
    }
}

impl DiskIndex<3> {
    /// Decode only PSO boundary blocks to recover each predicate's range.
    /// For bounded ingestion, decline the plan before creating the destination
    /// if partial block storage for the distinct predicates would be too large.
    fn buckets(&self, limit: usize) -> io::Result<Option<Buckets>> {
        let mut next = 0;
        let mut ranges = Buckets::default();
        let mut head = None;
        let mut buffer = Vec::new();
        for (id, &[last, ..]) in self.last_keys.iter().enumerate() {
            if head == Some(last) {
                next = (next + BLOCK_ROWS).min(self.rows);
                continue;
            }
            self.read_block_into(id as u64, &mut buffer)?;
            for &[p, ..] in &buffer {
                if head != Some(p) {
                    if ranges.len() >= limit {
                        return Ok(None);
                    }
                    if let Some(prev) = head {
                        ranges.get_mut(&prev).unwrap().1.end = next;
                    }
                    ranges.insert(p, (next, next..self.rows));
                    head = Some(p);
                }
                next += 1;
            }
        }
        Ok(Some(ranges))
    }
}

struct Partial {
    rows: Box<[Key; ROWS]>,
    first: u64,
    filled: usize,
    contiguous: bool,
    edges: balance::Edges,
}

impl Partial {
    fn empty() -> Self {
        Self {
            rows: Box::new([[TermId(0); 3]; ROWS]),
            first: 0,
            filled: 0,
            contiguous: true,
            edges: balance::Edges::default(),
        }
    }
    fn push(&mut self, dest: usize, rank: u64, row: Key) {
        if self.filled == 0 {
            self.first = rank
        }
        self.contiguous &= dest == self.filled && self.first + self.filled as u64 == rank;
        self.rows[dest] = row;
        self.filled += 1;
    }
}

pub(crate) fn transpose_pos(
    dir: &Path,
    layout: PosLayout,
    budget: usize,
) -> io::Result<Option<[u8; 32]>> {
    let pso = DiskIndex::open(dir.join("pso"))?;
    if pso.block_count() > u32::MAX as usize {
        return Ok(None);
    }
    // At most two unfinished blocks per predicate (including a block
    // straddling several predicates) plus routing and table overhead.
    let guard = matches!(layout, PosLayout::Guard(_, _));
    // A captured prefix keeps at most 36 + 255*9 + 32 bytes for
    // restarts, descriptor and mask. Allow for both partial blocks.
    let bucket_bytes = if guard { 22 << 10 } else { 16 << 10 };
    let Some(mut ranges) = pso.buckets(budget / bucket_bytes)? else {
        return Ok(None);
    };
    drop(pso);
    let Some(osp) = DiskIndex::projection_source(&dir.join("osp"))? else {
        return Ok(None);
    };
    let measured = matches!(layout, PosLayout::Cap(_, _))
        && match std::env::var("TL_POS_PROFILE").as_deref() {
            Ok("measure") => true,
            Ok("full") | Err(std::env::VarError::NotPresent) => false,
            _ => return Err(io::Error::new(io::ErrorKind::InvalidInput, "TL_POS_PROFILE must be full or measure")),
        };
    let path = dir.join("pos");
    let mut out = BufWriter::with_capacity(
        256 * 1024,
        OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(&path)?,
    );
    let mut header = [0; HEADER as usize];
    // Local frames and borrowed OSP frames share a decoder, selected
    // solely by the projection header, including after process restart.
    let adaptive = osp.codec == Some(Format::Adaptive);
    let magic = layout.format().magic(adaptive);
    let version = if adaptive { IndexVersion::current::<3>() } else { IndexVersion::V5 };
    header[..8].copy_from_slice(magic);
    header[8..16].copy_from_slice(&osp.len().to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    out.write_all(&header)?;
    let mut directory = Vec::with_capacity(osp.block_count());
    let capped = matches!(layout, PosLayout::Cap(_, _) | PosLayout::Guard(_, _));
    if let PosLayout::Cap(rate, calls) | PosLayout::Guard(rate, calls) = layout {
        scatter(&osp, layout, version, &mut ranges, false, |id, _, frame| {
            directory.push(if guard {
                frame.menu(id)?
            } else if measured {
                frame.measured_profile(id, rate)?
            } else {
                frame.profile(id, rate)?
            });
            Ok(())
        })?;
        if directory.len() != osp.block_count() {
            return Err(invalid("incomplete POS profile"));
        }
        let limit = directory.len() as u64 * u64::from(calls) / 1000;
        if guard {
            let policy = balance::guard::Policy::selected()?;
            balance::guard::assign(&mut directory, rate, limit, policy)?;
        } else {
            balance::assign(&mut directory, limit);
        }
        for (first, range) in ranges.values_mut() {
            range.start = *first;
        }
    }
    let mut written = 0;
    scatter(&osp, layout, version, &mut ranges, true, |id, last, frame| {
        let bytes = match layout {
            PosLayout::Budget(rate) | PosLayout::Balance(rate) | PosLayout::Slice(rate) => frame.choose(rate)?,
            PosLayout::Cap(_, _) | PosLayout::Guard(_, _) => {
                let profile = directory.get(written).ok_or_else(|| invalid("unexpected POS replay frame"))?;
                frame.realize(id, profile)?
            }
            _ => frame.unpriced()?,
        };
        out.write_all(&bytes)?;
        let mut entry = [0; 36];
        for (dst, term) in entry[..24].as_chunks_mut::<8>().0.iter_mut().zip(last) {
            dst.copy_from_slice(&term.0.to_le_bytes());
        }
        entry[24..28].copy_from_slice(&block_codec::crc32c(&bytes).to_le_bytes());
        entry[28..32].copy_from_slice(&(bytes.len() as u32).to_le_bytes());
        entry[32..].copy_from_slice(&id.to_le_bytes());
        if capped {
            directory[written] = entry;
        } else {
            directory.push(entry);
        }
        written += 1;
        Ok(())
    })?;
    if written != osp.block_count() {
        return Err(invalid("incomplete POS projection"));
    }
    drop(osp);
    out.write_all(directory.as_flattened())?;
    let footer = Sha256::new()
        .chain_update(header)
        .chain_update(directory.as_flattened())
        .finalize();
    out.write_all(&footer)?;
    out.flush()?;
    out.get_ref().sync_all()?;
    drop(directory);
    Ok(Some(DiskIndex::<3>::open(path)?.identity()))
}

/// Both passes visit frames in deterministic OSP completion order.
/// The second pass can reproduce the chosen payload without a spool.
fn scatter(
    osp: &DiskIndex<3>,
    layout: PosLayout,
    version: IndexVersion,
    ranges: &mut Buckets,
    emit: bool,
    mut flush: impl FnMut(u32, Key, balance::Frame<'_>) -> io::Result<()>,
) -> io::Result<()> {
    let mut partial = HashMap::<u32, Partial>::default();
    let mut rank = 0;
    let guard = matches!(layout, PosLayout::Guard(_, _));
    let mut window = matches!(layout, PosLayout::Slice(_) | PosLayout::Cap(_, _) | PosLayout::Guard(_, _))
        .then(block_codec::slice::Window::default);
    let partial_donors = layout.format().partial();
    osp.visit_encoded(0..osp.block_count(), |offset, data, rows| {
        if let Some(window) = &mut window {
            window.advance(offset, data, rows);
        }
        for &[o, s, p] in rows {
            let pos = ranges
                .get_mut(&p)
                .and_then(|(_, range)| range.next())
                .ok_or_else(|| invalid("unexpected OSP predicate"))?;
            let id = (pos / BLOCK_ROWS) as u32;
            let n = (osp.len() - u64::from(id) * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
            let b = partial.entry(id).or_insert_with(Partial::empty);
            if guard && b.filled == 0 && pos.is_multiple_of(BLOCK_ROWS)
                && let Some(w) = &window
            {
                b.edges.capture(w, rank, emit);
            }
            b.push((pos % BLOCK_ROWS) as usize, rank, [p, o, s]);
            if partial_donors {
                b.edges.observe(b.first, rank);
            }
            rank += 1;
            if b.filled == n {
                let rows = &b.rows[..n];
                let borrowed;
                let filtered;
                let span = rank - b.first;
                let homogeneous = rows[0][0] == rows[n - 1][0];
                let whole: Option<&[u8]> = if b.contiguous && layout != PosLayout::Transpose {
                    borrowed = osp.reference(b.first, n);
                    Some(&borrowed)
                } else if layout.format() != shared::Projection::Direct
                    && homogeneous
                    && span > n as u64
                    && span <= 2 * BLOCK_ROWS - b.first % BLOCK_ROWS
                {
                    // Every occurrence of this predicate in the interval
                    // was scattered here, in increasing OSP rank.
                    filtered = osp.filtered_reference(b.first, span as usize);
                    Some(&filtered)
                } else {
                    None
                };
                let donors = if homogeneous && partial_donors {
                    let packed = if guard { window.as_ref() } else { None };
                    b.edges.complete(osp, b.first, rank - 1, packed, emit)
                } else {
                    None
                };
                let slice = window.as_ref()
                    .filter(|_| homogeneous && whole.is_some())
                    .map(|w| w.interval((b.first % BLOCK_ROWS) as usize, span as usize));
                flush(id, rows[n - 1], balance::Frame::new(rows, version, whole, donors, slice))?;
                partial.remove(&id);
            }
        }
        Ok(())
    })?;
    if !partial.is_empty() || ranges.values().any(|(_, r)| !r.is_empty()) {
        return Err(invalid("incomplete POS projection"));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;
    use std::fs::{self, File};
    use std::os::unix::fs::FileExt;

    #[test]
    fn price_defaults_and_invalid_values() {
        assert_eq!(call_limit(None).unwrap(), 1_000);
        for v in [0, 755, 1_000, 2_000] {
            assert_eq!(call_limit(Some(&v.to_string())).unwrap(), v);
        }
        for value in ["", "-1", "1.0", "calls", "2001", "65536"] {
            assert_eq!(
                call_limit(Some(value)).unwrap_err().kind(),
                io::ErrorKind::InvalidInput
            );
        }
        assert_eq!(read_rate(None).unwrap(), 1_000);
        assert_eq!(read_rate(Some("0")).unwrap(), 0);
        assert_eq!(read_rate(Some("4294967295")).unwrap(), u32::MAX);
        for value in ["", "-1", "1.0", "reads", "4294967296"] {
            assert_eq!(
                read_rate(Some(value)).unwrap_err().kind(),
                io::ErrorKind::InvalidInput
            );
        }
    }

    fn prepare(dir: &Path, keys: &[[u64; 3]]) -> Vec<Key> {
        let mut pos = Vec::new();
        for (name, order) in [("pso", [0, 2, 1]), ("osp", [1, 2, 0]), ("pos", [0, 1, 2])] {
            pos = keys
                .iter()
                .map(|row| order.map(|i: usize| TermId(row[i])))
                .collect();
            pos.sort_unstable();
            pos.dedup();
            if name != "pos" {
                write_index(File::create(dir.join(name)).unwrap(), pos.iter().copied()).unwrap();
            }
        }
        pos
    }

    #[test]
    fn residual_and_borrowed_frames_follow_logical_pos_order() {
        let dir = std::env::temp_dir().join(format!("tl-transpose-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        for len in [0u64, 1, 17, 255, 256, 257, 512, 1023, 73_129] {
            let keys: Vec<_> = (0..len)
                .map(|i| {
                    let p = if i % 2017 < 1031 { 3 } else { 1 + i * 59 % 47 };
                    [p, (i / 13) + 1, (i.wrapping_mul(17u64) % 197) + 1]
                })
                .collect();
            let rows = prepare(&dir, &keys);
            for mode in [
                PosLayout::Transpose, PosLayout::Share, PosLayout::Filter, PosLayout::Budget(1000),
                PosLayout::Balance(0), PosLayout::Balance(1000), PosLayout::Balance(u32::MAX),
                PosLayout::Slice(1000), PosLayout::Slice(6000),
                PosLayout::Cap(1000, 0), PosLayout::Cap(1000, 755),
                PosLayout::Cap(1000, 2000), PosLayout::Cap(u32::MAX, 1250),
                PosLayout::Guard(0, 0), PosLayout::Guard(1000, 500), PosLayout::Guard(1000, 1000),
                PosLayout::Guard(u32::MAX, 1250),
            ] {
                let identity = transpose_pos(&dir, mode, 4 << 20).unwrap().unwrap();
                let pos = DiskIndex::<3>::open(dir.join("pos")).unwrap();
                assert_eq!(pos.identity(), identity);
                pos.validate().unwrap();
                let mut actual = Vec::new();
                pos.visit_uncached(0..pos.block_count(), |block| {
                    actual.extend_from_slice(block);
                    Ok(())
                })
                .unwrap();
                assert_eq!(actual, rows);
                for (i, row) in rows.iter().enumerate().step_by(37) {
                    assert_eq!(pos.range(row).unwrap(), i as u64..(i + 1) as u64);
                    assert_eq!(pos.seek_value(&row[..2], row[2]).unwrap(), Some(row[2]));
                }
                fs::remove_file(dir.join("pos")).unwrap();
            }
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn adaptive_osp_frames_can_be_referenced_across_original_frame_boundaries() {
        let dir = std::env::temp_dir().join(format!("tl-adaptive-pos-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        // Within the second predicate the same ordering is shared, with
        // a row preceding the run in OSP and following it in POS.
        let mut osp: Vec<_> = (1..=1039u64)
            .map(|i| [1, i, if i == 1 { 2 } else { 1 }].map(TermId))
            .collect();
        let mut pso: Vec<_> = osp.iter().map(|&[o,s,p]| [p,s,o]).collect();
        pso.sort_unstable();
        for (name, rows) in [("osp", &osp), ("pso", &pso)] {
            crate::disk_index::write_index_format(
                File::create(dir.join(name)).unwrap(),
                rows.len() as u64,
                rows.iter().copied().map(Ok),
                IndexVersion::V6(block_codec::Policy::All),
            ).unwrap();
        }
        let bytes = fs::read(dir.join("osp")).unwrap();
        assert_eq!(&bytes[..8], b"RDFIDX06");
        assert!(bytes[HEADER as usize + 25] > 64);
        transpose_pos(&dir, PosLayout::Share, 1 << 20).unwrap().unwrap();
        let bytes = fs::read(dir.join("pos")).unwrap();
        assert_eq!(&bytes[..8], b"RDFPOS02");
        let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert_eq!(index.blocks[0].length as usize, shared::REFERENCE);
        assert_ne!(index.blocks.last().unwrap().length as usize, shared::REFERENCE);
        for row in &mut osp {
            *row = [row[2], row[0], row[1]];
        }
        osp.sort_unstable();
        index.validate().unwrap();
        for (i, row) in osp.iter().enumerate() {
            assert_eq!(index.get(i as u64).unwrap(), *row);
        }
        let source = OpenOptions::new().write(true).open(dir.join("osp")).unwrap();
        let offset = HEADER + 27;
        source.write_all_at(&[0xff], offset).unwrap();
        assert!(index.validate().is_err());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn interrupted_predicate_references_require_exact_endpoints_and_count() {
        let dir = std::env::temp_dir().join(format!("tl-filter-pos-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        // Across 511 OSP rows, the first predicate occurs at even
        // zero-based positions and the second at odd positions.
        let keys: Vec<_> = (0..511).map(|i| [1 + i % 2, 1, 1 + i]).collect();
        let rows = prepare(&dir, &keys);
        transpose_pos(&dir, PosLayout::Filter, 1 << 20).unwrap().unwrap();
        let bytes = fs::read(dir.join("pos")).unwrap();
        let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert!(index.blocks.iter().all(|b| b.length as usize == shared::FILTER_REFERENCE));
        assert_eq!(&bytes[..8], shared::Projection::Filtered.magic(index.codec == Some(Format::Adaptive)));
        index.validate().unwrap();
        for (i, row) in rows.iter().enumerate() {
            assert_eq!(index.get(i as u64).unwrap(), *row);
        }
        let offset = index.blocks[0].offset as usize;
        let mut descriptor = bytes[offset..offset + shared::FILTER_REFERENCE].to_vec();
        let mut decoded = Vec::<Key>::new();
        let file = File::open(dir.join("osp")).unwrap();
        let codec = index.codec.unwrap();
        shared::project(&file, &descriptor, ROWS, codec, &mut decoded).unwrap();
        assert_eq!(decoded, &rows[..ROWS]);
        for span in [0u16, 256, 509, 510, 512, 513, u16::MAX] {
            descriptor[shared::REFERENCE..].copy_from_slice(&span.to_le_bytes());
            assert!(shared::project(&file, &descriptor, ROWS, codec, &mut decoded).is_err());
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn one_endpoint_can_be_cheaper_even_when_the_middle_cannot_be_shared() {
        let dir = std::env::temp_dir().join(format!("tl-edges-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        for wide in [false, true] {
            for suffix in [false, true] {
                // 255 hits on one side and one on the other. In the wide
                // case there is a gap of an entire intervening OSP block
                // and an extra interruption inside the high-density donor.
                let len = if wide { 768 } else { 512 };
                let keys: Vec<_> = (0..len).map(|i| {
                    let rank = if suffix { len - 1 - i } else { i };
                    let selected = if wide {
                        (1..=255).contains(&rank) && rank != 128 || (512..514).contains(&rank)
                    } else {
                        (1..=256).contains(&rank)
                    };
                    [if selected { 1 } else { 2 }, 1, 1 + i * 1009]
                }).collect();
                let rows = prepare(&dir, &keys);
                let materialized = IndexVersion::current::<3>().encode(&rows[..ROWS]).unwrap();
                let mut last_stored = 0;
                let mut last_read = usize::MAX;
                for rate in [0, 250, 500, 1000, 2000, 6000, u32::MAX] {
                    transpose_pos(&dir, PosLayout::Balance(rate), 1 << 20).unwrap().unwrap();
                    let bytes = fs::read(dir.join("pos")).unwrap();
                    let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
                    index.validate().unwrap();
                    let mut actual = Vec::new();
                    index.visit_uncached(0..index.block_count(), |part| {
                        actual.extend_from_slice(part);
                        Ok(())
                    }).unwrap();
                    assert_eq!(actual, rows);
                    let meta = index.blocks[0];
                    let start = meta.offset as usize;
                    let block = &bytes[start..start + meta.length as usize];
                    let size = |at| u16::from_le_bytes(block[at..at + 2].try_into().unwrap()) as usize;
                    let source = if block.len() < 27 {
                        size(10) + size(16)
                    } else if balance::has_donor(block) {
                        size(block.len() - 7)
                    } else {
                        0
                    };
                    // A higher price on misses cannot increase requested bytes
                    // or decrease stored bytes for the same candidates.
                    assert!(block.len() >= last_stored && block.len() <= materialized.len());
                    assert!(block.len() + source <= last_read);
                    last_stored = block.len();
                    last_read = block.len() + source;
                    if rate == 1000 {
                        assert_eq!(block[24], if suffix { 255 } else { 254 });
                        let file = File::open(dir.join("osp")).unwrap();
                        let mut decoded = Vec::<Key>::new();
                        let codec = index.codec.unwrap();
                        for at in [0, 8, 10, 12, 16] {
                            let mut corrupt = block.to_vec();
                            corrupt[block.len() - 17 + at] ^= 1;
                            assert!(balance::project(&file, &corrupt, ROWS, codec, &mut decoded).is_err());
                        }
                        let mut wrong_format = bytes.clone();
                        let magic = shared::Projection::Filtered.magic(codec == Format::Adaptive);
                        wrong_format[..8].copy_from_slice(magic);
                        let end = bytes.len() - 32;
                        let digest = Sha256::new().chain_update(&wrong_format[..24])
                            .chain_update(&wrong_format[end - 36 * index.block_count()..end]).finalize();
                        wrong_format[end..].copy_from_slice(&digest);
                        let legacy = dir.join("legacy");
                        fs::write(&legacy, wrong_format).unwrap();
                        assert!(DiskIndex::<3>::open(&legacy).unwrap().validate().is_err());
                    }
                    fs::remove_file(dir.join("pos")).unwrap();
                }
            }
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn subject_slices_bind_requested_bytes_and_full_osp_validation_covers_the_rest() {
        let dir = std::env::temp_dir().join(format!("tl-slices-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let keys: Vec<_> = (0..512)
            .map(|i| [if (1..=256).contains(&i) { 1 } else { 2 }, 1, 1 + i * 1009])
            .collect();
        let rows = prepare(&dir, &keys);
        transpose_pos(&dir, PosLayout::Slice(1000), 1 << 20).unwrap().unwrap();
        let pos = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        pos.validate().unwrap();
        let bytes = fs::read(dir.join("pos")).unwrap();
        let at = pos.blocks[0].offset as usize;
        let block = &bytes[at..at + pos.blocks[0].length as usize];
        assert!(block_codec::slice::encoded(block));
        assert_eq!(pos.read_block(0).unwrap(), rows[..ROWS]);
        let osp = DiskIndex::<3>::open(dir.join("osp")).unwrap();
        let file = OpenOptions::new().write(true).read(true).open(dir.join("osp")).unwrap();
        let source = u64::from_le_bytes(block[..8].try_into().unwrap());
        for offset in [source, source - 1] {
            let mut original = [0];
            file.read_exact_at(&mut original, offset).unwrap();
            file.write_all_at(&[original[0] ^ 1], offset).unwrap();
            if offset == source {
                assert!(pos.read_block(0).is_err());
            } else {
                assert_eq!(pos.read_block(0).unwrap(), rows[..ROWS]);
            }
            assert!(osp.validate().is_err());
            file.write_all_at(&original, offset).unwrap();
        }
        osp.validate().unwrap();
        pos.validate().unwrap();
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn no_shortcuts_after_damage_or_bucket_refusal() {
        let dir = std::env::temp_dir().join(format!("tl-damaged-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let keys: Vec<_> = (1..=1000).map(|s| [2, 1, s]).collect();
        prepare(&dir, &keys);
        assert!(transpose_pos(&dir, PosLayout::Share, 1).unwrap().is_none());
        assert!(!dir.join("pos").exists());
        transpose_pos(&dir, PosLayout::Share, 1 << 20).unwrap().unwrap();
        let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert_eq!(
            fs::metadata(dir.join("pos")).unwrap().len(),
            HEADER + 4 * (36 + super::super::shared::REFERENCE as u64) + 32
        );
        index.validate().unwrap();
        let f = OpenOptions::new()
            .write(true)
            .read(true)
            .open(dir.join("osp"))
            .unwrap();
        let mut b = [0];
        f.read_exact_at(&mut b, HEADER + 30).unwrap();
        f.write_all_at(&[b[0] ^ 1], HEADER + 30).unwrap();
        assert!(index.validate().is_err());
        fs::remove_file(dir.join("osp")).unwrap();
        assert!(DiskIndex::<3>::open(dir.join("pos")).is_err());
        fs::remove_dir_all(dir).unwrap();
    }
}
