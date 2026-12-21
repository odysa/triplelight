//! External sort of fixed-width byte records (task #90), for the disk build's order sorts and its term-ID mapping.
//!
//! The same contract as `ExternalSort` for records of exactly `W` bytes: the output is the records in lexicographic
//! byte order, duplicates kept. Runs hold raw records with no length prefix, a run fills with `memory / W` records (no
//! per-record allocation or header), and the in-run sort compares 8-byte big-endian chunks, which is byte order. The
//! merge is a heap over at most `FAN_IN` runs, as in `ExternalSort`.
use rayon::prelude::*;
use std::{
    cmp::{Ordering, Reverse},
    collections::BinaryHeap,
    fs::{self, File, OpenOptions},
    io::{self, BufReader, BufWriter, Read, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering as AtomicOrdering},
};
const FAN_IN: usize = 32;
const BUF: usize = 64 * 1024;
const STREAM_BUF: usize = 256 * 1024;
const RADIX_FALLBACK: usize = 64;
const PARALLEL_RADIX_MIN: usize = 100_000;
static NONCE: AtomicU64 = AtomicU64::new(0);

/// Lexicographic byte order of two records, compared eight bytes at a time.
fn compare<const W: usize>(a: &[u8; W], b: &[u8; W]) -> Ordering {
    let mut i = 0;
    while i + 8 <= W {
        let x = u64::from_be_bytes(a[i..i + 8].try_into().unwrap());
        let y = u64::from_be_bytes(b[i..i + 8].try_into().unwrap());
        if x != y { return x.cmp(&y) }
        i += 8;
    }
    a[i..].cmp(&b[i..])
}

/// In-place American Flag partition of `slice` by byte `depth`, given its exact 256-bucket `counts`.
fn partition_american_flag<const W: usize>(slice: &mut [[u8; W]], depth: usize, counts: &[usize; 256]) {
    let mut starts = [0usize; 256];
    let mut sum = 0usize;
    for b in 0..256 {
        starts[b] = sum;
        sum += counts[b];
    }
    let mut ends = [0usize; 256];
    for b in 0..256 {
        ends[b] = starts[b] + counts[b];
    }
    let mut next = starts;
    for b in 0..256 {
        while next[b] < ends[b] {
            let target = slice[next[b]][depth] as usize;
            if target == b {
                next[b] += 1;
            } else {
                let dst = next[target];
                slice.swap(next[b], dst);
                next[target] = dst + 1;
            }
        }
    }
}

/// Adaptive MSB radix sort (American Flag sort): skips byte positions where all records share one byte value
/// without moving any data, and falls back to comparison sort for small slices.
fn radix_sort<const W: usize>(slice: &mut [[u8; W]], mut depth: usize) {
    loop {
        if depth >= W {
            return;
        }
        if slice.len() <= RADIX_FALLBACK {
            slice.sort_unstable_by(compare::<W>);
            return;
        }
        let mut counts = [0usize; 256];
        for r in slice.iter() {
            counts[r[depth] as usize] += 1;
        }
        if counts[slice[0][depth] as usize] == slice.len() {
            depth += 1;
            continue;
        }
        partition_american_flag(slice, depth, &counts);
        let mut rest = slice;
        for len in counts {
            let (head, tail) = rest.split_at_mut(len);
            rest = tail;
            if head.len() > 1 {
                radix_sort(head, depth + 1);
            }
        }
        return;
    }
}

/// Sort one in-memory run, sharing the fixed-width external sort's byte order.
pub(super) fn sort_run<const W: usize>(records: &mut [[u8; W]]) {
    radix_sort_parallel(records, 0);
}

/// Repair a translated run without starting more workers. A nondecreasing
/// first column makes each equal-prefix group independently sortable.
pub(super) fn sort_grouped<const W: usize, const PREFIX: usize>(records: &mut [[u8; W]]) {
    const { assert!(PREFIX > 0 && PREFIX <= W) }
    if records.is_sorted() { return; }
    if records.is_sorted_by(|a, b| a[..PREFIX] <= b[..PREFIX]) {
        for group in records.chunk_by_mut(|a, b| a[..PREFIX] == b[..PREFIX]) {
            if !group.is_sorted() { radix_sort(group, PREFIX); }
        }
    } else {
        radix_sort(records, 0);
    }
}

