//! Construction and access to a dictionary-external family of production files.
use crate::{
    contract::Triple,
    derived_order::{self, KeptOrders, SeekMemo},
    disk_index::{self, DiskIndex},
    fixed_sort::FixedSort,
    image::{self, FILES, invalid},
    model::{Perm, TermId, TripleBatch},
    storage::{self, Dictionary, Snapshot},
};
use std::{
    fs::File,
    io::{self, BufWriter, Write},
    ops::Range,
    path::{Path, PathBuf},
};
use triplelight_rdf::{Term, TermRef};

const SORT_BYTES: usize = 64 << 20;

/// The storage codec reserves zero. Shift only the dense prefix of the ID
/// universe through its first unused ID. Even a set containing both endpoints
/// needs only this single fence. Ordinary TripleLight dumps have hole = 0.
pub(crate) fn hole(rows: &[Triple]) -> u64 {
    if !rows.as_flattened().contains(&0) {
        return 0;
    }
    let mut bits = vec![0u64; rows.as_flattened().len() / 64 + 1];
    for &id in rows.as_flattened() {
        if let Ok(i) = usize::try_from(id / 64)
            && let Some(word) = bits.get_mut(i)
        {
            *word |= 1u64 << (id % 64);
        }
    }
    let i = bits.iter().position(|word| *word != u64::MAX).unwrap();
    (i as u64) * 64 + u64::from(bits[i].trailing_ones())
}

pub(crate) fn encode(id: u64, hole: u64) -> TermId {
    TermId(id + u64::from(id < hole))
}

pub(crate) fn build(root: &Path, mode: u8, rows: &[Triple], hole: u64) -> io::Result<()> {
    if rows.windows(2).any(|p| p[0] > p[1]) {
        return Err(invalid("input must be sorted SPO"));
    }
    let distinct = || {
        rows.iter()
            .enumerate()
            .filter(|&(i, row)| i == 0 || &rows[i - 1] != row)
            .map(|(_, row)| row.map(|id| encode(id, hole)))
    };
    let n = distinct().count() as u64;
    // Build POS last. Its checked OSP projection requires both PSO and OSP.
    for rank in [0, 1, 2, 4, 5, 3] {
        if !image::kept(mode, rank) {
            continue;
        }
        if rank == 3 && mode == b'C' && disk_index::transpose_pos(root, true, SORT_BYTES)?.is_some()
        {
            continue;
        }
        let mut file = BufWriter::new(File::create_new(root.join(FILES[rank]))?);
        if rank == 0 {
            disk_index::write_index_stream(&mut file, n, distinct().map(Ok))?;
        } else {
            let order = Perm::ALL[rank].order();
            let mut sort =
                FixedSort::<24>::new(root, SORT_BYTES.min((rows.len() * 24).max(1 << 20)))?;
            for row in distinct() {
                let mut key = [0u8; 24];
                for (field, i) in key.as_chunks_mut::<8>().0.iter_mut().zip(order) {
                    field.copy_from_slice(&row[i].0.to_be_bytes());
                }
                sort.push(key)?;
            }
            let keys = sort.finish_stream()?.map(|item| {
                item.map(|key| {
                    std::array::from_fn(|i| {
                        let at = i * 8;
                        TermId(u64::from_be_bytes(key[at..at + 8].try_into().unwrap()))
                    })
                })
            });
            disk_index::write_index_stream::<3>(&mut file, n, keys)?;
        }
        file.flush()?;
    }
    Ok(())
}

pub(crate) struct Orders {
    indexes: [Option<DiskIndex>; 6],
    memo: SeekMemo,
    root: PathBuf,
}
type Batches<'a> = Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a>;

impl Orders {
    pub(crate) fn open(root: &Path, mode: u8) -> io::Result<Self> {
        let mut indexes = std::array::from_fn(|_| None);
        // Match the native allocation including the reserved dictionary and
        // PSO column shares. No query gets extra space in an ID-only run.
        let shares = if mode == b'B' { 9 } else { 7 };
        for (i, slot) in indexes.iter_mut().enumerate() {
            if image::kept(mode, i) {
                *slot = Some(DiskIndex::open_with_share(
                    root.join(FILES[i]),
                    shares + usize::from(i == Perm::Pso as usize),
                )?);
            }
        }
        Ok(Self {
            indexes,
            memo: SeekMemo::default(),
            root: root.into(),
        })
    }

    fn index(&self, p: Perm) -> &DiskIndex {
        self.indexes[p as usize].as_ref().unwrap()
    }

