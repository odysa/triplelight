//! Spilling a blocking operator's input to disk under the memory budget (#111). Rows are written to run files under
//! `MemoryBudget::scratch_dir()`, hash-partitioned on the operator's key columns, each with its input position (`seq`),
//! so the operator can work one partition at a time and restore the order the in-memory path would produce.
//!
//! Each record is `seq` then the row's IDs, as little-endian `u64`s by default or packed on request.
//! A fresh run directory belongs to `Spill` until drop, including cancellation or budget unwinding. A process that
//! is killed cannot remove it, so each directory holds a `LOCK` file locked by its owner for as long as it exists, and
//! `sweep_stale` (run by the server at startup) removes the directories whose lock nobody holds.
pub(crate) mod packed;
use packed::words::{Format, Plain, Rank, Residual, Tally, Word};
use super::{MemoryBudget, SpillGrowth, accounting::Run, record::Encoding};
use crate::model::TermId;
use std::fs::File;
use std::hash::{BuildHasher, Hasher};
use std::io::{self, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};

/// Rows written to a few record files under one locked scratch directory: a partitioned input (files are hash
/// partitions, `partition`) or sorted runs (files are runs, each already in order). Removed when it drops.
pub(crate) struct Spill {
    dir: PathBuf,
    /// Held (locked) while the directory exists: `sweep_stale` leaves it alone.
    _lock: File,
    width: usize,
    entries: Vec<Word>,
    format: Format,
    run: Option<Run>,
    encoding: Encoding,
}

/// Count actual file writes, including buffers flushed while unwinding.
/// A short write is charged only for the prefix accepted by the file.
struct Output<'a, C> {
    file: File,
    run: Option<&'a Run>,
    tally: C,
}

impl<C> Write for Output<'_, C> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        let n = self.file.write(buf)?;
        if let Some(run) = self.run { run.wrote(n) }
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> { self.file.flush() }
}

impl Spill {
    fn join_format(budget: &MemoryBudget) -> Format {
        if budget.spill_encoding == Encoding::Raw || !budget.try_packed_index() {
            return Format::Plain;
        }
        match budget.spill_growth() {
            SpillGrowth::LengthBits => Format::Residual,
            policy if policy.replaces_headers() => Format::Residual,
            SpillGrowth::LengthRank => Format::Rank,
            #[cfg(test)]
            SpillGrowth::Smaller => Format::Residual,
            _ => Format::Plain,
        }
    }

    /// Temporary heap payload during one write. The caller separately
    /// accounts for the per-file row counts kept in a finished run.
    pub(crate) fn write_workspace(
        budget: &MemoryBudget, width: usize, files: usize, buffer: usize,
    ) -> u128 {
        let writer = match Self::join_format(budget) {
            Format::Plain => size_of::<BufWriter<Output<Plain>>>(),
            Format::Residual => size_of::<BufWriter<Output<Residual>>>(),
            Format::Rank => size_of::<BufWriter<Output<Rank>>>(),
        };
        files as u128 * (buffer as u128 + writer as u128) + 8 * (width as u128 + 1)
    }

    /// Writes `records`, each `(file, seq, row)` with `row` of `width` IDs, into `files` record files under a new
    /// directory in the budget scratch space, through one `buffer`-byte writer per file (the caller charges `files * buffer`). Each
    /// file keeps its records in the order given. `check` runs every 4096 records (cancellation). The bytes written
    /// count as spilled (`phase::spilled`).
    pub(crate) fn write<'r>(
        budget: &MemoryBudget, width: usize, shape: (usize, usize),
        records: impl IntoIterator<Item = (usize, u64, &'r [TermId])>,
        check: impl FnMut(),
    ) -> io::Result<Spill> {
        Self::write_with::<Plain>(budget, width, shape, records, check)
    }

    /// Streaming joins supply distinct source positions. Select a
    /// writer once before entering the record loop.
    pub(crate) fn write_join<'r>(
        budget: &MemoryBudget, width: usize, shape: (usize, usize),
        records: impl IntoIterator<Item = (usize, u64, &'r [TermId])>,
        check: impl FnMut(),
    ) -> io::Result<Spill> {
        match Self::join_format(budget) {
            Format::Plain => Self::write(budget, width, shape, records, check),
            Format::Residual => Self::write_with::<Residual>(budget, width, shape, records, check),
            Format::Rank => Self::write_with::<Rank>(budget, width, shape, records, check),
        }
    }

