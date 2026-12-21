//! Scratch storage and sorting for the external builder's index permutations.
mod stitch;
use super::bad;
use crate::{
    base_format::{COMPACT_TERMS as PAYLOADS, compact_id, expand_id},
    disk_index::{self, DiskIndex, write_index_seekable},
    fixed_sort::FixedSort,
    model::{Perm, TermId},
};
use std::{
    fs::{File, OpenOptions},
    io::{self, BufReader, BufWriter, Read, Write},
    path::{Path, PathBuf},
};

/// Translated triples are the only replay source for all triple orders.
/// The experiment stores them as sorted SPO runs instead of writing a raw
/// image and subsequently copying it into an independent SPO sort.
pub(super) struct Stager {
    path: PathBuf,
    output: BufWriter<File>,
    runs: Option<stitch::Builder>,
}

impl Stager {
    pub(super) fn new(path: PathBuf, layout: TripleLayout, budget: usize) -> io::Result<Self> {
        let file = OpenOptions::new().write(true).create_new(true).open(&path)?;
        let runs = match std::env::var("TL_BUILD_RUNS").as_deref() {
            Ok(mode @ ("plain" | "packed")) if layout.compact && budget >= 1 << 20 =>
                Some(stitch::Builder::new(budget, mode == "packed")),
            _ => None,
        };
        Ok(Self { path, output: BufWriter::with_capacity(1 << 20, file), runs })
    }

    pub(super) fn finish(mut self, layout: TripleLayout, count: u64) -> io::Result<Source> {
        let tape = self.runs.map(|runs| runs.finish(&mut self.output, count)).transpose()?;
        self.output.flush()?;
        Ok(Source { path: self.path, layout, count, tape })
    }
}

impl Write for Stager {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if let Some(runs) = &mut self.runs {
            let row = bytes.try_into().map_err(|_| bad("incomplete compact triple"))?;
            runs.push(&mut self.output, row)?;
            Ok(bytes.len())
        } else {
            self.output.write(bytes)
        }
    }
    fn flush(&mut self) -> io::Result<()> {
        if let Some(runs) = &mut self.runs { runs.spill(&mut self.output)?; }
        self.output.flush()
    }
}

pub(super) struct Source {
    path: PathBuf,
    layout: TripleLayout,
    count: u64,
    tape: Option<stitch::Tape>,
}
impl Source {
    pub(super) fn build(&self, dir: &Path, name: &str, perm: Perm, budget: usize) -> io::Result<[u8;32]> {
        if let Some(tape) = &self.tape {
            tape.build(&self.path, &dir.join(name), perm, budget)
        } else {
            self.layout.build(dir, &self.path, self.count, name, perm, budget)
        }
    }
    pub(super) fn discard(self) -> io::Result<()> {
        std::fs::remove_file(self.path)
    }
}

/// The base dictionary assigns consecutive ordinals under tags 1 through 4.
/// Three bits retain these tags, leaving 29 for the ordinal. Big-endian order
/// and equality are unchanged. The published store always uses full term IDs.
#[derive(Clone, Copy)]
pub(super) struct TripleLayout {
    compact: bool,
    ordered: u8,
    previous: [u64; 3],
}
impl TripleLayout {
    pub(super) fn for_terms(count: u64) -> Self {
        Self {
            compact: count <= PAYLOADS,
            ordered: crate::ALL_ORDERS,
            previous: [0; 3],
        }
    }
    fn is_ordered(&self, perm: Perm) -> bool {
        self.ordered & (1 << perm as u8) != 0
    }
    /// Track all still-ordered permutations across shard boundaries. Only a
    /// decrease in some column can rule one out. Duplicates preserve order.
    fn observe(&mut self, ids: [u64; 3]) {
        if self.ordered == 0 {
            return;
        }
        let prev = self.previous;
        if ids[0] < prev[0] || ids[1] < prev[1] || ids[2] < prev[2] {
            for perm in Perm::ALL {
                let key = |row: [u64; 3]| perm.order().map(|i| row[i]);
                if self.is_ordered(perm) && key(ids) < key(prev) {
                    self.ordered &= !(1 << perm as u8);
                }
            }
        }
        self.previous = ids;
    }
    pub(super) fn write(&mut self, out: &mut impl Write, ids: [u64; 3]) -> io::Result<()> {
        if self.compact {
            let mut row = [[0; 4]; 3];
            for (id, field) in ids.into_iter().zip(&mut row) {
                *field = compact_id(id).ok_or_else(|| bad("dictionary ID exceeds scratch width"))?.to_be_bytes();
            }
            out.write_all(row.as_flattened())?;
        } else {
            for id in ids {
                out.write_all(&id.to_be_bytes())?
            }
        }
        self.observe(ids);
        Ok(())
    }
    pub(super) fn build(
        self,
        dir: &Path,
        raw: &Path,
        count: u64,
        name: &str,
        perm: Perm,
        run_budget: usize,
    ) -> io::Result<[u8; 32]> {
        if self.compact {
            build_index::<3, 12>(dir, raw, count, name, run_budget, perm.order(), self.is_ordered(perm))
        } else {
            build_index::<3, 24>(dir, raw, count, name, run_budget, perm.order(), self.is_ordered(perm))
        }
    }
}