/// Parallel adaptive MSB radix sort: partitions the first non-uniform byte in place and sorts buckets in parallel
/// with rayon whenever the slice has at least `PARALLEL_RADIX_MIN` records.
fn radix_sort_parallel<const W: usize>(slice: &mut [[u8; W]], mut depth: usize) {
    loop {
        if depth >= W {
            return;
        }
        if slice.len() < PARALLEL_RADIX_MIN {
            radix_sort(slice, depth);
            return;
        }
        let mut counts = [0usize; 256];
        for r in slice.iter() {
            counts[r[depth] as usize] += 1;
        }
        if counts[slice[0][depth] as usize] == slice.len() {
            depth += 1;
            continue;
        }
        partition_american_flag(slice, depth, &counts);
        let mut rest = slice;
        let mut buckets: Vec<&mut [[u8; W]]> = Vec::new();
        for len in counts {
            let (head, tail) = rest.split_at_mut(len);
            rest = tail;
            if head.len() > 1 {
                buckets.push(head);
            }
        }
        buckets.into_par_iter().for_each(|sub| radix_sort_parallel(sub, depth + 1));
        return;
    }
}

/// Reads one record. `Ok(false)` at a clean end of input; a partial record is an error.
pub(super) fn read_fixed<const W: usize>(input: &mut impl Read, record: &mut [u8; W]) -> io::Result<bool> {
    let mut filled = 0;
    while filled < W {
        match input.read(&mut record[filled..]) {
            Ok(0) if filled == 0 => return Ok(false),
            Ok(0) => return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "truncated sort record")),
            Ok(n) => filled += n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(true)
}

struct ScratchDir(PathBuf);
impl Drop for ScratchDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

enum StreamKind<const W: usize> {
    Memory(std::vec::IntoIter<[u8; W]>),
    Merge {
        readers: Vec<BufReader<File>>,
        heap: BinaryHeap<Reverse<([u8; W], usize)>>,
        _scratch: ScratchDir,
    },
}

/// Streaming sorted output of a `FixedSort`: either an in-memory iterator (zero scratch disk I/O when everything fit
/// in one run) or a k-way merge iterator holding the scratch directory guard until dropped.
pub(super) struct FixedStream<const W: usize>(StreamKind<W>);

impl<const W: usize> Iterator for FixedStream<W> {
    type Item = io::Result<[u8; W]>;
    fn next(&mut self) -> Option<Self::Item> {
        match &mut self.0 {
            StreamKind::Memory(iter) => iter.next().map(Ok),
            StreamKind::Merge { readers, heap, .. } => {
                let Reverse((head, i)) = heap.pop()?;
                let mut next = [0u8; W];
                match read_fixed(&mut readers[i], &mut next) {
                    Ok(true) => {
                        heap.push(Reverse((next, i)));
                        Some(Ok(head))
                    }
                    Ok(false) => Some(Ok(head)),
                    Err(e) => {
                        heap.clear();
                        Some(Err(e))
                    }
                }
            }
        }
    }
}