    fn positions(index: &DiskIndex, span: io::Result<Range<u64>>) -> Batches<'_> {
        let mut span = match span {
            Ok(span) => span,
            Err(err) => return Box::new(std::iter::once(Err(err))),
        };
        Box::new(std::iter::from_fn(move || {
            if span.is_empty() {
                return None;
            }
            let next = span.start.saturating_add(4096).min(span.end);
            let mut batch = TripleBatch::default();
            let result = index.scan_range_into(span.start, next, &mut batch.cols);
            span.start = if result.is_ok() { next } else { span.end };
            Some(result.map(|()| batch))
        }))
    }
}

impl KeptOrders for Orders {
    fn has(&self, p: Perm) -> bool {
        self.indexes[p as usize].is_some()
    }
    fn scratch_dir(&self) -> &Path {
        &self.root
    }
    fn seek_memo(&self) -> &SeekMemo {
        &self.memo
    }
    fn scan_kept<'a>(&'a self, p: Perm, prefix: &[TermId]) -> Batches<'a> {
        let index = self.index(p);
        Self::positions(index, index.range(prefix))
    }
    fn count_kept(&self, p: Perm, prefix: &[TermId]) -> io::Result<u64> {
        let r = self.index(p).range(prefix)?;
        Ok(r.end - r.start)
    }
    fn seek_kept(&self, p: Perm, prefix: &[TermId], lo: TermId) -> io::Result<Option<TermId>> {
        self.index(p).seek_value(prefix, lo)
    }
}

impl Dictionary for Orders {
    fn lookup(&self, _: &Term) -> io::Result<Option<TermId>> {
        Err(io::ErrorKind::Unsupported.into())
    }
    fn resolve(&self, _: TermId) -> io::Result<Term> {
        Err(io::ErrorKind::Unsupported.into())
    }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> io::Result<()> {
        Err(io::ErrorKind::Unsupported.into())
    }
}

impl Snapshot for Orders {
    fn scan<'a>(&'a self, p: Perm, prefix: &[TermId]) -> Batches<'a> {
        derived_order::scan(self, p, prefix)
    }
    fn scan_from<'a>(&'a self, p: Perm, prefix: &[TermId], lo: TermId) -> Batches<'a> {
        if !self.has(p) {
            return storage::scan_from_by_scan(self, p, prefix, lo);
        }
        if prefix.len() == 3 {
            return self.scan(p, prefix);
        }
        let mut start = prefix.to_vec();
        start.push(lo);
        let index = self.index(p);
        let span = index
            .range(&start)
            .and_then(|first| index.range(prefix).map(|r| first.start.max(r.start)..r.end));
        Self::positions(index, span)
    }
    fn count(&self, p: Perm, prefix: &[TermId]) -> io::Result<u64> {
        derived_order::count(self, p, prefix)
    }
    fn seek(&self, p: Perm, prefix: &[TermId], lo: TermId) -> io::Result<Option<TermId>> {
        derived_order::seek(self, p, prefix, lo)
    }
    fn frame_probe(
        &self,
        perm: Perm,
        access: storage::FrameAccess,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Box<dyn storage::Probe + '_> {
        if self.has(perm) {
            disk_index::frame_probe(self.index(perm), access, reserve)
        } else {
            self.probe(perm)
        }
    }

    fn intersect_tails(
        &self,
        lists: &[(Perm, [TermId; 2])],
        check: &dyn Fn(),
        emit: Option<&mut dyn FnMut(TermId)>,
    ) -> io::Result<Option<u64>> {
        let inputs = lists.iter().map(|&(p, key)| {
            if self.has(p) {
                (self.index(p), key)
            } else {
                (self.index(derived_order::route(p).0), [key[1], key[0]])
            }
        });
        if !self.index(Perm::Pso).allows_packed_tails(inputs.clone()) {
            return Ok(None);
        }
        disk_index::intersect_tails(&self.indexes, inputs, check, emit)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        Production,
        contract::{Index, Work},
    };

    #[test]
    fn derived_order_spill_releases_scratch_after_early_stop() {
        let scratch = image::Scratch::new().unwrap();
        let rows: Vec<_> = (0..512).map(|i| [0, i, 511 - i]).collect();
        let index = Production::build(&rows);
        derived_order::spill_on_this_thread(Some(4), Some(scratch.root().to_owned()));
        assert_eq!(
            derived_order::spill_dir_for_test(Path::new("base")),
            scratch.root()
        );
        let mut calls = 0;
        index.visit([0, 2, 1], &[0], 0, None, &mut Work::default(), &mut |row| {
            assert_eq!(row, [0, 511, 0]);
            calls += 1;
            false
        });
        derived_order::spill_on_this_thread(None, None);
        assert_eq!(calls, 1);
        assert_eq!(scratch.root().read_dir().unwrap().count(), 0);
    }
}
