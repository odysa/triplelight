//! Plan complete logical POS frames before the first destination write.
//! Keep their encoded bytes if they fit. Otherwise replay the same checked
//! OSP stream directly into disjoint offsets computed from the plan.
#[cfg(test)]
mod tests;

use super::{
    Buckets, DiskIndex, HEADER, IndexVersion, Key, PER_PREDICATE, ROWS, TermId, block_codec,
    cost::{Cost, Price},
    directory_entry, encoding, invalid, scatter, shared,
};
use crate::disk_index::{BlockMeta, reader::READ_BYTES};
use sha2::{Digest, Sha256};
use std::{
    fs::{File, OpenOptions},
    io::{self, BufWriter, Seek, SeekFrom, Write},
    os::unix::fs::FileExt,
    path::Path,
};

pub(super) struct Policy {
    ordered: bool,
    stage_limit: usize,
    price: Price,
    trace: bool,
}

impl Policy {
    pub(super) fn configured() -> io::Result<Option<Self>> {
        let ordered = match std::env::var("TL_POS_OUTPUT").as_deref() {
            Ok("ordered") => true,
            Ok("scatter") => false,
            _ => return Ok(None),
        };
        let number = |name| -> io::Result<Option<u32>> {
            match std::env::var(name) {
                Ok(s) => s
                    .parse()
                    .map(Some)
                    .map_err(|_| invalid("invalid POS output setting")),
                Err(std::env::VarError::NotPresent) => Ok(None),
                Err(_) => Err(invalid("invalid POS output setting")),
            }
        };
        let stage_limit =
            number("TL_POS_STAGE_KIB")?.map_or(usize::MAX, |n| (n as usize).saturating_mul(1024));
        Ok(Some(Self {
            ordered,
            stage_limit,
            price: Price::new(
                number("TL_POS_WEIGHT")?,
                number("TL_POS_CALL_BYTES")?.unwrap_or(0),
            ),
            trace: std::env::var("TL_POS_OUTPUT_TRACE").as_deref() == Ok("1"),
        }))
    }

    pub(super) fn build(
        &self,
        dir: &Path,
        osp: DiskIndex<3>,
        ranges: Buckets,
        share: bool,
        budget: usize,
    ) -> io::Result<Option<[u8; 32]>> {
        let (header, version) = encoding(&osp)?;
        let blocks = osp.block_count();
        // Source metadata and the rank plan coexist. The 36-byte raw
        // directory is released before planning. Allow both I/O buffers,
        // 128 KiB for codec and fixed scratch, and the existing bucket
        // allowance (including the replay copy of the routing table).
        let fixed = blocks
            .saturating_mul(size_of::<BlockMeta>() + size_of::<Key>() + size_of::<Frame>())
            .saturating_add(ranges.len().saturating_mul(PER_PREDICATE))
            .saturating_add(2 * READ_BYTES + (128 << 10));
        let Some(spare) = budget.checked_sub(fixed) else {
            if self.trace {
                eprintln!("pos_output decision=budget budget={budget} fixed={fixed}");
            }
            return Ok(None);
        };
        let capacity = spare
            .min(self.stage_limit)
            .min(blocks.saturating_mul(27 + ROWS * 24));
        let mut plan = Plan::new(blocks, capacity)?;
        plan.collect(&osp, ranges.clone(), share, version, self.price)?;
        let (independent, scatter, ordered) = plan.costs();
        let selected = if self.ordered { &ordered } else { &scatter };
        let accepted = self.price.accepts(selected, &independent);
        if self.trace {
            for (label, cost) in [
                ("independent", independent),
                ("scatter", scatter),
                ("ordered", ordered),
            ] {
                cost.trace(label, self.price);
            }
            let decision = if !accepted {
                "independent"
            } else if self.ordered {
                "ordered"
            } else {
                "scatter"
            };
            eprintln!(
                "pos_output decision={decision} budget={budget} fixed={fixed} stage={capacity} payload={} retained={}",
                plan.bytes,
                plan.staged.is_some()
            );
        }
        // Refusal must leave the path available to the independent sort.
        if !accepted {
            return Ok(None);
        }
        let path = dir.join("pos");
        let file = OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(&path)?;
        let mut out = BufWriter::with_capacity(READ_BYTES, file);
        out.write_all(&header)?;
        if let Some(bytes) = plan.staged.take() {
            if self.ordered {
                for frame in &plan.frames {
                    let start = frame.offset as usize;
                    out.write_all(&bytes[start..start + usize::from(frame.size)])?;
                }
            } else {
                out.write_all(&bytes)?;
            }
        } else {
            out.flush()?;
            plan.replay(&osp, ranges, version, self.ordered, out.get_ref())?;
            out.seek(SeekFrom::Start(HEADER + plan.bytes))?;
        }
        drop(osp);
        plan.finish(out, header, self.ordered)?;
        Ok(Some(DiskIndex::<3>::open(path)?.identity()))
    }
}

/// One fixed-size slot per POS rank. Payload offsets exclude the header.
#[derive(Clone)]
struct Frame {
    last: Key,
    first: [TermId; 2],
    offset: u64,
    id: u32,
    crc: u32,
    keys: u16,
    local: u16,
    size: u16,
    donor: u16,
}
const _: () = assert!(size_of::<Frame>() == 64);

