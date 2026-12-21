//! Build a POS projection of an immutable OSP stream. Within a predicate,
//! OSP is already in (object, subject) order. PSO supplies exact bucket
//! boundaries. Scatter to one partial block per predicate and flush full
//! blocks immediately. The directory maps physical order back to POS.
//!
//! If every row of a logical POS block is a contiguous OSP interval, the
//! block can instead name that interval. A reference checksums both source
//! frames, including any unprojected rows. No references to references.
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

impl DiskIndex<3> {
    /// Decode only PSO boundary blocks to recover each predicate's range.
    /// For bounded ingestion, decline the plan before creating the destination
    /// if partial block storage for the distinct predicates would be too large.
    fn buckets(&self, limit: usize) -> io::Result<Option<HashMap<TermId, Range<u64>>>> {
        let mut next = 0;
        let mut ranges = HashMap::<TermId, Range<u64>>::default();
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
                        ranges.get_mut(&prev).unwrap().end = next;
                    }
                    ranges.insert(p, next..self.rows);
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
}

impl Partial {
    fn empty() -> Self {
        Self {
            rows: Box::new([[TermId(0); 3]; ROWS]),
            first: 0,
            filled: 0,
            contiguous: true,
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

#[derive(Clone, Copy)]
enum Sharing {
    Disabled,
    Contiguous { debit: Option<u32> },
}

impl Sharing {
    fn configured(enabled: bool, price: Option<std::ffi::OsString>) -> io::Result<Self> {
        if !enabled {
            return Ok(Self::Disabled);
        }
        let debit = price
            .map(|s| {
                s.to_str().and_then(|v| v.parse().ok()).ok_or_else(|| {
                    io::Error::new(
                        io::ErrorKind::InvalidInput,
                        "TL_POS_CALL_BYTES expects a nonnegative u32",
                    )
                })
            })
            .transpose()?;
        Ok(Self::Contiguous { debit })
    }
}

pub(crate) fn transpose_pos(
    dir: &Path,
    share: bool,
    budget: usize,
) -> io::Result<Option<[u8; 32]>> {
    let policy = Sharing::configured(share, std::env::var_os("TL_POS_CALL_BYTES"))?;
    transpose(dir, policy, budget)
}

fn transpose(dir: &Path, policy: Sharing, budget: usize) -> io::Result<Option<[u8; 32]>> {
    let pso = DiskIndex::open(dir.join("pso"))?;
    if pso.block_count() > u32::MAX as usize {
        return Ok(None);
    }
    // At most two unfinished blocks per predicate (including a block
    // straddling several predicates) plus routing and table overhead.
    let Some(mut ranges) = pso.buckets(budget / (16 << 10))? else {
        return Ok(None);
    };
    drop(pso);
    let Some(osp) = DiskIndex::projection_source(&dir.join("osp"))? else {
        return Ok(None);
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
    let (magic, version) = match osp.codec {
        Some(Format::Adaptive) => (shared::ADAPTIVE, IndexVersion::current::<3>()),
        Some(Format::Rotated(packing)) => (shared::MAGIC, IndexVersion::V5(packing)),
        _ => return Err(invalid("unsupported OSP projection source")),
    };
    header[..8].copy_from_slice(magic);
    header[8..16].copy_from_slice(&osp.len().to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    out.write_all(&header)?;
    let mut directory = Vec::with_capacity(osp.block_count() * 36);
    let mut partial = HashMap::<u32, Partial>::default();
    let mut rank = 0;
    osp.visit_uncached(0..osp.block_count(), |rows| {
        for &[o, s, p] in rows {
            let pos = ranges
                .get_mut(&p)
                .and_then(Iterator::next)
                .ok_or_else(|| invalid("unexpected OSP predicate"))?;
            let id = (pos / BLOCK_ROWS) as u32;
            let n = (osp.len() - u64::from(id) * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
            let b = partial.entry(id).or_insert_with(Partial::empty);
            b.push((pos % BLOCK_ROWS) as usize, rank, [p, o, s]);
            rank += 1;
            if b.filled == n {
                let rows = &b.rows[..n];
                let local;
                let borrowed = match policy {
                    Sharing::Contiguous { debit } if b.contiguous => {
                        osp.reference(b.first, rows, debit)?
                    }
                    _ => None,
                };
                let bytes: &[u8] = if let Some(ref data) = borrowed {
                    data
                } else {
                    local = version.encode(rows)?;
                    &local
                };
                out.write_all(bytes)?;
                for term in rows[n - 1] {
                    directory.extend_from_slice(&term.0.to_le_bytes())
                }
                directory.extend_from_slice(&block_codec::crc32c(bytes).to_le_bytes());
                directory.extend_from_slice(&(bytes.len() as u32).to_le_bytes());
                directory.extend_from_slice(&id.to_le_bytes());
                partial.remove(&id);
            }
        }
        Ok(())
    })?;
    if !partial.is_empty()
        || ranges.values().any(|r| !r.is_empty())
        || directory.len() != osp.block_count() * 36
    {
        return Err(invalid("incomplete POS projection"));
    }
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;
    use std::fs::{self, File};
    use std::os::unix::fs::FileExt;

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
        let dir = std::env::temp_dir().join(format!("tl-adaptive-pos-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        // Within the second predicate the same ordering is shared, with
        // a row preceding the run in OSP and following it in POS.
        let mut osp: Vec<_> = (1..=1039u64)
            .map(|i| [1, i, if i == 1 { 2 } else { 1 }].map(TermId))
            .collect();
        let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
        pso.sort_unstable();
        for (name, rows) in [("osp", &osp), ("pso", &pso)] {
            crate::disk_index::write_index_format(
                File::create(dir.join(name)).unwrap(),
                rows.len() as u64,
                rows.iter().copied().map(Ok),
                IndexVersion::V6(block_codec::Policy::All),
            )
            .unwrap();
        }
        let bytes = fs::read(dir.join("osp")).unwrap();
        assert_eq!(&bytes[..8], b"RDFIDX06");
        assert!(bytes[HEADER as usize + 25] > 64);
        transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
        let bytes = fs::read(dir.join("pos")).unwrap();
        assert_eq!(&bytes[..8], b"RDFPOS02");
        let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert_eq!(index.blocks[0].length as usize, shared::REFERENCE);
        assert_ne!(
            index.blocks.last().unwrap().length as usize,
            shared::REFERENCE
        );
        for row in &mut osp {
            *row = [row[2], row[0], row[1]];
        }
        osp.sort_unstable();
        index.validate().unwrap();
        for (i, row) in osp.iter().enumerate() {
            assert_eq!(index.get(i as u64).unwrap(), *row);
        }
        let source = OpenOptions::new()
            .write(true)
            .open(dir.join("osp"))
            .unwrap();
        let offset = HEADER + 27;
        source.write_all_at(&[0xff], offset).unwrap();
        assert!(index.validate().is_err());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn donor_debit_is_an_independent_build_only_switch() {
        assert!(matches!(
            Sharing::configured(false, Some("bad".into())).unwrap(),
            Sharing::Disabled
        ));
        assert!(matches!(
            Sharing::configured(true, None).unwrap(),
            Sharing::Contiguous { debit: None }
        ));
        assert!(matches!(
            Sharing::configured(true, Some("0".into())).unwrap(),
            Sharing::Contiguous { debit: Some(0) }
        ));
        for invalid in ["", "1.5", "-1", "4294967296"] {
            assert!(Sharing::configured(true, Some(invalid.into())).is_err());
        }
    }

    #[test]
    fn bound_charges_both_donors_once_and_keeps_unshared_tail() -> io::Result<()> {
        let dir = std::env::temp_dir().join(format!("tl-priced-pos-{}", std::process::id()));
        fs::create_dir(&dir)?;
        let osp: Vec<_> = (1..=515)
            .map(|i| [1, i, if i == 1 { 2 } else { 1 }].map(TermId))
            .collect();
        let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
        pso.sort_unstable();
        let expected: Vec<_> = pso.iter().map(|&[p, s, o]| [p, o, s]).collect();
        let v5 = IndexVersion::V5(block_codec::Packing::Standard);
        for version in [v5, IndexVersion::V6(block_codec::Policy::All)] {
            for (name, rows) in [("osp", &osp), ("pso", &pso)] {
                crate::disk_index::write_index_format(
                    File::create(dir.join(name))?,
                    rows.len() as u64,
                    rows.iter().copied().map(Ok),
                    version,
                )?;
            }
            let donor = DiskIndex::<3>::open(dir.join("osp"))?;
            let borrowed = |i: usize| {
                shared::REFERENCE as u64
                    + u64::from(donor.blocks[i].length)
                    + u64::from(donor.blocks[i + 1].length)
            };
            let price = (v5.encode(&expected[..ROWS])?.len() as u64).checked_sub(borrowed(0));
            assert_eq!(price.is_some(), matches!(version, IndexVersion::V6(_)));
            let mut prices = vec![0, 64, u32::MAX];
            if let Some(p) = price {
                prices.extend([p as u32, p as u32 + 1]);
            }
            for debit in prices {
                let policy = Sharing::Contiguous { debit: Some(debit) };
                transpose(&dir, policy, 1 << 20)?.unwrap();
                let pos = DiskIndex::<3>::open(dir.join("pos"))?;
                pos.validate()?;
                for (i, rows) in expected.chunks(ROWS).enumerate() {
                    let baseline = v5.encode(rows)?.len();
                    let length = pos.blocks[i].length as usize;
                    assert!(length <= baseline);
                    assert_eq!(
                        length == shared::REFERENCE,
                        i < 2 && borrowed(i) + u64::from(debit) <= baseline as u64
                    );
                    assert_eq!(pos.read_block(i as u64)?, rows);
                    for row in rows {
                        assert_eq!(pos.seek_value(&row[..2], row[2])?, Some(row[2]));
                    }
                }
                fs::remove_file(dir.join("pos"))?;
            }
        }
        fs::remove_dir_all(dir)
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