    fn write_with<'r, C: Tally>(
        budget: &MemoryBudget,
        width: usize,
        (files, buffer): (usize, usize),
        records: impl IntoIterator<Item = (usize, u64, &'r [TermId])>,
        mut check: impl FnMut(),
    ) -> io::Result<Spill> {
        let record_bytes = width.checked_add(1).and_then(|n| n.checked_mul(8))
            .filter(|&n| n <= isize::MAX as usize)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "spill row width overflow"))?;
        let scratch = budget.scratch_dir().expect("spill needs a scratch directory");
        let (dir, lock) = fresh_dir(scratch)?;
        // From here on the directory is owned, so an error or unwind below still removes it.
        let mut out = Spill {
            dir, _lock: lock, width, entries: vec![Word::default(); files],
            format: C::FORMAT, run: budget.track_spill(), encoding: budget.spill_encoding,
        };
        let mut writers = Vec::with_capacity(files);
        for f in 0..files {
            let sink = Output { file: File::create(out.path(f))?, run: out.run.as_ref(), tally: C::default() };
            writers.push(BufWriter::with_capacity(buffer, sink));
        }
        let (mut record, mut bytes) = (Vec::with_capacity(record_bytes), 0u64);
        for (n, (f, seq, row)) in records.into_iter().enumerate() {
            if n % 4096 == 0 { check() }
            if row.len() != width { return Err(io::Error::new(io::ErrorKind::InvalidInput, "wrong spill row width")) }
            out.encoding.encode(&mut record, seq, row)?;
            writers[f].write_all(&record)?;
            writers[f].get_mut().tally.record(&mut out.entries[f], &record)?;
            bytes += record.len() as u64;
        }
        // Scratch runs need no durability: flush (keeping its error), no fsync.
        for (word, writer) in out.entries.iter_mut().zip(writers) {
            let sink = writer.into_inner().map_err(|e| e.into_error())?;
            sink.tally.finish(word);
        }
        check();
        if let Some(run) = &mut out.run { run.finish() }
        crate::phase::spilled(bytes);
        Ok(out)
    }
    pub(crate) fn files(&self) -> usize { self.entries.len() }
    /// Records in file `f`.
    pub(crate) fn rows(&self, f: usize) -> u64 { self.format.count(self.entries[f]) }
    /// In-memory record count and optional byte length. No file access.
    pub(crate) fn extent(&self, f: usize) -> (u64, Option<u64>) {
        self.format.extent(self.entries[f], self.width)
    }
    /// File `f`'s `(seq, row)` records, in the order written, read as a stream through a `buffer`-byte reader.
    pub(crate) fn read(&self, f: usize, buffer: usize) -> io::Result<impl Iterator<Item = io::Result<(u64, Vec<TermId>)>> + use<>> {
        let mut file = BufReader::with_capacity(buffer, File::open(self.path(f))?);
        let mut buf = vec![0u8; 8 * (self.width + 1)];
        let rows = self.rows(f);
        let encoding = self.encoding;
        Ok((0..rows).map(move |i| encoding.decode(&mut file, &mut buf, i + 1 == rows)))
    }
    /// A scan may borrow a single decoded row for every invocation.
    /// The consumer cannot retain a reference beyond the current call.
    pub(crate) fn scan(
        &self, f: usize, buffer: usize, check: impl Fn(), mut accept: impl FnMut(u64, &[TermId]),
    ) -> io::Result<()> {
        let mut file = BufReader::with_capacity(buffer, File::open(self.path(f))?);
        let mut buf = vec![0u8; 8 * (self.width + 1)];
        let mut row = Vec::with_capacity(self.width);
        let rows = self.rows(f);
        for i in 0..rows {
            if i.is_multiple_of(4096) { check() }
            let seq = self.encoding.decode_into(&mut file, &mut buf, i + 1 == rows, &mut row)?;
            accept(seq, &row);
        }
        Ok(())
    }
    fn path(&self, f: usize) -> PathBuf { self.dir.join(format!("file-{f}")) }
}

impl Drop for Spill {
    fn drop(&mut self) {
        let removed = std::fs::remove_dir_all(&self.dir);
        if let Some(run) = &self.run { run.removed(removed.is_ok()) }
    }
}

/// The partition of `row` among `parts`, by a hash of its IDs at `key_cols` under `hasher`: inputs routed with the same
/// `hasher` and `parts` put equal keys in partitions of the same number (a partitioned join).
pub(crate) fn partition(hasher: &std::hash::RandomState, key_cols: &[usize], row: &[TermId], parts: usize) -> usize {
    let mut h = hasher.build_hasher();
    for &c in key_cols { h.write_u64(row[c].0) }
    (h.finish() % parts as u64) as usize
}

const PREFIX: &str = ".rdf-spill-";
const NEW_PREFIX: &str = ".rdf-spill-new-";