impl Frame {
    const EMPTY: Self = Self {
        last: [TermId(0); 3],
        first: [TermId(0); 2],
        offset: 0,
        id: 0,
        crc: 0,
        keys: 0,
        local: 0,
        size: 0,
        donor: 0,
    };

    fn write_at(&self, file: &File, rows: &[Key], bytes: &[u8]) -> io::Result<()> {
        if rows.last() != Some(&self.last)
            || bytes.len() != usize::from(self.size)
            || block_codec::crc32c(bytes) != self.crc
        {
            return Err(invalid("POS replay changed"));
        }
        file.write_all_at(bytes, HEADER + self.offset)
    }
}

struct Plan {
    staged: Option<Vec<u8>>,
    frames: Vec<Frame>,
    bytes: u64,
}

impl Plan {
    fn new(blocks: usize, capacity: usize) -> io::Result<Self> {
        let mut frames = Vec::new();
        frames.try_reserve_exact(blocks).map_err(io::Error::other)?;
        frames.resize(blocks, Frame::EMPTY);
        let mut body = Vec::new();
        let staged = (capacity != 0
            && body.try_reserve_exact(capacity).is_ok()
            && body.capacity() <= capacity)
            .then_some(body);
        Ok(Self {
            frames,
            staged,
            bytes: 0,
        })
    }

    fn collect(
        &mut self,
        osp: &DiskIndex<3>,
        ranges: Buckets,
        share: bool,
        version: IndexVersion,
        price: Price,
    ) -> io::Result<()> {
        scatter(osp, ranges, |id, rows, start| {
            let frame = &mut self.frames[id as usize];
            if frame.keys != 0 {
                return Err(invalid("duplicate POS frame"));
            }
            let keys = 1 + rows
                .windows(2)
                .filter(|pair| pair[0][..2] != pair[1][..2])
                .count() as u16;
            let local = version.encode(rows)?;
            let reference = start
                .filter(|_| share)
                .map(|first| osp.reference(first, rows.len()));
            let mut donor = 0;
            let mut bytes = local.as_slice();
            if let Some(ref descriptor) = reference {
                let charge = shared::donor_work(descriptor, rows.len()).0;
                if price.borrow(keys, local.len(), charge) {
                    donor = charge as u16;
                    bytes = descriptor;
                }
            }
            *frame = Frame {
                last: rows[rows.len() - 1],
                first: [rows[0][0], rows[0][1]],
                offset: self.bytes,
                id,
                crc: block_codec::crc32c(bytes),
                keys,
                local: local.len() as u16,
                size: bytes.len() as u16,
                donor,
            };
            self.bytes += bytes.len() as u64;
            if let Some(body) = &mut self.staged {
                if self.bytes <= body.capacity() as u64 {
                    body.extend_from_slice(bytes);
                } else {
                    self.staged = None;
                }
            }
            Ok(())
        })
    }

    fn costs(&self) -> (Cost, Cost, Cost) {
        let (mut independent, mut scatter, mut ordered) =
            (Cost::default(), Cost::default(), Cost::default());
        let mut previous: Option<&Frame> = None;
        for f in &self.frames {
            let continues = previous.is_some_and(|p| p.last[..2] == f.first);
            let adjacent = previous.is_some_and(|p| p.offset + u64::from(p.size) == f.offset);
            independent.add(f.keys, f.local, 0, continues);
            scatter.add(f.keys, f.size, f.donor, continues && adjacent);
            ordered.add(f.keys, f.size, f.donor, continues);
            previous = Some(f);
        }
        (independent, scatter, ordered)
    }

    fn replay(
        &mut self,
        osp: &DiskIndex<3>,
        ranges: Buckets,
        version: IndexVersion,
        ordered: bool,
        file: &File,
    ) -> io::Result<()> {
        if ordered {
            let mut offset = 0;
            for frame in &mut self.frames {
                frame.offset = offset;
                offset += u64::from(frame.size);
            }
        }
        scatter(osp, ranges, |id, rows, source| {
            let frame = &self.frames[id as usize];
            if frame.donor == 0 {
                frame.write_at(file, rows, &version.encode(rows)?)
            } else {
                let first = source.ok_or_else(|| invalid("missing OSP interval during replay"))?;
                frame.write_at(file, rows, &osp.reference(first, rows.len()))
            }
        })
    }

    fn finish(
        mut self,
        mut out: BufWriter<File>,
        header: [u8; HEADER as usize],
        ordered: bool,
    ) -> io::Result<()> {
        if !ordered {
            self.frames.sort_unstable_by_key(|f| f.offset);
        }
        let mut digest = Sha256::new().chain_update(header);
        for frame in self.frames {
            let entry = directory_entry(frame.id, frame.last, frame.crc, u32::from(frame.size));
            digest.update(entry);
            out.write_all(&entry)?;
        }
        out.write_all(&digest.finalize())?;
        out.flush()?;
        out.get_ref().sync_all()
    }
}
