//! Build a POS projection of an immutable OSP stream. Within a predicate,
//! OSP is already in (object, subject) order. PSO supplies exact bucket
//! boundaries. Scatter to partial blocks by predicate. The default writer
//! flushes at completion. The optional planner controls physical order.
//!
//! If every row of a logical POS block is a contiguous OSP interval, the
//! block can instead name that interval. A reference checksums both source
//! frames, including any unprojected rows. No references to references.
mod cost;
mod output;
mod source;
mod stream;
pub use stream::audit_pos;

use super::{
    BLOCK_ROWS, BlockIdBuildHasher, DiskIndex, Format, HEADER, IndexVersion, invalid, shared,
};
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
type Buckets = HashMap<TermId, Bucket>;
const PER_PREDICATE: usize = 16 << 10;

#[derive(Clone)]
struct Bucket {
    positions: Range<u64>,
    previous_object: TermId,
}

/// PSO and POS have exactly the same predicate boundaries. A block
/// ending inside the current predicate cannot contain a new one.
#[derive(Default)]
struct Boundaries {
    ranges: Buckets,
    head: Option<TermId>,
    next: u64,
}

impl Boundaries {
    fn skip(&mut self, last: TermId, rows: u64) -> bool {
        if self.head != Some(last) {
            return false;
        }
        self.next = (self.next + BLOCK_ROWS).min(rows);
        true
    }

    fn insert(&mut self, block: &[Key], rows: u64, limit: usize) -> bool {
        for &[p, ..] in block {
            if self.head != Some(p) {
                if self.ranges.len() >= limit {
                    return false;
                }
                if let Some(prev) = self.head {
                    self.ranges.get_mut(&prev).unwrap().positions.end = self.next;
                }
                self.ranges.insert(
                    p,
                    Bucket {
                        positions: self.next..rows,
                        previous_object: TermId(0),
                    },
                );
                self.head = Some(p);
            }
            self.next += 1;
        }
        true
    }
}

impl DiskIndex<3> {
    /// Decode only PSO boundary blocks to recover each predicate's range.
    /// For bounded ingestion, decline the plan before creating the destination
    /// if partial block storage for the distinct predicates would be too large.
    fn buckets(&self, limit: usize) -> io::Result<Option<Buckets>> {
        let mut boundaries = Boundaries::default();
        let mut buffer = Vec::new();
        for (id, &[last, ..]) in self.last_keys.iter().enumerate() {
            if boundaries.skip(last, self.rows) {
                continue;
            }
            self.read_block_into(id as u64, &mut buffer)?;
            if !boundaries.insert(&buffer, self.rows, limit) {
                return Ok(None);
            }
        }
        Ok(Some(boundaries.ranges))
    }
}

struct Partial {
    rows: Box<[Key; ROWS]>,
    first: u64,
    filled: usize,
    contiguous: bool,
    continues: bool,
}