/// A directory of its own under `scratch`, unique within this process and across processes sharing `scratch`, with its
/// `LOCK` held. It is made under a `NEW_PREFIX` name and renamed once locked, so `sweep_stale` never sees it unlocked.
fn fresh_dir(scratch: &Path) -> io::Result<(PathBuf, File)> {
    static NEXT: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    std::fs::create_dir_all(scratch)?;
    loop {
        let n = NEXT.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let name = format!("{}-{n}", std::process::id());
        let new = scratch.join(format!("{NEW_PREFIX}{name}"));
        match std::fs::create_dir(&new) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
        let locked = (|| {
            let lock = File::create(new.join("LOCK"))?;
            lock.try_lock().map_err(|e| match e { std::fs::TryLockError::Error(e) => e, std::fs::TryLockError::WouldBlock => io::Error::other("fresh spill LOCK is held") })?;
            let dir = scratch.join(format!("{PREFIX}{name}"));
            std::fs::rename(&new, &dir)?;
            Ok((dir, lock))
        })();
        if locked.is_err() { let _ = std::fs::remove_dir_all(&new); }
        return locked;
    }
}

/// Removes the spill directories under `scratch` that no live process owns: a `.rdf-spill-*` directory whose `LOCK`
/// can be taken (its owner exited, normally or killed), and `.rdf-spill-new-*` leftovers of a crash while one was being
/// made that are over an hour old. Returns how many it removed; a missing `scratch` removes none.
pub fn sweep_stale(scratch: &Path) -> io::Result<usize> {
    let entries = match std::fs::read_dir(scratch) {
        Ok(e) => e,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(0),
        Err(e) => return Err(e),
    };
    let mut removed = 0;
    // An entry that fails (another process removing or renaming its own directory meanwhile, say) is skipped: the
    // sweep is best-effort and goes on with the rest.
    let is_stale = |entry: &std::fs::DirEntry| -> io::Result<bool> {
        let name = entry.file_name();
        let Some(name) = name.to_str() else { return Ok(false) };
        let path = entry.path();
        Ok(if name.starts_with(NEW_PREFIX) {
            entry.metadata()?.modified()?.elapsed().is_ok_and(|age| age > std::time::Duration::from_secs(3600))
        } else if name.starts_with(PREFIX) && path.is_dir() {
            // An owner holds the lock. A directory without one (only from a build before LOCK files) is stale too:
            // a server of that build still running on the same scratch directory would lose its runs.
            match File::open(path.join("LOCK")) {
                Ok(lock) => lock.try_lock().is_ok(),
                Err(e) if e.kind() == io::ErrorKind::NotFound => true,
                Err(e) => return Err(e),
            }
        } else { false })
    };
    for entry in entries.flatten() {
        if is_stale(&entry).unwrap_or(false) && std::fs::remove_dir_all(entry.path()).is_ok() { removed += 1 }
    }
    Ok(removed)
}

/// The most run files written at once: well under the usual open-file limit (256 on macOS), and with the write buffers
/// below, at most `MAX_PARTITIONS * 64 KiB` = 8 MiB of buffers. A partition that still does not fit ends its query with
/// `ResourceLimit` when it is read back.
pub(crate) const MAX_PARTITIONS: usize = 128;

