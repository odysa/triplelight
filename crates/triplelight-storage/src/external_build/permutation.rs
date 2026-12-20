//! Scratch storage and sorting for the external builder's index permutations.
use super::bad;
use crate::{
    disk_index::{self, DiskIndex, write_index_seekable},
    fixed_sort::{FixedSort, FixedStream},
    model::{Perm, TermId},
};
use std::{
    fs::{File, OpenOptions},
    io::{self, BufReader, BufWriter, Read, Write},
    path::Path,
};

const PAYLOADS: u64 = 1 << 28;

/// The dictionary assigns consecutive ordinals, tagged in the high four bits. If all
/// ordinals fit in 28 bits, remove the 32 intervening zero bits. Big-endian order
/// and equality are unchanged. Only the raw scratch file and sort runs use this layout.
#[derive(Clone, Copy)]
pub(super) struct TripleLayout {
    compact: bool,
}
impl TripleLayout {
    pub(super) fn for_terms(count: u64) -> Self {
        Self {
            compact: count <= PAYLOADS,
        }
    }
    pub(super) fn write(self, out: &mut impl Write, ids: [u64; 3]) -> io::Result<()> {
        if self.compact {
            let mut row = [[0; 4]; 3];
            for (id, field) in ids.into_iter().zip(&mut row) {
                if id & ((1 << 60) - 1) >= PAYLOADS {
                    return Err(bad("dictionary ordinal exceeds scratch width"));
                }
                let packed = ((id >> 60) << 28) as u32 | (id as u32);
                *field = packed.to_be_bytes();
            }
            out.write_all(row.as_flattened())
        } else {
            for id in ids {
                out.write_all(&id.to_be_bytes())?
            }
            Ok(())
        }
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
            build_index::<3, 12>(dir, raw, count, name, run_budget, perm.order())
        } else {
            build_index::<3, 24>(dir, raw, count, name, run_budget, perm.order())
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
    build_index::<4, 32>(dir, raw, count, name, run_budget, [0, a + 1, b + 1, c + 1])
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
) -> io::Result<[u8; 32]>
where
    disk_index::Width<N>: disk_index::SupportedWidth<N>,
{
    const { assert!(W == 8 * N || W == 4 * N) };
    let width = W / N;
    let scratch = raw.parent().ok_or_else(|| bad("missing permutation scratch directory"))?;
    let mut sorter = FixedSort::<W>::new(scratch, balanced_budget::<W>(count, run_budget))?;
    let mut input = BufReader::with_capacity(256 * 1024, File::open(raw)?);
    let mut row = [0u8; W];
    let mut key = [0u8; W];
    for _ in 0..count {
        input.read_exact(&mut row)?;
        for (dest, source) in order.into_iter().enumerate() {
            key[dest * width..(dest + 1) * width]
                .copy_from_slice(&row[source * width..(source + 1) * width]);
        }
        sorter.push(key)?;
    }
    drop(input);
    let rows = UniqueRows::<N, W>::new(sorter.finish_stream()?);
    let path = dir.join(name);
    let mut output = BufWriter::with_capacity(
        256 * 1024,
        OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)?,
    );
    write_index_seekable(&mut output, rows)?;
    output.flush()?;
    output.get_ref().sync_all()?;
    drop(output);
    Ok(DiskIndex::<N>::open(path)?.identity())
}
/// The distinct rows of a sorted `FixedStream<W>` of big-endian records, decoded without allocation.
struct UniqueRows<const N: usize, const W: usize> {
    stream: FixedStream<W>,
    previous: Option<[u8; W]>,
    done: bool,
}
impl<const N: usize, const W: usize> UniqueRows<N, W> {
    fn new(stream: FixedStream<W>) -> Self {
        Self {
            stream,
            previous: None,
            done: false,
        }
    }
}
impl<const N: usize, const W: usize> Iterator for UniqueRows<N, W> {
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
                            TermId(((packed >> 28) << 60) | (packed & (PAYLOADS - 1)))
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
    fn compact_and_full_sort_runs_produce_identical_indexes() {
        let dir = std::env::temp_dir().join(format!("triplelight-sort-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let narrow = TripleLayout::for_terms(PAYLOADS);
        let wide = TripleLayout::for_terms(PAYLOADS + 1);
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
