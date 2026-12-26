//! Optional IRI first-use order. The external dictionary merge is already
//! ordered by (text, shard, input address, field). Its first assignment is
//! sufficient even after a shard has evicted its local interning hint.
//! Only token order is meaningful. Tokens need not agree across loaders.
use super::{DiskIndex, TermId, ZERO, id_tag};
use std::fs::{File, OpenOptions};
use std::io::{self, BufReader, BufWriter, Read, Seek, Write};
use std::path::Path;

const SOURCE: TermId = TermId(3);
const EPOCH: [TermId; 2] = [TermId(4), TermId(1)];

fn malformed() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid IRI source run")
}

pub(crate) struct Stage {
    spool: BufWriter<File>,
    endpoints: u64,
    pending: Option<(TermId, u64)>,
    local_ids: bool,
    ceiling: u64,
}

impl Stage {
    pub(crate) fn new(dir: &Path, local_ids: bool) -> io::Result<Self> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .open(dir.join("source-runs"))?;
        Ok(Self {
            spool: BufWriter::new(file),
            endpoints: 0,
            pending: None,
            local_ids,
            // Stream keys, including the empty epoch, must be nonzero.
            ceiling: 1,
        })
    }

    /// Consecutive dictionary terms often have consecutive source tokens.
    /// In a run only its right fence and the fence's token are necessary.
    pub(crate) fn record(&mut self, id: TermId, suffix: &[u8]) -> io::Result<()> {
        if id_tag::of(id) != id_tag::IRI {
            return Ok(());
        }
        let (row, &[field]) = suffix.split_first_chunk::<8>().ok_or_else(malformed)? else {
            return Err(malformed());
        };
        let row = u64::from_be_bytes(*row);
        // FREE_ROW is only used for terms inside quoted triples. The
        // builder never publishes a source directory for such datasets.
        if row == u64::MAX {
            return Ok(());
        }
        let token = if self.local_ids {
            row
        } else {
            row.checked_mul(3)
                .and_then(|n| n.checked_add(u64::from(field)))
                .ok_or_else(malformed)?
        };
        self.append(id, token.checked_add(1).ok_or_else(malformed)?)
    }

    pub(crate) fn carry(
        &mut self,
        id: TermId,
        term: &[u8],
        base: &dyn crate::Snapshot,
    ) -> io::Result<()> {
        if id_tag::of(id) != id_tag::IRI {
            return Ok(());
        }
        let term = std::str::from_utf8(term)
            .map_err(|_| malformed())?
            .parse()
            .map_err(|_| malformed())?;
        let mut input = [(base.lookup(&term)?.ok_or_else(malformed)?, 0)];
        base.iri_source_order(&mut input)?.ok_or_else(malformed)?;
        self.append(id, input[0].1)
    }

    fn append(&mut self, id: TermId, token: u64) -> io::Result<()> {
        self.ceiling = self
            .ceiling
            .max(token.checked_add(1).ok_or_else(malformed)?);
        if let Some((last, rank)) = self.pending.replace((id, token))
            && (last.0.checked_add(1) != Some(id.0) || rank.checked_add(1) != Some(token))
        {
            self.push(last, rank)?;
        }
        Ok(())
    }

    fn push(&mut self, id: TermId, rank: u64) -> io::Result<()> {
        self.spool.write_all(&id.0.to_le_bytes())?;
        self.spool.write_all(&rank.to_le_bytes())?;
        self.endpoints += 1;
        Ok(())
    }

    pub(super) fn finish(mut self) -> io::Result<impl Iterator<Item = io::Result<[TermId; 3]>>> {
        if let Some((id, rank)) = self.pending.take() {
            self.push(id, rank)?;
        }
        let mut file = self.spool.into_inner().map_err(|e| e.into_error())?;
        file.rewind()?;
        let mut input = BufReader::new(file);
        let last = [EPOCH[0], EPOCH[1], TermId(self.ceiling)];
        Ok((0..self.endpoints)
            .map(move |_| {
                let mut pair = [0; 16];
                input.read_exact(&mut pair)?;
                let id = u64::from_le_bytes(pair[..8].try_into().unwrap());
                let rank = u64::from_le_bytes(pair[8..].try_into().unwrap());
                Ok([SOURCE, TermId(id), TermId(rank)])
            })
            .chain(std::iter::once(Ok(last))))
    }
}

pub(super) fn lookup(index: &DiskIndex, terms: &mut [(TermId, u64)]) -> io::Result<Option<u64>> {
    let Some(limit) = index.seek_value(&EPOCH, ZERO)? else {
        return Ok(None);
    };
    if !terms.is_sorted_by_key(|t| t.0) {
        return Ok(None);
    }
    let mut cursor = index.cursor();
    let mut end = ZERO;
    let mut rank = 0;
    for (id, slot) in terms {
        if id_tag::of(*id) != id_tag::IRI {
            return Ok(None);
        }
        if *id > end {
            let Some([SOURCE, fence, token]) = cursor.lower_entry([SOURCE, *id, ZERO])? else {
                return Ok(None);
            };
            end = fence;
            rank = token.0;
        }
        *slot = rank.checked_sub(end.0 - id.0).ok_or_else(malformed)?;
    }
    Ok(Some(limit.0))
}

pub(super) fn verify(index: &DiskIndex) -> io::Result<u64> {
    let range = index.range(&[SOURCE])?;
    let Some(limit) = index.seek_value(&EPOCH, ZERO)? else {
        if !range.is_empty() {
            return Err(malformed());
        }
        return Ok(0);
    };
    if index.cursor().count(&EPOCH)? != 1 {
        return Err(malformed());
    }
    if !range.is_empty() {
        let mut previous = None;
        let mut start = range.start;
        let mut rows = std::array::from_fn(|_| Vec::new());
        while start < range.end {
            let end = (start + 4096).min(range.end);
            for col in &mut rows {
                col.clear();
            }
            index.scan_range_into_uncached(start, end, &mut rows)?;
            for (&id, rank) in rows[1].iter().zip(&rows[2]) {
                if rank.0 >= limit.0
                    || id_tag::of(id) != id_tag::IRI
                    || previous.is_some_and(|prev: TermId| prev >= id || rank.0 < id.0 - prev.0)
                {
                    return Err(malformed());
                }
                previous = Some(id);
            }
            start = end;
        }
    }
    Ok(range.end - range.start + 1)
}