/// How to split `bytes` of input when `available` bytes are free: the number of partitions, so one partition's rows and
/// working set fit (each targets a quarter of what is free; 2 to `MAX_PARTITIONS`), and each run file's write buffer,
/// so all buffers together take at most a quarter of what is free (4 KiB to 64 KiB).
pub(crate) fn partitions_for(bytes: u64, available: u64) -> (usize, usize) {
    let target = (available / 4).max(1 << 16);
    let parts = (bytes.div_ceil(target) as usize).clamp(2, MAX_PARTITIONS);
    let buffer = (available / (4 * parts as u64)).clamp(4 << 10, 64 << 10) as usize;
    (parts, buffer)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_writer_is_charged_at_its_actual_buffered_size() {
        let flat = MemoryBudget::new(1 << 20);
        let active = || MemoryBudget::new(1 << 20).with_streaming_join_spill()
            .with_inline_packed_spills().with_packed_join_index();
        let bits = active().with_spill_length_growth(false);
        let dense = active().with_spill_length_growth(true);
        let size = |budget| Spill::write_workspace(budget, 3, 1, 0) - 32;
        let (a, b, c) = (size(&flat), size(&bits), size(&dense));
        assert_eq!(a, size_of::<BufWriter<Output<Plain>>>() as u128);
        assert_eq!(b, size_of::<BufWriter<Output<Residual>>>() as u128);
        assert_eq!(c, size_of::<BufWriter<Output<Rank>>>() as u128);
        eprintln!("length-layout {} {} {} {a} {b} {c}", size_of::<Word>(), size_of::<Rank>(), size_of::<Spill>());
    }

    #[test]
    fn rows_come_back_by_partition_in_input_order_and_the_directory_is_removed() {
        let scratch = std::env::temp_dir().join(format!("rdf-spill-test-{}", std::process::id()));
        let rows: Vec<Vec<TermId>> = (0..10_000u64).map(|i| vec![TermId(i % 37 + 1), TermId(i + 1)]).collect();
        let hasher = std::hash::RandomState::new();
        let records = rows.iter().enumerate().map(|(s, r)| (partition(&hasher, &[0], r, 8), s as u64, r.as_slice()));
        let parts = Spill::write(&MemoryBudget::new(u64::MAX).with_scratch_dir(&scratch), 2, (8, 1 << 16), records, || {}).unwrap();
        let dir = parts.dir.clone();
        assert!(dir.is_dir());
        let mut seen = vec![false; rows.len()];
        let read = |p: usize| -> (Vec<u64>, Vec<Vec<TermId>>) { parts.read(p, 4096).unwrap().map(Result::unwrap).unzip() };
        for p in 0..parts.files() {
            let (seqs, got) = read(p);
            assert!(seqs.windows(2).all(|w| w[0] < w[1]), "input order within a partition");
            for (s, r) in seqs.iter().zip(&got) {
                assert_eq!(&rows[*s as usize], r);
                seen[*s as usize] = true;
            }
            // one key lives in one partition
            let keys: std::collections::HashSet<_> = got.iter().map(|r| r[0]).collect();
            for q in (0..parts.files()).filter(|&q| q != p) {
                assert!(read(q).1.iter().all(|r| !keys.contains(&r[0])));
            }
        }
        assert!(seen.iter().all(|&s| s));
        drop(parts);
        assert!(!dir.exists());
        let _ = std::fs::remove_dir_all(&scratch);
    }

    #[test]
    fn an_unwind_while_writing_removes_the_run_files() {
        let scratch = std::env::temp_dir().join(format!("rdf-spill-unwind-{}", std::process::id()));
        let rows: Vec<Vec<TermId>> = (0..20_000u64).map(|i| vec![TermId(i + 1)]).collect();
        let mut calls = 0;
        let stopped = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            Spill::write(&MemoryBudget::new(u64::MAX).with_scratch_dir(&scratch), 1, (4, 1 << 12), rows.iter().enumerate().map(|(s, r)| (s % 4, s as u64, r.as_slice())), || { calls += 1; if calls == 3 { panic!("stop") } })
        }));
        assert!(stopped.is_err());
        assert_eq!(std::fs::read_dir(&scratch).unwrap().count(), 0, "no run directory is left behind");
        let _ = std::fs::remove_dir_all(&scratch);
    }

    #[test]
    fn a_sweep_removes_only_directories_nobody_holds() {
        let scratch = std::env::temp_dir().join(format!("rdf-spill-sweep-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&scratch);
        let rows: Vec<Vec<TermId>> = (0..100u64).map(|i| vec![TermId(i + 1)]).collect();
        let live = Spill::write(&MemoryBudget::new(u64::MAX).with_scratch_dir(&scratch), 1, (2, 1 << 12), rows.iter().enumerate().map(|(s, r)| (s % 2, s as u64, r.as_slice())), || {}).unwrap();
        // A killed process's directory: locked by nobody (this one was never locked), plus one with an unheld LOCK.
        let dead = scratch.join(format!("{PREFIX}999999-0"));
        std::fs::create_dir_all(&dead).unwrap();
        std::fs::write(dead.join("part-0"), b"x").unwrap();
        let unheld = scratch.join(format!("{PREFIX}999999-1"));
        std::fs::create_dir_all(&unheld).unwrap();
        std::fs::write(unheld.join("LOCK"), b"").unwrap();
        let other = scratch.join("unrelated");
        std::fs::create_dir_all(&other).unwrap();
        assert_eq!(sweep_stale(&scratch).unwrap(), 2);
        assert!(live.dir.is_dir(), "a directory whose owner is alive is kept");
        assert!(!dead.exists() && !unheld.exists());
        assert!(other.is_dir(), "only spill directories are touched");
        drop(live);
        assert_eq!(sweep_stale(&std::env::temp_dir().join("rdf-spill-sweep-missing")).unwrap(), 0);
        let _ = std::fs::remove_dir_all(&scratch);
    }

    #[test]
    fn partition_count_targets_a_quarter_of_what_is_free() {
        assert_eq!(partitions_for(100, 1 << 30), (2, 64 << 10));
        assert_eq!(partitions_for(1 << 30, 1 << 28), (16, 64 << 10));
        // 100 MB under a 3 MB budget: capped partitions, buffers within a quarter of what is free
        let (parts, buffer) = partitions_for(100 << 20, 3 << 20);
        assert_eq!(parts, MAX_PARTITIONS);
        assert!((parts * buffer) as u64 <= (3 << 20) / 4 + (parts * 4096) as u64);
        assert_eq!(partitions_for(u64::MAX, 1), (MAX_PARTITIONS, 4 << 10));
    }
}
