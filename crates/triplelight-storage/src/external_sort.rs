//! Scratch-backed lexicographic byte-record sorter for bounded-memory ingestion.
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    fs::{self, File, OpenOptions},
    io::{self, BufReader, BufWriter, Read, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
const FAN_IN: usize = 32;
const BUF: usize = 8192;
const IO_BUF: usize = 65536;
static NONCE: AtomicU64 = AtomicU64::new(0);
fn bad(msg: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, msg)
}

#[derive(Clone, Copy)]
struct Entry {
    prefix: u64,
    off: u32,
    len: u32,
}

#[inline]
fn record_prefix(record: &[u8]) -> u64 {
    let mut bytes = [0u8; 8];
    let n = record.len().min(8);
    bytes[..n].copy_from_slice(&record[..n]);
    u64::from_be_bytes(bytes)
}

pub(super) struct ExternalSort {
    dir: PathBuf,
    arena: Vec<u8>,
    entries: Vec<Entry>,
    used: usize,
    run_budget: usize,
    max_record: usize,
    /// Merge target. A single parser still needs at least two merge heads.
    merge_budget: usize,
    /// Largest record pushed or imported so far; merge heads are sized from it, not from `max_record`.
    observed_max: usize,
    next: u64,
    runs: Vec<PathBuf>,
}
impl ExternalSort {
    /// Two maximum-length merge records, their readers and heap entries.
    pub(super) const fn minimum_merge_bytes(max_record: usize) -> usize {
        max_record.saturating_add(BUF + 128).saturating_mul(2)
    }
    /// `memory_bytes` bounds run payloads and merge heads (file buffers and
    /// allocator overhead are additional). Scratch is private and removed on drop.
    pub(super) fn new(parent: &Path, memory_bytes: usize, max_record: usize) -> io::Result<Self> {
        let minimum = Self::minimum_merge_bytes(max_record);
        if minimum == usize::MAX || memory_bytes < minimum {
            return Err(bad("sort budget too small for merge"));
        }
        Self::with_target(parent, memory_bytes, max_record)
    }
    /// One parser can spend less than two maximum terms on ordinary runs.
    /// A larger legal record spills alone and forces at least a two-way merge.
    pub(super) fn with_target(parent: &Path, memory_bytes: usize, max_record: usize) -> io::Result<Self> {
        if max_record == 0 || max_record > u32::MAX as usize {
            return Err(bad("invalid maximum record size"));
        }
        if memory_bytes == 0 {
            return Err(bad("sort target must be nonzero"));
        }
        let dir = loop {
            let n = NONCE.fetch_add(1, Ordering::Relaxed);
            let d = parent.join(format!(".rdf-sort-{}-{n}", std::process::id()));
            match fs::create_dir(&d) {
                Ok(()) => break d,
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(e),
            }
        };
        Ok(Self {
            dir,
            arena: Vec::new(),
            entries: Vec::new(),
            used: 0,
            run_budget: memory_bytes,
            max_record,
            merge_budget: memory_bytes,
            observed_max: 0,
            next: 0,
            runs: Vec::new(),
        })
    }

    /// Private scratch directory shared with the consumer of the sorted stream.
    pub(super) fn scratch_dir(&self) -> &Path {
        &self.dir
    }