/// Graph-first orders keep their original full-width scratch layout.
pub(super) fn build_quad(
    dir: &Path,
    raw: &Path,
    count: u64,
    name: &str,
    perm: Perm,
    run_budget: usize,
) -> io::Result<[u8; 32]> {
    let [a, b, c] = perm.order();
    build_index::<4, 32>(dir, raw, count, name, run_budget, [0, a + 1, b + 1, c + 1], false)
}

/// The smallest run that keeps the same number of spills. Preserve room for
/// all 32 × 256 KiB merge readers of FixedSort without raising small budgets.
fn balanced_budget<const W: usize>(count: u64, budget: usize) -> usize {
    const MERGE_SPACE: usize = 32 * 256 * 1024;
    if budget <= MERGE_SPACE {
        return budget;
    }
    let capacity = (budget / W) as u64;
    let runs = count.div_ceil(capacity).max(1);
    // Each balanced run has at most `capacity` rows, even at u64::MAX.
    (count.div_ceil(runs) as usize * W).max(MERGE_SPACE)
}

fn build_index<const N: usize, const W: usize>(
    dir: &Path,
    raw: &Path,
    count: u64,
    name: &str,
    run_budget: usize,
    order: [usize; N],
    ordered: bool,
) -> io::Result<[u8; 32]>
where
    disk_index::Width<N>: disk_index::SupportedWidth<N>,
{
    const { assert!(W == 8 * N || W == 4 * N) };
    let scratch = raw.parent().ok_or_else(|| bad("missing permutation scratch directory"))?;
    let mut input = BufReader::with_capacity(256 * 1024, File::open(raw)?);
    let expected = count.checked_mul(W as u64).ok_or_else(|| bad("permutation size overflow"))?;
    let actual = input.get_ref().metadata()?.len();
    if actual < expected {
        return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "short permutation input"));
    }
    if actual > expected {
        return Err(bad("extra permutation records"));
    }
    let records = (0..count).map(move |_| {
        // Keep the field width constant in the row loop, even if this
        // closure is compiled separately from its consumer.
        let width = W / N;
        let mut row = [0u8; W];
        let mut key = [0u8; W];
        input.read_exact(&mut row)?;
        for (dest, source) in order.into_iter().enumerate() {
            key[dest * width..(dest + 1) * width]
                .copy_from_slice(&row[source * width..(source + 1) * width]);
        }
        Ok(key)
    });
    let path = dir.join(name);
    if ordered {
        return write_index::<N, W>(&path, records);
    }
    let mut sorter = FixedSort::<W>::new(scratch, balanced_budget::<W>(count, run_budget))?;
    for record in records {
        sorter.push(record?)?;
    }
    write_index::<N, W>(&path, sorter.finish_stream()?)
}

