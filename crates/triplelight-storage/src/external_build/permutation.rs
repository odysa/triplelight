//! Scratch storage and sorting for the external builder's index permutations.
use super::bad;
use crate::{
    disk_index::{self, DiskIndex, write_index_seekable},
    fixed_sort::FixedSort,
    model::{Perm, TermId},
};
use std::{
    fs::{File, OpenOptions},
    io::{self, BufReader, BufWriter, Read, Write},
    path::Path,
};

const TAG_BITS: u32 = 3;
const PAYLOAD_BITS: u32 = u32::BITS - TAG_BITS;
const PAYLOADS: u64 = 1 << PAYLOAD_BITS;
const COMPACT_MASK: u64 = (((1 << TAG_BITS) - 1) << 60) | (PAYLOADS - 1);

// Value IDs can use all 60 bits, yet sorted scratch need only preserve
// equality and order. Reserve the largest temporary tag for ranks in the
// sorted set of *distinct* inline IDs. It sorts above every dictionary tag.
// Over budget, abandon the whole table before choosing the row width.
// No rank reaches an index, a dictionary or the WAL.
const RANK: u64 = 7;

pub(super) struct ValueRanks {
    keys: Option<Vec<u64>>,
    max: usize,
}

impl ValueRanks {
    pub(super) fn new(budget: usize) -> Self {
        // Fixed-size cap including the vector's geometric growth.
        let limit = (budget / 16 / size_of::<u64>()).min(1 << 20);
        let max = if limit == 0 { 0 } else { 1 << limit.ilog2() };
        Self { keys: Some(Vec::new()), max }
    }

    pub(super) fn push(&mut self, id: TermId) {
        if let Some(keys) = &mut self.keys {
            if keys.len() == self.max {
                self.keys = None;
            } else {
                keys.push(id.0);
            }
        }
    }

    // Once the budget is crossed no suffix can make the table complete again.
    pub(super) fn finish(&mut self) -> Option<&[u64]> {
        let keys = self.keys.as_deref_mut()?;
        keys.sort_unstable();
        Some(keys)
    }
}

/// The base dictionary assigns consecutive ordinals under tags 1 through 4.
/// Three bits retain these tags, leaving 29 for the ordinal. Big-endian order
/// and equality are unchanged. Only the raw scratch file and sort runs use this layout.
#[derive(Clone, Copy)]
pub(super) struct TripleLayout<'a> {
    values: &'a [u64],
    compact: bool,
    ordered: u8,
    previous: [u64; 3],
}
impl<'a> TripleLayout<'a> {
    pub(super) fn with_ranks(count: u64, ranks: Option<&'a [u64]>) -> Self {
        let mut layout = Self::for_terms(count);
        layout.compact &= ranks.is_some();
        if layout.compact {
            layout.values = ranks.unwrap_or_default();
        }
        layout
    }

    pub(super) fn for_terms(count: u64) -> Self {
        Self {
            values: &[],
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
                let packed = if id >> 60 > 4 {
                    let index = self.values.binary_search(&id).map_err(|_| bad("unknown inline scratch value"))?;
                    ((RANK << PAYLOAD_BITS) as u32) | index as u32
                } else {
                    if id & !COMPACT_MASK != 0 {
                        return Err(bad("dictionary ID exceeds scratch width"));
                    }
                    ((id >> 60) << PAYLOAD_BITS) as u32 | (id as u32)
                };
                *field = packed.to_be_bytes();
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
            build_index::<3, 12>(dir, raw, count, name, run_budget, perm.order(), self.is_ordered(perm), self.values)
        } else {
            build_index::<3, 24>(dir, raw, count, name, run_budget, perm.order(), self.is_ordered(perm), self.values)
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
    build_index::<4, 32>(dir, raw, count, name, run_budget, [0, a + 1, b + 1, c + 1], false, &[])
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
    values: &[u64],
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
        return write_index::<N, W>(&path, records, values);
    }
    let mut sorter = FixedSort::<W>::new(scratch, balanced_budget::<W>(count, run_budget))?;
    for record in records {
        sorter.push(record?)?;
    }
    write_index::<N, W>(&path, sorter.finish_stream()?, values)
}

/// Both paths deduplicate equal neighbors and enforce strict order in the
/// seekable index encoder, including when scratch data has been damaged.
fn write_index<const N: usize, const W: usize>(
    path: &Path,
    stream: impl Iterator<Item = io::Result<[u8; W]>>,
    values: &[u64],
) -> io::Result<[u8; 32]>
where
    disk_index::Width<N>: disk_index::SupportedWidth<N>,
{
    let rows = UniqueRows::<N, W, _>::new(stream).map(|row| {
        let mut row = row?;
        if W == 4 * N && !values.is_empty() {
            for id in &mut row {
                if id.0 >> 60 == RANK {
                    let rank = (id.0 & (PAYLOADS - 1)) as usize;
                    id.0 = *values.get(rank).ok_or_else(|| bad("invalid scratch value rank"))?;
                }
            }
        }
        Ok(row)
    });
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
                            let packed =
                                u32::from_be_bytes(bytes[i * 4..i * 4 + 4].try_into().unwrap())
                                    as u64;
                            TermId(((packed >> PAYLOAD_BITS) << 60) | (packed & (PAYLOADS - 1)))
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
    fn ranked_inline_and_full_sort_runs_produce_identical_indexes() {
        use triplelight_core::value_id::try_encode_canonical;
        use triplelight_rdf::{LiteralRef, vocab::xsd};
        let keys = [
            ("9999-12-31T23:59:59.999999", xsd::DATE_TIME),
            ("0", xsd::INTEGER), ("0.0", xsd::DECIMAL),
            ("-1.0E19", xsd::DOUBLE), ("false", xsd::BOOLEAN),
            ("-0999-12-31", xsd::DATE), ("576460752303423487", xsd::INTEGER),
            ("-576460752303423488", xsd::INTEGER),
        ].map(|(v,d)|try_encode_canonical(LiteralRef::new_typed_literal(v,d)).unwrap());
        let mut exact = ValueRanks::new(1024);
        let mut overflow = ValueRanks::new(1023);
        for id in keys {
            exact.push(id);
            overflow.push(id);
        }
        let narrow = TripleLayout::with_ranks(4096, exact.finish());
        let wide = TripleLayout::with_ranks(4096, overflow.finish());
        assert!(narrow.compact && !wide.compact);
        let mut absent = narrow;
        assert!(absent.write(&mut Vec::new(), [(8 << 60) + 1; 3]).is_err());
        compare_layouts("ranked", narrow, wide, &keys);
    }

    #[test]
    fn compact_and_full_sort_runs_produce_identical_indexes() {
        compare_layouts("ordinary", TripleLayout::for_terms(PAYLOADS),
            TripleLayout::for_terms(PAYLOADS + 1), &[]);
    }

    fn compare_layouts(name: &str, mut narrow: TripleLayout<'_>, mut wide: TripleLayout<'_>, keys: &[TermId]) {
        let dir = std::env::temp_dir().join(format!("triplelight-sort-{name}-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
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
                if !keys.is_empty() && n % 5 != 0 {
                    keys[n as usize % keys.len()].0
                } else {
                    ((1 + n % 4) << 60) | ((n * 1_000_003) % PAYLOADS)
                },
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