    fn path(&mut self) -> PathBuf {
        let n = self.next;
        self.next += 1;
        self.dir.join(format!("run-{n}"))
    }
    pub(super) fn push_slice(&mut self, record: &[u8]) -> io::Result<()> {
        if record.len() > self.max_record {
            return Err(bad("sort record exceeds configured maximum"));
        }
        let cost = record
            .len()
            .checked_add(std::mem::size_of::<Entry>())
            .ok_or_else(|| bad("record size overflow"))?;
        if !self.entries.is_empty()
            && (self.used.saturating_add(cost) > self.run_budget
                || self.arena.len().saturating_add(record.len()) > u32::MAX as usize)
        {
            self.flush()?;
        }
        self.observed_max = self.observed_max.max(record.len());
        if cost > self.run_budget {
            // Do not grow the arena to the size of a single exceptional term.
            let path = self.path();
            let mut file = OpenOptions::new().write(true).create_new(true).open(&path)?;
            write_record(&mut file, record)?;
            self.runs.push(path);
            return Ok(());
        }
        let off = u32::try_from(self.arena.len()).map_err(|_| bad("record size overflow"))?;
        let len = u32::try_from(record.len()).map_err(|_| bad("record size overflow"))?;
        self.arena.extend_from_slice(record);
        self.entries.push(Entry {
            prefix: record_prefix(record),
            off,
            len,
        });
        self.used += cost;
        Ok(())
    }
    pub(super) fn push(&mut self, record: Vec<u8>) -> io::Result<()> {
        self.push_slice(&record)
    }
    /// A one-based hint into the current run or zero for a singleton spill.
    /// A flush reuses positions. Check the record itself before relying on a match.
    pub(super) fn push_with_hint(&mut self, record: &[u8]) -> io::Result<u32> {
        self.push_slice(record)?;
        u32::try_from(self.entries.len()).map_err(|_| bad("sort run too large for record hint"))
    }
    pub(super) fn pending_record(&self, hint: u32) -> Option<&[u8]> {
        let entry = self.entries.get(hint.checked_sub(1)? as usize)?;
        let start = entry.off as usize;
        Some(&self.arena[start..start + entry.len as usize])
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.entries.is_empty() {
            return Ok(());
        }
        let arena = &self.arena;
        self.entries.sort_unstable_by(|a, b| {
            a.prefix.cmp(&b.prefix).then_with(|| {
                let a_start = a.off as usize;
                let b_start = b.off as usize;
                arena[a_start..a_start + a.len as usize]
                    .cmp(&arena[b_start..b_start + b.len as usize])
            })
        });
        let path = self.path();
        let mut out = BufWriter::with_capacity(
            IO_BUF,
            OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&path)?,
        );
        for entry in &self.entries {
            let start = entry.off as usize;
            write_record(&mut out, &self.arena[start..start + entry.len as usize])?;
        }
        out.flush()?;
        drop(out);
        self.entries.clear();
        self.arena.clear();
        self.used = 0;
        self.runs.push(path);
        Ok(())
    }
    /// Leave this worker's share of the final merge as separate runs. When
    /// larger terms force a narrower combined merge, finish_stream reduces the
    /// imported runs again using the maximum record size across all workers.
    pub(super) fn finish_shard(&mut self, workers: usize) -> io::Result<()> {
        self.prepare_merge(self.merge_width() / workers.max(1))
    }
    /// Adopt the runs of a finished sorter on the same filesystem. Each
    /// successful rename transfers ownership to this sorter's private directory.
    pub(super) fn import_shard(&mut self, shard: Self) -> io::Result<()> {
        if !self.entries.is_empty() || !shard.entries.is_empty() {
            return Err(bad("cannot import unflushed sort records"));
        }
        if shard.observed_max > self.max_record {
            return Err(bad("imported record exceeds configured maximum"));
        }
        for source in &shard.runs {
            let path = self.path();
            fs::rename(source, &path)?;
            self.runs.push(path);
        }
        self.observed_max = self.observed_max.max(shard.observed_max);
        Ok(())
    }
    /// Use the largest record actually seen. At least two heads are needed
    /// to make progress, even when a single term exceeds the target.
    fn merge_width(&self) -> usize {
        let per_head = self.observed_max.saturating_add(BUF + 128);
        (self.merge_budget / per_head).clamp(2, FAN_IN)
    }
    fn io_buf_capacity(&self, width: usize) -> usize {
        (self.merge_budget / width.max(1) / 4).clamp(BUF, IO_BUF)
    }
    /// Merge rounds until at most `limit` runs remain (`limit` of at least 1).
    fn reduce_runs(&mut self, limit: usize) -> io::Result<()> {
        let width = self.merge_width();
        let buf_cap = self.io_buf_capacity(width);
        while self.runs.len() > limit.max(1) {
            let old = std::mem::take(&mut self.runs);
            let mut next = Vec::new();
            for group in old.chunks(width) {
                let path = self.path();
                if let [only] = group {
                    // A lone run is already sorted; move it instead of copying it through a merge.
                    fs::rename(only, &path)?;
                } else {
                    merge(group, &path, self.observed_max, buf_cap)?;
                    // Free this group's inputs now, not after the whole round, so a round does not hold both its
                    // inputs and its outputs. A failure leaves files only in the private scratch directory, which
                    // `Drop` removes.
                    for input in group {
                        fs::remove_file(input)?;
                    }
                }
                next.push(path);
            }
            self.runs = next;
        }
        Ok(())
    }
    fn prepare_merge(&mut self, limit: usize) -> io::Result<()> {
        self.flush()?;
        self.arena = Vec::new();
        self.entries = Vec::new();
        self.reduce_runs(limit)
    }
    /// Returns a private scratch file containing sorted length-prefixed records.
    /// It remains valid until this sorter is dropped.
    pub(super) fn finish(&mut self) -> io::Result<PathBuf> {
        self.prepare_merge(1)?;
        if self.runs.is_empty() {
            let path = self.path();
            File::create(&path)?;
            self.runs.push(path);
        }
        Ok(self.runs[0].clone())
    }
    /// Like `finish`, but the last merge is not written out: the returned stream yields the sorted records straight
    /// from at most one merge width of runs. The stream borrows the sorter, so the scratch directory outlives it.
    pub(super) fn finish_stream(&mut self) -> io::Result<SortedStream<'_>> {
        let width = self.merge_width();
        self.prepare_merge(width)?;
        // Reject damaged lengths before allocating a larger head than budgeted.
        let max = self.observed_max;
        let buf_cap = self.io_buf_capacity(width);
        let mut readers = self
            .runs
            .iter()
            .map(|p| File::open(p).map(|f| BufReader::with_capacity(buf_cap, f)))
            .collect::<io::Result<Vec<_>>>()?;
        let mut heap = BinaryHeap::new();
        for (i, r) in readers.iter_mut().enumerate() {
            let mut record = Vec::new();
            if read_record_into(r, &mut record, max)? {
                heap.push(Reverse((record, i)));
            }
        }
        Ok(SortedStream { sort: self, readers, heap })
    }
}
/// Sorted records read lazily from the final runs. Records equal as bytes are indistinguishable, so the order is the
/// same as that of the file `finish` would write.
pub(super) struct SortedStream<'a> {
    sort: &'a mut ExternalSort,
    readers: Vec<BufReader<File>>,
    heap: BinaryHeap<Reverse<(Vec<u8>, usize)>>,
}
impl SortedStream<'_> {
    pub(super) fn next_record_into(&mut self, out: &mut Vec<u8>) -> io::Result<bool> {
        let Some(Reverse((mut record, i))) = self.heap.pop() else {
            return Ok(false);
        };
        std::mem::swap(out, &mut record);
        if read_record_into(&mut self.readers[i], &mut record, self.sort.observed_max)? {
            self.heap.push(Reverse((record, i)));
        }
        Ok(true)
    }
    pub(super) fn next_record(&mut self) -> io::Result<Option<Vec<u8>>> {
        let mut out = Vec::new();
        if self.next_record_into(&mut out)? {
            Ok(Some(out))
        } else {
            Ok(None)
        }
    }
    /// Remove the run files once the stream has been fully consumed.
    pub(super) fn discard(self) -> io::Result<()> {
        let SortedStream { sort, readers, .. } = self;
        drop(readers);
        for path in std::mem::take(&mut sort.runs) {
            fs::remove_file(path)?;
        }
        Ok(())
    }
}
impl Drop for ExternalSort {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.dir);
    }
}
fn write_record(out: &mut impl Write, record: &[u8]) -> io::Result<()> {
    let n = u32::try_from(record.len()).map_err(|_| bad("record too large"))?;
    out.write_all(&n.to_le_bytes())?;
    out.write_all(record)
}
fn read_record_into(input: &mut impl Read, buf: &mut Vec<u8>, max: usize) -> io::Result<bool> {
    let mut head = [0u8; 4];
    loop {
        match input.read(&mut head[..1]) {
            Ok(0) => return Ok(false),
            Ok(_) => break,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
    input.read_exact(&mut head[1..])?;
    let len = u32::from_le_bytes(head) as usize;
    if len > max {
        return Err(bad("corrupt sort record length"));
    }
    buf.resize(len, 0);
    input.read_exact(buf)?;
    Ok(true)
}
pub(super) fn read_record(input: &mut impl Read, max: usize) -> io::Result<Option<Vec<u8>>> {
    let mut bytes = Vec::new();
    if read_record_into(input, &mut bytes, max)? {
        Ok(Some(bytes))
    } else {
        Ok(None)
    }
}
fn merge(paths: &[PathBuf], dest: &Path, max: usize, buf_cap: usize) -> io::Result<()> {
    let mut readers = paths
        .iter()
        .map(|p| File::open(p).map(|f| BufReader::with_capacity(buf_cap, f)))
        .collect::<io::Result<Vec<_>>>()?;
    let mut heap = BinaryHeap::new();
    for (i, r) in readers.iter_mut().enumerate() {
        let mut record = Vec::new();
        if read_record_into(r, &mut record, max)? {
            heap.push(Reverse((record, i)));
        }
    }
    let mut out = BufWriter::with_capacity(
        buf_cap,
        OpenOptions::new().write(true).create_new(true).open(dest)?,
    );
    while let Some(Reverse((mut record, i))) = heap.pop() {
        write_record(&mut out, &record)?;
        if read_record_into(&mut readers[i], &mut record, max)? {
            heap.push(Reverse((record, i)));
        }
    }
    out.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn advisory_runs_spill_a_large_record_once_and_invalidate_its_hint() {
        let mut sort = ExternalSort::with_target(&std::env::temp_dir(), 64 << 10, 1 << 20).unwrap();
        let large = vec![b'm'; 1 << 20];
        let first = sort.push_with_hint(b"z").unwrap();
        assert!(sort.merge_width() > 2);
        assert_eq!(sort.push_with_hint(&large).unwrap(), 0);
        assert!(sort.pending_record(first).is_none());
        assert_eq!(sort.merge_width(), 2);
        assert!(sort.arena.capacity() < large.len());
        assert_eq!(sort.push_with_hint(b"a").unwrap(), first);
        assert_eq!(sort.push_with_hint(&large).unwrap(), 0);
        assert!(sort.push_slice(&vec![b'x'; large.len() + 1]).is_err());
        let mut stream = sort.finish_stream().unwrap();
        let rows = drain(&mut stream);
        assert_eq!(rows, [b"a".to_vec(), large.clone(), large, b"z".to_vec()]);
        stream.discard().unwrap();
        assert_eq!(fs::read_dir(sort.scratch_dir()).unwrap().count(), 0);
    }
    #[test]
    fn a_corrupt_run_cannot_grow_a_merge_head_beyond_the_observed_maximum() {
        let mut sort = ExternalSort::with_target(&std::env::temp_dir(), 64 << 10, 1 << 20).unwrap();
        sort.push_slice(b"a").unwrap();
        sort.finish_shard(1).unwrap();
        let mut file = OpenOptions::new().write(true).open(&sort.runs[0]).unwrap();
        file.write_all(&(1u32 << 20).to_le_bytes()).unwrap();
        drop(file);
        let err = sort.finish_stream().err().unwrap();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    }
    #[test]
    fn hints_name_only_entries_in_the_current_run() {
        let mut sort = ExternalSort::new(&std::env::temp_dir(), 20_000, 1000).unwrap();
        sort.run_budget = 40;
        let a = sort.push_with_hint(b"one").unwrap();
        let b = sort.push_with_hint(b"two").unwrap();
        assert_eq!(sort.pending_record(0), None);
        assert_eq!(sort.pending_record(a), Some(b"one".as_slice()));
        assert_eq!(sort.pending_record(b), Some(b"two".as_slice()));
        assert_eq!(sort.push_with_hint(b"new").unwrap(), a);
        assert_eq!(sort.pending_record(a), Some(b"new".as_slice()));
        assert_eq!(sort.pending_record(b), None);
        sort.finish().unwrap();
        assert_eq!(sort.pending_record(a), None);
    }

    #[test]
    fn shard_merge_streams_small_groups_and_bounds_large_ones() {
        let parent = std::env::temp_dir();
        let mut combined = ExternalSort::new(&parent, 1 << 20, 1000).unwrap();
        let mut expected = Vec::new();
        for count in [0, 15, 200] {
            let mut shard = ExternalSort::new(&parent, 1 << 20, 1000).unwrap();
            shard.run_budget = 100;
            expected.extend(push_all(&mut shard, count));
            let dir = shard.dir.clone();
            shard.finish_shard(3).unwrap();
            assert!(shard.runs.len() <= FAN_IN / 3);
            if count == 15 { assert_eq!(shard.runs.len(), 3) }
            combined.import_shard(shard).unwrap();
            assert!(!dir.exists());
        }
        expected.sort_unstable();
        let dir = combined.dir.clone();
        let mut stream = combined.finish_stream().unwrap();
        assert_eq!(drain(&mut stream), expected);
        stream.discard().unwrap();
        assert_eq!(fs::read_dir(&dir).unwrap().count(), 0);
        drop(combined);
        assert!(!dir.exists());
    }

    #[test]
    fn failed_shard_transfer_cleans_both_scratch_directories() {
        let parent = std::env::temp_dir();
        let mut combined = ExternalSort::new(&parent, 1 << 20, 1000).unwrap();
        let mut shard = ExternalSort::new(&parent, 1 << 20, 1000).unwrap();
        let (source, dest) = (shard.dir.clone(), combined.dir.clone());
        shard.run_budget = 100;
        push_all(&mut shard, 15);
        shard.finish_shard(1).unwrap();
        fs::remove_file(&shard.runs[1]).unwrap();
        assert_eq!(combined.import_shard(shard).unwrap_err().kind(), io::ErrorKind::NotFound);
        assert!(!source.exists());
        assert_eq!(fs::read_dir(&dest).unwrap().count(), 1);
        drop(combined);
        assert!(!dest.exists());
    }

    #[test]
    fn multiple_passes_keep_duplicates_and_clean_scratch() {
        let parent = std::env::temp_dir();
        let scratch;
        {
            let mut sort = ExternalSort::new(&parent, 20_000, 1000).unwrap();
            // Force many small runs and more than one merge pass.
            sort.run_budget = 128;
            let mut expected = Vec::new();
            for i in (0..1000u32).rev() {
                let record = (i % 311).to_be_bytes().to_vec();
                sort.push(record.clone()).unwrap();
                expected.push(record);
            }
            let path = sort.finish().unwrap();
            scratch = sort.dir.clone();
            let mut reader = BufReader::new(File::open(path).unwrap());
            let mut actual = Vec::new();
            while let Some(r) = read_record(&mut reader, 1000).unwrap() {
                actual.push(r);
            }
            expected.sort_unstable();
            assert_eq!(actual, expected);
        }
        assert!(!scratch.exists());
    }
    #[test]
    fn each_merge_group_frees_its_inputs_and_a_lone_run_is_moved() {
        let parent = std::env::temp_dir();
        let mut sort = ExternalSort::new(&parent, 60_000, 1000).unwrap();
        sort.run_budget = 128;
        sort.merge_budget = 3 * (BUF + 128 + 4);
        // 10 small runs: groups of 3, 3, 3 and a lone run, then another round.
        let mut expected = Vec::new();
        for i in (0..400u32).rev() {
            let record = (i % 97).to_be_bytes().to_vec();
            sort.push(record.clone()).unwrap();
            expected.push(record);
        }
        let path = sort.finish().unwrap();
        // Only the final merged run remains in the scratch directory.
        let files = fs::read_dir(&sort.dir).unwrap().count();
        assert_eq!(files, 1, "intermediate runs must be gone after finish");
        let mut reader = BufReader::new(File::open(path).unwrap());
        let mut actual = Vec::new();
        while let Some(r) = read_record(&mut reader, 1000).unwrap() {
            actual.push(r);
        }
        expected.sort_unstable();
        assert_eq!(actual, expected);
    }
    fn drain(stream: &mut SortedStream<'_>) -> Vec<Vec<u8>> {
        let mut out = Vec::new();
        while let Some(r) = stream.next_record().unwrap() {
            out.push(r);
        }
        out
    }
    fn push_all(sort: &mut ExternalSort, count: u32) -> Vec<Vec<u8>> {
        let mut expected = Vec::new();
        for i in (0..count).rev() {
            let record = (i % 53).to_be_bytes().to_vec();
            sort.push(record.clone()).unwrap();
            expected.push(record);
        }
        expected.sort_unstable();
        expected
    }

    #[test]
    fn stream_yields_the_same_records_as_finish() {
        for count in [0u32, 1, 40, 700] {
            let parent = std::env::temp_dir();
            let mut a = ExternalSort::new(&parent, 60_000, 1000).unwrap();
            let mut b = ExternalSort::new(&parent, 60_000, 1000).unwrap();
            a.run_budget = 96;
            b.run_budget = 96;
            a.merge_budget = 3 * (BUF + 128 + 4);
            b.merge_budget = a.merge_budget;
            let expected = push_all(&mut a, count);
            push_all(&mut b, count);
            let path = a.finish().unwrap();
            let mut reader = BufReader::new(File::open(path).unwrap());
            let mut from_file = Vec::new();
            while let Some(r) = read_record(&mut reader, 1000).unwrap() {
                from_file.push(r);
            }
            let mut stream = b.finish_stream().unwrap();
            let streamed = drain(&mut stream);
            assert_eq!(streamed, from_file, "count {count}");
            assert_eq!(streamed, expected, "count {count}");
            let scratch = stream.sort.dir.clone();
            stream.discard().unwrap();
            assert_eq!(fs::read_dir(&scratch).unwrap().count(), 0, "runs are removed after discard");
            drop(b);
            assert!(!scratch.exists());
        }
    }

    #[test]
    fn merge_width_follows_the_largest_record_seen() {
        let parent = std::env::temp_dir();
        let mut sort = ExternalSort::new(&parent, 128 * 1024 * 1024, 16 * 1024 * 1024 + 10).unwrap();
        let minimum = ExternalSort::minimum_merge_bytes(sort.max_record);
        assert!(ExternalSort::new(&parent, minimum - 1, sort.max_record).is_err());
        sort.push(vec![1; 100]).unwrap();
        assert_eq!(sort.merge_width(), FAN_IN, "small records allow the full width");
        sort.push(vec![2; 15 * 1024 * 1024]).unwrap();
        assert_eq!(sort.merge_width(), 8, "a 15 MiB record needs wider heads");
        // Imported runs carry the largest record their sorter saw.
        let mut other = ExternalSort::new(&parent, 128 * 1024 * 1024, 16 * 1024 * 1024 + 10).unwrap();
        sort.finish_shard(1).unwrap();
        other.import_shard(sort).unwrap();
        assert_eq!(other.merge_width(), 8);
    }

    #[test]
    fn truncated_and_oversized_records_fail() {
        assert!(read_record(&mut &[1u8, 0][..], 10).is_err());
        assert!(read_record(&mut &[20u8, 0, 0, 0][..], 10).is_err());
        assert!(read_record(&mut &[3u8, 0, 0, 0, 1][..], 10).is_err());
        assert!(ExternalSort::new(&std::env::temp_dir(), 100, 1000).is_err());
    }

    #[test]
    fn prefix_ties_and_reused_buffers_preserve_lexicographic_order() {
        let parent = std::env::temp_dir();
        let mut sort = ExternalSort::new(&parent, 60_000, 1000).unwrap();
        sort.run_budget = 96;
        let samples: Vec<&[u8]> = vec![
            b"",
            b"\0",
            b"\0\0",
            b"a",
            b"a\0",
            b"a\0\0\0\0\0\0\0",
            b"a\0\0\0\0\0\0\0\0",
            b"a\0\0\0\0\0\0\0\x01",
            b"aaaaaaaa",
            b"aaaaaaaa\0",
            b"aaaaaaaaa",
            b"aaaaaaab",
            b"a\x01",
        ];
        let mut expected: Vec<Vec<u8>> = samples.iter().rev().map(|s| s.to_vec()).collect();
        for s in samples.iter().rev() {
            sort.push_slice(s).unwrap();
        }
        expected.sort_unstable();
        let mut stream = sort.finish_stream().unwrap();
        let mut actual = Vec::new();
        let mut buf = Vec::new();
        while stream.next_record_into(&mut buf).unwrap() {
            actual.push(buf.clone());
        }
        assert_eq!(actual, expected);
        stream.discard().unwrap();
    }
}