/// Both paths deduplicate equal neighbors and enforce strict order in the
/// seekable index encoder, including when scratch data has been damaged.
fn write_index<const N: usize, const W: usize>(
    path: &Path,
    stream: impl Iterator<Item = io::Result<[u8; W]>>,
) -> io::Result<[u8; 32]>
where
    disk_index::Width<N>: disk_index::SupportedWidth<N>,
{
    let rows = UniqueRows::<N, W, _>::new(stream);
    let mut output = BufWriter::with_capacity(
        256 * 1024,
        OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(path)?,
    );
    write_index_seekable(&mut output, rows)?;
    output.flush()?;
    output.get_ref().sync_all()?;
    drop(output);
    Ok(DiskIndex::<N>::open(path)?.identity())
}
/// The distinct rows of a sorted stream of big-endian records, decoded without allocation.
struct UniqueRows<const N: usize, const W: usize, S> {
    stream: S,
    previous: Option<[u8; W]>,
    done: bool,
}
impl<const N: usize, const W: usize, S> UniqueRows<N, W, S> {
    fn new(stream: S) -> Self {
        Self {
            stream,
            previous: None,
            done: false,
        }
    }
}
impl<const N: usize, const W: usize, S: Iterator<Item = io::Result<[u8; W]>>> Iterator for UniqueRows<N, W, S> {
    type Item = io::Result<[TermId; N]>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.done {
            return None;
        }
        loop {
            match self.stream.next() {
                Some(Ok(bytes)) => {
                    if self.previous == Some(bytes) {
                        continue;
                    }
                    let row = std::array::from_fn(|i| {
                        if W == 4 * N {
                            let packed = u32::from_be_bytes(bytes[i * 4..i * 4 + 4].try_into().unwrap());
                            TermId(expand_id(packed))
                        } else {
                            TermId(u64::from_be_bytes(
                                bytes[i * 8..i * 8 + 8].try_into().unwrap(),
                            ))
                        }
                    });
                    self.previous = Some(bytes);
                    return Some(Ok(row));
                }
                None => {
                    self.done = true;
                    return None;
                }
                Some(Err(e)) => {
                    self.done = true;
                    return Some(Err(e));
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn observed_orders_match_lexicographic_comparisons() {
        // Each column can decrease, stay equal or increase independently.
        let prev = [2, 5, 8];
        for s in 1..=3 {
            for p in 4..=6 {
                for o in 7..=9 {
                    let mut layout = TripleLayout::for_terms(9);
                    let next = [s, p, o];
                    for row in [prev, prev, next, next] {
                        layout.write(&mut io::sink(), row).unwrap();
                    }
                    for perm in Perm::ALL {
                        let [a, b, c] = perm.order();
                        let expected = (prev[a], prev[b], prev[c]) <= (next[a], next[b], next[c]);
                        assert_eq!(layout.is_ordered(perm), expected, "{next:?} {perm:?}");
                    }
                }
            }
        }
    }

    #[test]
    fn ordered_and_spilled_indexes_agree_with_duplicates_and_partial_order() {
        let dir = std::env::temp_dir().join(format!("triplelight-direct-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let raw = dir.join("raw");
        let count = 20_000;
        for terms in [PAYLOADS, PAYLOADS + 1] {
            let mut layout = TripleLayout::for_terms(terms);
            let mut data = Vec::new();
            // Objects restart at every subject, so only three orders survive.
            for i in 0..count {
                let ids = [(1 << 60) | (i / 100), 1 << 60, (3 << 60) | (i % 100 / 2)];
                layout.write(&mut data, ids).unwrap();
            }
            fs::write(&raw, &data).unwrap();
            for perm in Perm::ALL {
                assert_eq!(layout.is_ordered(perm), matches!(perm, Perm::Spo | Perm::Sop | Perm::Pso));
                let mut forced = layout;
                forced.ordered = 0;
                let a = layout.build(&dir, &raw, count, "detected", perm, 192 << 10).unwrap();
                let b = forced.build(&dir, &raw, count, "sorted", perm, 192 << 10).unwrap();
                assert_eq!(a, b);
                assert_eq!(fs::read(dir.join("detected")).unwrap(), fs::read(dir.join("sorted")).unwrap());
                fs::remove_file(dir.join("detected")).unwrap();
                fs::remove_file(dir.join("sorted")).unwrap();
            }
            layout.write(&mut data, [1 << 60, 1 << 60, 3 << 60]).unwrap();
            assert_eq!(layout.ordered, 0, "a final inversion must revoke all remaining orders");
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn direct_stream_rejects_truncated_extra_or_reordered_scratch() {
        let dir = std::env::temp_dir().join(format!("triplelight-raw-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let raw = dir.join("raw");
        let mut layout = TripleLayout::for_terms(3);
        let mut data = Vec::new();
        for n in 1..=2 {
            layout.write(&mut data, [n, n, n]).unwrap();
        }
        let build = |count| layout.build(&dir, &raw, count, "spo", Perm::Spo, 192 << 10);
        fs::write(&raw, &data).unwrap();
        assert_eq!(build(3).unwrap_err().kind(), io::ErrorKind::UnexpectedEof);
        assert_eq!(build(1).unwrap_err().kind(), io::ErrorKind::InvalidData);
        data.rotate_left(12);
        fs::write(&raw, data).unwrap();
        assert_eq!(build(2).unwrap_err().kind(), io::ErrorKind::InvalidData);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn balanced_runs_preserve_the_spill_count_without_growing_the_budget() {
        for budget in [192 << 10, 8 << 20, 32 << 20, 128 << 20] {
            let capacity = (budget / 12) as u64;
            for count in [0, 1, capacity, capacity + 1, 3 * capacity - 1, u64::MAX] {
                let bytes = balanced_budget::<12>(count, budget);
                assert!(bytes <= budget);
                let rows = (bytes / 12) as u64;
                assert_eq!(count.div_ceil(capacity), count.div_ceil(rows));
            }
        }
        assert_eq!(balanced_budget::<24>(2 << 20, 32 << 20), 24 << 20);
    }

    #[test]
    fn compact_layout_covers_large_dictionaries_without_truncating_the_tag() {
        use crate::model::id_tag;

        let mut layout = TripleLayout::for_terms(1 << 29);
        assert!(layout.compact);
        assert!(!TripleLayout::for_terms((1 << 29) + 1).compact);
        let mut bytes = Vec::new();
        let ids = [
            (id_tag::IRI << 60) | (1 << 28),
            (id_tag::LITERAL << 60) | ((1 << 29) - 1),
            id_tag::TRIPLE_TERM << 60,
        ];
        layout.write(&mut bytes, ids).unwrap();
        let record: [u8; 12] = bytes.try_into().unwrap();
        let mut rows = UniqueRows::<3, 12, _>::new(std::iter::once(Ok(record)));
        assert_eq!(rows.next().unwrap().unwrap(), ids.map(TermId));
        for id in [id_tag::DELTA << 60, (id_tag::IRI << 60) | (1 << 29)] {
            assert!(layout.write(&mut Vec::new(), [id; 3]).is_err());
        }
    }

    #[test]
    fn compact_and_full_sort_runs_produce_identical_indexes() {
        let dir = std::env::temp_dir().join(format!("triplelight-sort-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let mut narrow = TripleLayout::for_terms(PAYLOADS);
        let mut wide = TripleLayout::for_terms(PAYLOADS + 1);
        assert!(narrow.write(&mut Vec::new(), [PAYLOADS; 3]).is_err());
        let mut compact = Vec::new();
        let mut full = Vec::new();
        // Include all dictionary tags, low/high ordinals and duplicates spanning run boundaries.
        let count = 40_000;
        for i in 0..count {
            let n = i % 19_997;
            let ids = [
                ((1 + n % 2) << 60) | (PAYLOADS - 1 - n),
                (1 << 60) | (n % 7),
                ((1 + n % 4) << 60) | ((n * 1_000_003) % PAYLOADS),
            ];
            narrow.write(&mut compact, ids).unwrap();
            wide.write(&mut full, ids).unwrap();
        }
        assert_eq!(compact.len() as u64, count * 12);
        assert_eq!(full.len() as u64, count * 24);
        let a = dir.join("compact");
        let b = dir.join("full");
        fs::write(&a, compact).unwrap();
        fs::write(&b, full).unwrap();
        // At 192 KiB even the compact records need three runs and a merge round.
        for perm in Perm::ALL {
            let expected = wide
                .build(&dir, &b, count, "wide", perm, 192 << 10)
                .unwrap();
            let actual = narrow
                .build(&dir, &a, count, "narrow", perm, 192 << 10)
                .unwrap();
            assert_eq!(actual, expected, "{perm:?}");
            assert_eq!(
                fs::read(dir.join("narrow")).unwrap(),
                fs::read(dir.join("wide")).unwrap()
            );
            fs::remove_file(dir.join("narrow")).unwrap();
            fs::remove_file(dir.join("wide")).unwrap();
        }
        fs::remove_dir_all(dir).unwrap();
    }
}