impl Partial {
    fn empty() -> Self {
        Self {
            rows: Box::new([[TermId(0); 3]; ROWS]),
            first: 0,
            filled: 0,
            contiguous: true,
            continues: false,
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
    share: bool,
    budget: usize,
) -> io::Result<Option<[u8; 32]>> {
    if std::env::var("TL_POS_OUTPUT").as_deref() == Ok("stream") {
        let trace = std::env::var("TL_POS_OUTPUT_TRACE").as_deref() == Ok("1");
        return stream::build(dir, share, budget, cost::Price::configured()?, trace);
    }
    let pso = DiskIndex::open(dir.join("pso"))?;
    if pso.block_count() > u32::MAX as usize {
        return Ok(None);
    }
    // At most two unfinished blocks per predicate (including a block
    // straddling several predicates) plus routing and table overhead.
    let Some(ranges) = pso.buckets(budget / PER_PREDICATE)? else {
        return Ok(None);
    };
    drop(pso);
    let Some(osp) = DiskIndex::projection_source(&dir.join("osp"))? else {
        return Ok(None);
    };
    if let Some(policy) = output::Policy::configured()? {
        return policy.build(dir, osp, ranges, share, budget);
    }
    immediate(dir, osp, ranges, share)
}

fn encoding(osp: &DiskIndex<3>) -> io::Result<([u8; HEADER as usize], IndexVersion)> {
    projection_header(osp.codec, osp.len())
}

fn projection_header(
    codec: Option<Format>,
    rows: u64,
) -> io::Result<([u8; HEADER as usize], IndexVersion)> {
    let mut header = [0; HEADER as usize];
    // Local frames and borrowed OSP frames share a decoder, selected
    // solely by the projection header, including after process restart.
    let (magic, version) = match codec {
        Some(Format::Stratified) => (shared::STRATIFIED, IndexVersion::V17),
        Some(Format::Lagged) => (shared::LAGGED, IndexVersion::V18),
        Some(Format::Adaptive) => (shared::ADAPTIVE, match IndexVersion::current::<3>() {
            IndexVersion::V17 | IndexVersion::V18 => IndexVersion::V6(block_codec::Policy::All),
            v => v,
        }),
        Some(Format::Rotated(packing)) => (shared::MAGIC, IndexVersion::V5(packing)),
        _ => return Err(invalid("unsupported OSP projection source")),
    };
    header[..8].copy_from_slice(magic);
    header[8..16].copy_from_slice(&rows.to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    Ok((header, version))
}

fn choose<'a>(
    rows: &[Key],
    local: &'a [u8],
    reference: Option<&'a [u8; shared::REFERENCE]>,
    price: cost::Price,
) -> (&'a [u8], u16, u16) {
    let keys = key_count(rows);
    if let Some(descriptor) = reference {
        let charge = shared::donor_work(descriptor, rows.len()).0;
        if price.borrow(keys, local.len(), charge) {
            return (descriptor, keys, charge as u16);
        }
    }
    (local, keys, 0)
}

fn key_count(rows: &[Key]) -> u16 {
    1 + rows
        .windows(2)
        .filter(|pair| pair[0][..2] != pair[1][..2])
        .count() as u16
}

fn directory_entry(id: u32, last: Key, crc: u32, length: u32) -> [u8; 36] {
    let mut entry = [0; 36];
    for (term, bytes) in last.iter().zip(entry[..24].as_chunks_mut::<8>().0) {
        bytes.copy_from_slice(&term.0.to_le_bytes());
    }
    entry[24..28].copy_from_slice(&crc.to_le_bytes());
    entry[28..32].copy_from_slice(&length.to_le_bytes());
    entry[32..].copy_from_slice(&id.to_le_bytes());
    entry
}

fn immediate(
    dir: &Path,
    osp: DiskIndex<3>,
    ranges: Buckets,
    share: bool,
) -> io::Result<Option<[u8; 32]>> {
    let (header, version) = encoding(&osp)?;
    let path = dir.join("pos");
    let mut out = BufWriter::with_capacity(
        256 * 1024,
        OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(&path)?,
    );
    out.write_all(&header)?;
    let mut directory = Vec::with_capacity(osp.block_count() * 36);
    scatter(&osp, ranges, |id, rows, start| {
        let local;
        let borrowed;
        let bytes: &[u8] = if let Some(first) = start.filter(|_| share) {
            borrowed = osp.reference(first, rows.len());
            &borrowed
        } else {
            local = version.encode(rows)?;
            &local
        };
        out.write_all(bytes)?;
        let crc = block_codec::crc32c(bytes);
        let entry = directory_entry(id, rows[rows.len() - 1], crc, bytes.len() as u32);
        directory.extend_from_slice(&entry);
        Ok(())
    })?;
    drop(osp);
    out.write_all(&directory)?;
    let footer = Sha256::new()
        .chain_update(header)
        .chain_update(&directory)
        .finalize();
    out.write_all(&footer)?;
    out.flush()?;
    out.get_ref().sync_all()?;
    drop(directory);
    Ok(Some(DiskIndex::<3>::open(path)?.identity()))
}

fn scatter(
    osp: &DiskIndex<3>,
    ranges: Buckets,
    mut emit: impl FnMut(u32, &[Key], Option<u64>) -> io::Result<()>,
) -> io::Result<()> {
    let mut router = Router::new(ranges, osp.len());
    osp.visit_uncached(0..osp.block_count(), |rows| {
        router.push(rows, |id, rows, start, _| emit(id, rows, start))
    })?;
    router.finish().map(|_| ())
}

struct Router {
    ranges: Buckets,
    partial: HashMap<u32, Partial>,
    rows: u64,
    rank: u64,
    filled: u64,
    peak: usize,
}

impl Router {
    fn new(ranges: Buckets, rows: u64) -> Self {
        Self {
            ranges,
            partial: HashMap::default(),
            rows,
            rank: 0,
            filled: 0,
            peak: 0,
        }
    }

    fn push(
        &mut self,
        rows: &[Key],
        mut emit: impl FnMut(u32, &[Key], Option<u64>, bool) -> io::Result<()>,
    ) -> io::Result<()> {
        for &[o, s, p] in rows {
            let bucket = self
                .ranges
                .get_mut(&p)
                .ok_or_else(|| invalid("unexpected OSP predicate"))?;
            let pos = bucket
                .positions
                .next()
                .ok_or_else(|| invalid("unexpected OSP predicate"))?;
            let id = (pos / BLOCK_ROWS) as u32;
            let n = (self.rows - u64::from(id) * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
            let dest = (pos % BLOCK_ROWS) as usize;
            let b = self.partial.entry(id).or_insert_with(Partial::empty);
            // The first row can arrive after a later row in a mixed frame.
            if dest == 0 {
                b.continues = bucket.previous_object == o;
            }
            bucket.previous_object = o;
            b.push(dest, self.rank, [p, o, s]);
            self.rank += 1;
            if b.filled == n {
                emit(
                    id,
                    &b.rows[..n],
                    b.contiguous.then_some(b.first),
                    b.continues,
                )?;
                self.filled += 1;
                self.peak = self.peak.max(self.partial.len());
                self.partial.remove(&id);
            }
        }
        Ok(())
    }

    fn finish(self) -> io::Result<usize> {
        if !self.partial.is_empty()
            || self.ranges.values().any(|r| !r.positions.is_empty())
            || self.filled != self.rows.div_ceil(BLOCK_ROWS)
        {
            return Err(invalid("incomplete POS projection"));
        }
        Ok(self.peak)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;
    use std::fs::{self, File};
    use std::os::unix::fs::FileExt;

    pub(super) fn prepare(dir: &Path, keys: &[[u64; 3]]) -> Vec<Key> {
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
            for share in [false, true] {
                let identity = transpose_pos(&dir, share, 4 << 20).unwrap().unwrap();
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
        for (version, source, projection) in [
            (IndexVersion::V6(block_codec::Policy::All), b"RDFIDX06", b"RDFPOS02"),
            (IndexVersion::V17, b"RDFIDX17", b"RDFPOS17"),
            (IndexVersion::V18, b"RDFIDX18", b"RDFPOS18"),
        ] {
            check_adaptive_projection(version, source, projection);
        }
    }

    fn check_adaptive_projection(version: IndexVersion, source: &[u8; 8], projection: &[u8; 8]) {
        let dir = std::env::temp_dir().join(format!("tl-adaptive-pos-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        // Within the second predicate the same ordering is shared, with
        // a row preceding the run in OSP and following it in POS.
        let mut osp: Vec<_> = (1..=1039u64)
            .map(|i| {
                let s = match version {
                    IndexVersion::V17 => (6_u64 << 60) + i * 1_000_000,
                    IndexVersion::V18 => i << 32,
                    _ => i,
                };
                [1, s, if i == 1 { 2 } else { 1 }].map(TermId)
            })
            .collect();
        let mut pso: Vec<_> = osp.iter().map(|&[o,s,p]| [p,s,o]).collect();
        pso.sort_unstable();
        for (name, rows) in [("osp", &osp), ("pso", &pso)] {
            crate::disk_index::write_index_format(
                File::create(dir.join(name)).unwrap(),
                rows.len() as u64,
                rows.iter().copied().map(Ok),
                version,
            ).unwrap();
        }
        let bytes = fs::read(dir.join("osp")).unwrap();
        assert_eq!(&bytes[..8], source);
        assert!(bytes[HEADER as usize + 25] > 64);
        if version == IndexVersion::V18 {
            assert_eq!(bytes[HEADER as usize + 25], 195);
        }
        transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
        let bytes = fs::read(dir.join("pos")).unwrap();
        assert_eq!(&bytes[..8], projection);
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
    fn no_shortcuts_after_damage_or_bucket_refusal() {
        let dir = std::env::temp_dir().join(format!("tl-damaged-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let keys: Vec<_> = (1..=1000).map(|s| [2, 1, s]).collect();
        prepare(&dir, &keys);
        assert!(transpose_pos(&dir, true, 1).unwrap().is_none());
        assert!(!dir.join("pos").exists());
        transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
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