pub(super) struct FixedSort<const W: usize> {
    dir: ScratchDir,
    pending: Vec<[u8; W]>,
    /// Records per run: the memory budget divided by the record width.
    capacity: usize,
    memory_bytes: usize,
    fan_in: usize,
    parallel: bool,
    next: u64,
    runs: Vec<PathBuf>,
}
impl<const W: usize> FixedSort<W> {
    /// `memory_bytes` bounds a run's records and the merge's read buffers (allocator overhead is additional). Scratch
    /// is a private directory under `parent`, removed on drop.
    pub(super) fn new(parent: &Path, memory_bytes: usize) -> io::Result<Self> {
        let capacity = memory_bytes / W;
        let fan_in = (memory_bytes / (BUF + W)).min(FAN_IN);
        if W == 0 || capacity == 0 || fan_in < 2 {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "sort budget too small"));
        }
        let dir = loop {
            let n = NONCE.fetch_add(1, AtomicOrdering::Relaxed);
            let d = parent.join(format!(".rdf-fixed-sort-{}-{n}", std::process::id()));
            match fs::create_dir(&d) {
                Ok(()) => break ScratchDir(d),
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(e),
            }
        };
        Ok(Self { dir, pending: Vec::new(), capacity, memory_bytes, fan_in, parallel: false, next: 0, runs: Vec::new() })
    }
    /// Enables rayon-parallel top-level bucket sorting when a run has at least `PARALLEL_RADIX_MIN` records.
    pub(super) fn sort_parallel(&mut self) {
        self.parallel = true;
    }
    fn path(&mut self) -> PathBuf {
        let n = self.next;
        self.next += 1;
        self.dir.0.join(format!("run-{n}"))
    }
    pub(super) fn push(&mut self, record: [u8; W]) -> io::Result<()> {
        if self.pending.len() == self.capacity { self.flush()? }
        if self.pending.capacity() == 0 { self.pending.reserve_exact(self.capacity) }
        self.pending.push(record);
        Ok(())
    }
    fn sort_pending(&mut self) {
        if self.parallel {
            sort_run(&mut self.pending);
        } else {
            radix_sort(&mut self.pending, 0);
        }
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.pending.is_empty() { return Ok(()) }
        self.sort_pending();
        let path = self.path();
        let mut out = BufWriter::with_capacity(BUF, OpenOptions::new().write(true).create_new(true).open(&path)?);
        for record in &self.pending { out.write_all(record)? }
        out.flush()?;
        drop(out);
        self.pending.clear();
        self.runs.push(path);
        Ok(())
    }
    fn merge_down(&mut self, target_runs: usize) -> io::Result<()> {
        while self.runs.len() > target_runs {
            let old = std::mem::take(&mut self.runs);
            let mut next = Vec::new();
            for group in old.chunks(self.fan_in) {
                let path = self.path();
                if let [only] = group {
                    fs::rename(only, &path)?;
                } else {
                    merge::<W>(group, &path)?;
                    // Free this group's inputs now, so a round never holds both all its inputs and all its outputs.
                    for input in group { fs::remove_file(input)? }
                }
                next.push(path);
            }
            self.runs = next;
        }
        Ok(())
    }
    /// Sorts everything pushed and returns a private scratch file of the records in order, valid until this sorter is
    /// dropped.
    pub(super) fn finish(&mut self) -> io::Result<PathBuf> {
        self.flush()?;
        if self.runs.is_empty() {
            let path = self.path();
            File::create(&path)?;
            self.runs.push(path);
        }
        self.merge_down(1)?;
        Ok(self.runs[0].clone())
    }
    /// Sorts everything pushed and returns a streaming iterator of records in order. When all records fit in a single
    /// run, yields directly from memory with zero scratch disk writes/reads; otherwise streams a k-way merge of at
    /// most `fan_in` runs while holding the scratch directory until the stream is dropped.
    pub(super) fn finish_stream(mut self) -> io::Result<FixedStream<W>> {
        if self.runs.is_empty() {
            self.sort_pending();
            return Ok(FixedStream(StreamKind::Memory(self.pending.into_iter())));
        }
        self.flush()?;
        self.merge_down(self.fan_in)?;
        let buf = STREAM_BUF.min(self.memory_bytes / self.runs.len().max(1)).max(W);
        let mut readers = self
            .runs
            .iter()
            .map(|p| File::open(p).map(|f| BufReader::with_capacity(buf, f)))
            .collect::<io::Result<Vec<_>>>()?;
        let mut heap = BinaryHeap::with_capacity(readers.len());
        let mut record = [0u8; W];
        for (i, r) in readers.iter_mut().enumerate() {
            if read_fixed(r, &mut record)? {
                heap.push(Reverse((record, i)));
            }
        }
        Ok(FixedStream(StreamKind::Merge { readers, heap, _scratch: self.dir }))
    }
}
fn merge<const W: usize>(paths: &[PathBuf], dest: &Path) -> io::Result<()> {
    let mut readers = paths
        .iter()
        .map(|p| File::open(p).map(|f| BufReader::with_capacity(BUF, f)))
        .collect::<io::Result<Vec<_>>>()?;
    // `[u8; W]` orders lexicographically, the same order as `compare`.
    let mut heap = BinaryHeap::with_capacity(readers.len());
    let mut record = [0u8; W];
    for (i, r) in readers.iter_mut().enumerate() {
        if read_fixed(r, &mut record)? { heap.push(Reverse((record, i))) }
    }
    let mut out = BufWriter::with_capacity(BUF, OpenOptions::new().write(true).create_new(true).open(dest)?);
    while let Some(Reverse((head, i))) = heap.pop() {
        out.write_all(&head)?;
        if read_fixed(&mut readers[i], &mut record)? { heap.push(Reverse((record, i))) }
    }
    out.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::external_sort::{ExternalSort, read_record};

    /// `run` records per run (to force many runs and merge rounds in a small test), at a 1 MiB budget otherwise.
    fn sorted_by_fixed<const W: usize>(records: &[[u8; W]], run: Option<usize>) -> Vec<[u8; W]> {
        let mut sort = FixedSort::<W>::new(&std::env::temp_dir(), 1 << 20).unwrap();
        if let Some(run) = run { sort.capacity = run }
        for r in records { sort.push(*r).unwrap() }
        let path = sort.finish().unwrap();
        let mut input = BufReader::new(File::open(path).unwrap());
        let (mut out, mut r) = (Vec::new(), [0u8; W]);
        while read_fixed(&mut input, &mut r).unwrap() { out.push(r) }
        let dir = sort.dir.0.clone();
        drop(sort);
        assert!(!dir.exists(), "scratch is removed on drop");
        out
    }
    fn sorted_by_stream<const W: usize>(records: &[[u8; W]], run: Option<usize>, parallel: bool) -> Vec<[u8; W]> {
        let mut sort = FixedSort::<W>::new(&std::env::temp_dir(), 1 << 20).unwrap();
        if let Some(run) = run { sort.capacity = run }
        if parallel { sort.sort_parallel() }
        let dir = sort.dir.0.clone();
        for r in records { sort.push(*r).unwrap() }
        let single_run = sort.runs.is_empty();
        let stream = sort.finish_stream().unwrap();
        if single_run {
            assert!(!dir.exists(), "zero-spill single-run path removes scratch immediately");
        } else {
            assert!(dir.exists(), "multi-run stream keeps scratch alive until dropped");
        }
        let out: Vec<_> = stream.collect::<io::Result<_>>().unwrap();
        assert!(!dir.exists(), "scratch is removed once stream is dropped");
        out
    }
    fn sorted_by_external<const W: usize>(records: &[[u8; W]]) -> Vec<[u8; W]> {
        let mut sort = ExternalSort::new(&std::env::temp_dir(), 1 << 20, W).unwrap();
        for r in records { sort.push(r.to_vec()).unwrap() }
        let path = sort.finish().unwrap();
        let mut input = BufReader::new(File::open(path).unwrap());
        let mut out = Vec::new();
        while let Some(r) = read_record(&mut input, W).unwrap() { out.push(r.try_into().unwrap()) }
        out
    }
    fn records<const W: usize>(n: usize, seed: u64, distinct: u64) -> Vec<[u8; W]> {
        let mut x = seed | 1;
        (0..n).map(|_| {
            let mut r = [0u8; W];
            for chunk in r.chunks_mut(8) {
                x ^= x << 13; x ^= x >> 7; x ^= x << 17;
                let v = (x % distinct).to_be_bytes();
                chunk.copy_from_slice(&v[8 - chunk.len()..]);
            }
            r
        }).collect()
    }

    /// The fixed-width sorter returns exactly what the byte-record sorter does: random, duplicate-heavy and
    /// constant inputs, an empty input, a width that is not a multiple of eight (the 17-byte mapping), and budgets
    /// small enough to force many runs and more than one merge round (32-way fan-in).
    #[test]
    fn matches_the_byte_record_sorter() {
        for (n, distinct) in [(0, 1), (1, 1), (5_000, u64::MAX), (5_000, 7), (5_000, 1)] {
            let rows = records::<24>(n, 0x9e37_79b9_7f4a_7c15 ^ n as u64, distinct);
            let expect = sorted_by_external(&rows);
            for run in [None, Some(1), Some(50), Some(4_999)] {
                assert_eq!(sorted_by_fixed(&rows, run), expect, "n={n} distinct={distinct} run={run:?}");
            }
            let wide = records::<17>(n, 0x2545_f491_4f6c_dd1d ^ n as u64, distinct);
            assert_eq!(sorted_by_fixed(&wide, Some(40)), sorted_by_external(&wide), "17-byte n={n}");
        }
        // 5,000 runs of 8 against the 15-way fan-in of a 1 MiB budget: four merge rounds, some with a lone run renamed.
        let rows = records::<24>(40_000, 7, u64::MAX);
        assert_eq!(sorted_by_fixed(&rows, Some(8)), sorted_by_external(&rows));
    }
    #[test]
    fn rejects_a_budget_too_small_and_a_truncated_record() {
        assert!(FixedSort::<24>::new(&std::env::temp_dir(), 1024).is_err());
        let mut short: &[u8] = &[1, 2, 3];
        assert!(read_fixed::<24>(&mut short, &mut [0; 24]).is_err());
        let mut empty: &[u8] = &[];
        assert!(!read_fixed::<24>(&mut empty, &mut [0; 24]).unwrap());
    }

    #[test]
    fn finish_stream_matches_finish_across_zero_spill_and_multi_run() {
        for (n, distinct) in [(0, 1), (1, 1), (5_000, u64::MAX), (5_000, 7), (5_000, 1), (5_000, 200)] {
            let rows = records::<24>(n, 0x1234_5678_9abc_def1 ^ n as u64, distinct);
            let expect = sorted_by_fixed(&rows, None);
            for run in [None, Some(1), Some(50), Some(4_999)] {
                assert_eq!(sorted_by_stream(&rows, run, false), expect, "stream n={n} distinct={distinct} run={run:?}");
            }
        }
        // Multi-round merge via finish_stream (more than fan_in runs).
        let rows = records::<24>(10_000, 42, u64::MAX);
        assert_eq!(sorted_by_stream(&rows, Some(20), false), sorted_by_fixed(&rows, Some(20)));
    }

    #[test]
    fn parallel_radix_sort_handles_large_mapping_and_zero_prefixes() {
        // 120,000 17-byte records mimicking (shard << 56 | local_id, 0, term_id) with zero high bytes.
        let mut x = 0x9e37_79b9_7f4a_7c15u64;
        let rows: Vec<[u8; 17]> = (0..120_000u64)
            .map(|i| {
                x ^= x << 13; x ^= x >> 7; x ^= x << 17;
                let shard = (x % 4) << 56;
                let id = shard | (x & 0x0000_ffff);
                let mut r = [0u8; 17];
                r[..8].copy_from_slice(&id.to_be_bytes());
                r[8] = (i % 3) as u8;
                r[9..17].copy_from_slice(&(i.wrapping_mul(2654435761) & 0x000f_ffff).to_be_bytes());
                r
            })
            .collect();
        let mut expected = rows.clone();
        expected.sort_unstable_by(compare::<17>);
        let mut sort = FixedSort::<17>::new(&std::env::temp_dir(), 16 << 20).unwrap();
        sort.sort_parallel();
        for &r in &rows { sort.push(r).unwrap() }
        let got: Vec<[u8; 17]> = sort.finish_stream().unwrap().collect::<io::Result<_>>().unwrap();
        assert_eq!(got, expected);
    }
}
