//! The write-ahead log (`Wal`): its record format and batch framing (store module docs, task #114), replay and torn
//! tails, and the backend that keeps its bytes (`WalBackend`). The store encodes records (`format::push_record`) and
//! keeps group commit, the CURRENT fences and the crash ordering of compaction; it never calls a backend itself. A
//! backend only stores opaque byte batches. `FileWal` (the default) is `wal.log` in the store directory, byte for byte
//! as before backends existed; `NoWal` is the WAL turned off.
use super::{empty_if_present, fault, sync_dir};
use crate::model::{DatasetChange, GraphScope, GraphTarget};
use super::Change;
use triplelight_rdf::Triple;
use std::fs::{File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

/// The record format: what the store writes and replays. Visible to the store only.
pub(super) mod format {
    use super::*;

    /// One WAL line for a triple change, in the default graph (`graph == None`) or a named graph.
    fn push_quad(buf: &mut String, c: Change, t: &Triple, graph: Option<&triplelight_rdf::NamedNode>) {
        use std::fmt::Write as _;
        buf.push_str(if c == Change::Insert { "+ " } else { "- " });
        let _ = match graph { Some(g) => writeln!(buf, "{t} {g} ."), None => writeln!(buf, "{t} .") };
    }

    /// A net dataset record (from `apply_dataset`) as WAL lines, with its commit line.
    pub(in crate::store) fn push_record(buf: &mut String, rec: &[DatasetChange]) {
        for change in rec {
            match change {
                DatasetChange::Quad(GraphTarget::Default, c, t) => push_quad(buf, *c, t, None),
                DatasetChange::Quad(GraphTarget::Named(g), c, t) => push_quad(buf, *c, t, Some(g)),
                DatasetChange::Create { graph, .. } => { buf.push_str("G+ "); buf.push_str(&graph.to_string()); buf.push('\n') }
                DatasetChange::Drop { target: GraphScope::Graph(graph), .. } => { buf.push_str("G- "); buf.push_str(&graph.to_string()); buf.push('\n') }
                other => unreachable!("not a net record step: {other:?}"),
            }
        }
        buf.push_str("C\n");
    }

    /// One WAL line as a replayable step, or `None` if it is not a valid change line (a torn tail).
    fn parse_line(line: &str) -> Option<DatasetChange> {
        let graph = |rest: &str| rest.strip_prefix('<')?.strip_suffix('>').and_then(|iri| triplelight_rdf::NamedNode::new(iri).ok());
        if let Some(rest) = line.strip_prefix("G+ ") { return Some(DatasetChange::Create { graph: graph(rest)?, silent: true }) }
        if let Some(rest) = line.strip_prefix("G- ") {
            return Some(DatasetChange::Drop { target: GraphScope::Graph(graph(rest)?), silent: true });
        }
        let (c, rest) = match line.split_at_checked(2) {
            Some(("+ ", r)) => (Change::Insert, r),
            Some(("- ", r)) => (Change::Delete, r),
            _ => return None,
        };
        let quad = triplelight_core::ntriples::parse_nquads_line(rest)?;
        let target = match quad.graph_name {
            triplelight_rdf::GraphName::DefaultGraph => GraphTarget::Default,
            triplelight_rdf::GraphName::NamedNode(g) => GraphTarget::Named(g),
            triplelight_rdf::GraphName::BlankNode(_) => return None,
        };
        Some(DatasetChange::Quad(target, c, Triple::new(quad.subject, quad.predicate, quad.object)))
    }

    /// `records` (WAL lines, each record ending in `C`) as one batch: `B <len> <hash>`, then the records (store module docs).
    pub(super) fn batch(records: &str) -> Vec<u8> {
        let mut out = format!("B {} {}\n", records.len(), batch_hash(records.as_bytes())).into_bytes();
        out.extend_from_slice(records.as_bytes());
        out
    }
    fn batch_hash(payload: &[u8]) -> String {
        use sha2::{Digest, Sha256};
        Sha256::digest(payload)[..8].iter().map(|b| format!("{b:02x}")).collect()
    }

    /// The records of a batch that starts at `bytes[0]` (its `B` line), and the batch's length; `None` if the batch is
    /// incomplete, fails its hash, or holds anything but complete records.
    fn read_batch(bytes: &[u8]) -> Option<(Vec<Vec<DatasetChange>>, usize)> {
        // A header is short; anything longer is not one (and is not scanned to the end of a large log).
        let eol = bytes.iter().take(64).position(|&b| b == b'\n')?;
        let header = std::str::from_utf8(&bytes[..eol]).ok()?;
        let mut fields = header.strip_prefix("B ")?.split(' ');
        let (len, hash) = (fields.next()?, fields.next()?);
        if fields.next().is_some() || len.is_empty() || !len.bytes().all(|b| b.is_ascii_digit()) { return None }
        // The length comes from disk: bounded by what is there before any arithmetic, so a corrupt one cannot overflow.
        let len: usize = len.parse().ok().filter(|&n| n <= bytes.len())?;
        let end = (eol + 1).checked_add(len)?;
        let payload = bytes.get(eol + 1..end)?;
        if batch_hash(payload) != hash { return None }
        let text = std::str::from_utf8(payload).ok()?;
        let (mut records, mut cur) = (Vec::new(), Vec::new());
        for line in text.strip_suffix('\n')?.split('\n') {
            if line == "C" { records.push(std::mem::take(&mut cur)) } else { cur.push(parse_line(line)?) }
        }
        cur.is_empty().then_some((records, end))
    }

    /// Complete records in the log's bytes (what a `WalBackend` replayed), and the byte length they span (everything after
    /// is a torn tail). Records written before the batch fence are lines ending in `C`; later ones come in batches (store
    /// module docs). Where reading stops, a valid batch further on means the log is damaged, not torn: that is an error,
    /// and nothing is truncated. `label` names the log in errors.
    pub(in crate::store) fn parse_wal(bytes: &[u8], label: &str) -> std::io::Result<(Vec<Vec<DatasetChange>>, u64)> {
        let (mut records, mut cur, mut pos, mut valid, mut batched) = (Vec::new(), Vec::new(), 0usize, 0usize, false);
        while pos < bytes.len() {
            if bytes[pos..].starts_with(b"B ") {
                let Some((batch, len)) = read_batch(&bytes[pos..]) else { break };
                records.extend(batch);
                pos += len;
                valid = pos;
                batched = true;
                continue;
            }
            // Once batches start, nothing else is ever written: a line that is not one ends the log.
            if batched { break }
            // A line without its newline is the torn end of an append, even if it reads as a complete change or `C`.
            let Some(eol) = bytes[pos..].iter().position(|&b| b == b'\n') else { break };
            let Ok(text) = std::str::from_utf8(&bytes[pos..pos + eol]) else { break };
            pos += eol + 1;
            if text == "C" { records.push(std::mem::take(&mut cur)); valid = pos; continue }
            match parse_line(text) { Some(change) => cur.push(change), None => break }
        }
        // Torn or damaged? Damage leaves a valid batch after the point where reading stopped.
        let rest = &bytes[valid..];
        let later = (1..rest.len()).filter(|&i| rest[i - 1] == b'\n' && rest[i..].starts_with(b"B ")).find(|&i| read_batch(&rest[i..]).is_some());
        if let Some(i) = later {
            return Err(std::io::Error::new(std::io::ErrorKind::InvalidData, format!(
                "{} is damaged at byte {valid}: a valid batch follows at byte {}, so this is not a torn tail; nothing was \
                 truncated (restore from a backup, or move the WAL aside to open the store without these changes)",
                label, valid + i)));
        }
        Ok((records, valid as u64))
    }
}

/// The log file of `FileWal` and `NoWal`, in the store directory.
pub(super) const WAL_FILE: &str = "wal.log";

/// The store's write-ahead log: the record format and the backend that keeps its bytes. The store only hands it
/// records and tells it when compaction made the log redundant; framing, replay, torn tails and the backend calls
/// stay here. `last_batch`/`last_sync` feed group commit's adaptive gather.
pub(super) struct Wal { backend: Box<dyn WalBackend>, dir: PathBuf, last_batch: usize, last_sync: std::time::Duration }

impl Wal {
    /// Opens `backend` in `dir` (the store holds the lock) and replays it. Returns the log, its complete records, and
    /// whether a backend that is not durable replayed anything (the store must then compact and `reset` before any
    /// commit). A durable log loses its torn tail here, before anything is appended.
    pub(super) fn open(mut backend: Box<dyn WalBackend>, dir: &Path) -> std::io::Result<(Wal, Vec<Vec<DatasetChange>>, bool)> {
        backend.open(dir)?;
        let bytes = backend.replay()?;
        let mut wal = Wal { backend, dir: dir.to_path_buf(), last_batch: 0, last_sync: std::time::Duration::ZERO };
        let (records, valid_len) = format::parse_wal(&bytes, &wal.label())?;
        let durable = wal.backend.durable();
        if durable { wal.backend.truncate(valid_len)?; }
        Ok((wal, records, !durable && !bytes.is_empty()))
    }

    /// A log for a read-only store: never opened or written (no write path reaches it).
    pub(super) fn unopened(dir: &Path) -> Wal {
        Wal { backend: Box::new(NoWal::default()), dir: dir.to_path_buf(), last_batch: 0, last_sync: std::time::Duration::ZERO }
    }

    /// The complete records in `dir/wal.log`, read without changing anything: a torn tail is ignored and left in place
    /// (read-only open). Damage before a valid batch is `InvalidData`, as for a writer.
    pub(super) fn read_only_records(dir: &Path) -> std::io::Result<Vec<Vec<DatasetChange>>> {
        let path = dir.join(WAL_FILE);
        let bytes = match std::fs::read(&path) {
            Ok(b) => b,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Vec::new(),
            Err(e) => return Err(e),
        };
        Ok(format::parse_wal(&bytes, &path.display().to_string())?.0)
    }

    /// Records in the last batch written and how long its write and fsync took (group commit's gather target).
    pub(super) fn last_batch(&self) -> (usize, std::time::Duration) { (self.last_batch, self.last_sync) }
    #[cfg(test)]
    pub(super) fn set_last_batch(&mut self, records: usize, took: std::time::Duration) { (self.last_batch, self.last_sync) = (records, took) }

    /// Writes `buf` (`records` records, from `format::push_record`) as one batch and makes it durable. On error the
    /// batch may or may not be durable; the message says so and names the log.
    pub(super) fn write(&mut self, buf: &str, records: usize) -> std::io::Result<()> {
        let started = std::time::Instant::now();
        let batch = format::batch(buf);
        let written = fault::hit("wal-before-write")
            .and_then(|_| self.backend.append(&batch))
            .and_then(|_| fault::hit("wal-after-write"))
            .and_then(|_| self.backend.sync())
            .and_then(|_| fault::hit("wal-after-sync"));
        if let Err(e) = written {
            return Err(std::io::Error::new(e.kind(), format!(
                "appending to {} failed: {e}; the update is not acknowledged and may or may not be durable, and the \
                 store refuses writes until it is reopened", self.label())));
        }
        (self.last_batch, self.last_sync) = (records, started.elapsed());
        Ok(())
    }

    /// Compaction, after CURRENT names the new base durably: empties the log, or replaces it all-or-nothing with the
    /// one record `carried` (named graphs a base cannot hold), framed as a batch when the batch fence is up.
    pub(super) fn reset(&mut self, carried: Option<(&[DatasetChange], bool)>) -> std::io::Result<()> {
        let Some((rec, framed)) = carried else { return self.backend.reset() };
        let mut buf = String::new();
        format::push_record(&mut buf, rec);
        let first = if framed { format::batch(&buf) } else { buf.into_bytes() };
        self.backend.reset_with(&first)
    }

    /// How messages name the log: its path for `FileWal`, else the backend's name.
    fn label(&self) -> String {
        let name = self.backend.name();
        if name == "file" { self.dir.join(WAL_FILE).display().to_string() } else { format!("the {name} WAL") }
    }
}

/// Storage for the write-ahead log's bytes.
///
/// Contract (`tests::wal_backend_conformance` checks it):
/// - `open` is called once, after the store holds its directory lock and before any other call.
/// - `replay` returns every byte made durable by `sync` (or written by `reset_with`) since the last reset, in order. It
///   may also return bytes appended but never synced, or a torn tail: the store reads up to the last complete batch
///   and then calls `truncate` with that length before any `append`.
/// - `append` adds bytes after the current end; they need not be durable until `sync` returns.
/// - `truncate(len)` keeps the first `len` bytes `replay` returned, drops the rest and makes that durable.
/// - `reset` empties the log; `reset_with(first)` replaces its whole contents with `first`. Both are all-or-nothing
///   under a crash: until one returns, `replay` yields all previously synced bytes; once it returns, it yields nothing,
///   or exactly `first`. The store calls them only after CURRENT names the new base durably (compaction).
/// - `durable` false means the store never calls `append` or `sync`: commits are published without the log and
///   persist only at compaction. Such a backend needs a base format that holds named graphs (a disk base); the store
///   still replays what `replay` returns at open, then compacts and resets it before accepting a commit.
pub trait WalBackend: Send + Sync {
    /// Binds the backend to the store directory `dir` (the lock is held). Backends that keep their bytes elsewhere
    /// can ignore it.
    fn open(&mut self, dir: &Path) -> std::io::Result<()> { let _ = dir; Ok(()) }
    fn append(&mut self, batch: &[u8]) -> std::io::Result<()>;
    fn sync(&mut self) -> std::io::Result<()>;
    fn replay(&mut self) -> std::io::Result<Vec<u8>>;
    fn truncate(&mut self, len: u64) -> std::io::Result<()>;
    fn reset(&mut self) -> std::io::Result<()>;
    fn reset_with(&mut self, first: &[u8]) -> std::io::Result<()>;
    /// A short name for messages and reports (`file`, `off`).
    fn name(&self) -> &str;
    /// Whether an acknowledged commit is durable; see the contract above.
    fn durable(&self) -> bool { true }
}

/// The default WAL: `wal.log` in the store directory, appended and fsynced (`sync_data`) per group commit.
#[derive(Default)]
pub struct FileWal { dir: PathBuf, file: Option<File> }

impl FileWal {
    fn file(&mut self) -> std::io::Result<&mut File> {
        self.file.as_mut().ok_or_else(|| std::io::Error::other("FileWal used before open"))
    }
}

impl WalBackend for FileWal {
    fn open(&mut self, dir: &Path) -> std::io::Result<()> {
        self.dir = dir.to_path_buf();
        self.file = Some(OpenOptions::new().create(true).truncate(false).read(true).write(true).open(dir.join(WAL_FILE))?);
        Ok(())
    }
    fn append(&mut self, batch: &[u8]) -> std::io::Result<()> { self.file()?.write_all(batch) }
    fn sync(&mut self) -> std::io::Result<()> { self.file()?.sync_data() }
    fn replay(&mut self) -> std::io::Result<Vec<u8>> {
        let file = self.file()?;
        file.seek(SeekFrom::Start(0))?;
        let mut bytes = Vec::new();
        file.read_to_end(&mut bytes)?;
        Ok(bytes)
    }
    fn truncate(&mut self, len: u64) -> std::io::Result<()> {
        let file = self.file()?;
        file.set_len(len)?;
        file.sync_all()?;
        file.seek(SeekFrom::End(0)).map(|_| ())
    }
    fn reset(&mut self) -> std::io::Result<()> {
        let file = self.file()?;
        file.set_len(0)?;
        file.sync_all()?;
        fault::hit("compact-after-truncate")?;
        file.seek(SeekFrom::Start(0)).map(|_| ())
    }
    fn reset_with(&mut self, first: &[u8]) -> std::io::Result<()> {
        // This handle, positioned at its end, becomes the live log: after the rename it is `wal.log`.
        self.file = Some(replace_file(&self.dir, first)?);
        Ok(())
    }
    fn name(&self) -> &str { "file" }
}

/// The WAL turned off: commits never reach it (`durable` is false). At open it still replays an existing `wal.log`,
/// which the store then compacts and empties; it never creates the file.
#[derive(Default)]
pub struct NoWal { dir: PathBuf }


impl WalBackend for NoWal {
    fn open(&mut self, dir: &Path) -> std::io::Result<()> { self.dir = dir.to_path_buf(); Ok(()) }
    fn append(&mut self, _batch: &[u8]) -> std::io::Result<()> {
        Err(std::io::Error::new(std::io::ErrorKind::Unsupported, "the WAL is off"))
    }
    fn sync(&mut self) -> std::io::Result<()> { Ok(()) }
    fn replay(&mut self) -> std::io::Result<Vec<u8>> {
        match std::fs::read(self.dir.join(WAL_FILE)) {
            Ok(bytes) => Ok(bytes),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Vec::new()),
            Err(e) => Err(e),
        }
    }
    /// Never called (the store truncates only durable logs); open empties the whole log instead.
    fn truncate(&mut self, _len: u64) -> std::io::Result<()> { Ok(()) }
    fn reset(&mut self) -> std::io::Result<()> { empty_if_present(&self.dir.join(WAL_FILE)) }
    fn reset_with(&mut self, first: &[u8]) -> std::io::Result<()> { replace_file(&self.dir, first).map(|_| ()) }
    fn name(&self) -> &str { "off" }
    fn durable(&self) -> bool { false }
}

/// Atomically replaces `dir/wal.log` with `first`: write and fsync `wal.log.tmp`, rename it over the log, fsync the
/// directory. Returns the new log's handle, positioned at its end.
fn replace_file(dir: &Path, first: &[u8]) -> std::io::Result<File> {
    let tmp = dir.join("wal.log.tmp");
    let mut f = File::create(&tmp)?;
    f.write_all(first)?;
    f.sync_all()?;
    fault::hit("compact-after-wal-tmp")?;
    std::fs::rename(&tmp, dir.join(WAL_FILE))?;
    fault::hit("after-wal-rename")?;
    sync_dir(dir)?;
    Ok(f)
}

/// The shared `WalBackend` conformance suite, for backends in other crates (feature `wal-conformance`): call
/// `wal_backend_conformance` from a test with a closure that opens a fresh handle on the same log, as a reopen would.
#[cfg(any(test, feature = "wal-conformance"))]
pub mod conformance {
    use super::WalBackend;
    #[cfg(test)]
    use super::super::fault::{self, Mode};

    /// The `WalBackend` contract for a durable backend. `make` returns a fresh handle on the same log each time, as
    /// a reopen would.
    pub fn wal_backend_conformance(make: impl Fn() -> Box<dyn WalBackend>) {
        let name = make().name().to_string();
        assert!(!name.is_empty());
        let dir = std::env::temp_dir().join(format!("rdf-wal-conformance-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let reopen = || { let mut b = make(); b.open(&dir).unwrap(); b };
        let replayed = || reopen().replay().unwrap();

        let mut b = reopen();
        assert!(b.durable(), "{name}");
        assert_eq!(b.replay().unwrap(), b"", "{name}: a new log is empty");
        // Appended and synced bytes replay, in order, from a new handle.
        b.append(b"one").unwrap();
        b.append(b"two").unwrap();
        b.sync().unwrap();
        drop(b);
        assert_eq!(replayed(), b"onetwo", "{name}");
        // `truncate` keeps a prefix of what `replay` returned; appends continue after it.
        let mut b = reopen();
        assert_eq!(b.replay().unwrap(), b"onetwo");
        b.truncate(3).unwrap();
        b.append(b"three").unwrap();
        b.sync().unwrap();
        drop(b);
        assert_eq!(replayed(), b"onethree", "{name}: truncate then append");
        // A truncate to the full length (what every open does) changes nothing.
        let mut b = reopen();
        let len = b.replay().unwrap().len() as u64;
        b.truncate(len).unwrap();
        drop(b);
        assert_eq!(replayed(), b"onethree", "{name}");
        // `reset_with` is all-or-nothing under a failure inside it; only this crate's tests can inject one (FileWal's
        // fault points).
        #[cfg(test)]
        {
        // `reset_with` is all-or-nothing: a failure inside it (at FileWal's fault points; a backend without them
            // just succeeds) leaves either the old log or exactly `first`, never a mix.
            for point in ["compact-after-wal-tmp", "after-wal-rename"] {
                let mut b = reopen();
                b.replay().unwrap();
                fault::arm(point, Mode::NoSpace);
                let done = b.reset_with(b"first");
                fault::disarm();
                drop(b);
                let got = replayed();
                if done.is_ok() { assert_eq!(got, b"first", "{name} {point}") } else {
                    assert!(got == b"onethree" || got == b"first", "{name} {point}: {got:?}");
                }
                let mut b = reopen();
                b.replay().unwrap();
                b.reset_with(b"onethree").unwrap();
            }
        }
        // Before `reset` returns (here: never called) the log is whole; once it returns, it is empty.
        assert_eq!(replayed(), b"onethree", "{name}");
        let mut b = reopen();
        b.replay().unwrap();
        b.reset().unwrap();
        drop(b);
        assert_eq!(replayed(), b"", "{name}: reset empties");
        // After `reset_with`, exactly `first`, and appends follow it.
        let mut b = reopen();
        b.replay().unwrap();
        b.reset_with(b"first").unwrap();
        b.append(b"x").unwrap();
        b.sync().unwrap();
        drop(b);
        assert_eq!(replayed(), b"firstx", "{name}: reset_with then append");
        std::fs::remove_dir_all(dir).unwrap();
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::super::dataset_wal_tests::state;
    use super::conformance::wal_backend_conformance;
    use super::super::fault::{self, Mode};
    use super::super::{Change, NTriplesBase, Store, StoreOptions};
    use super::*;
    use crate::model::{DatasetChange, GraphTarget, Perm};
    use crate::storage::Snapshot;
    use std::sync::{Arc, Mutex};
    use triplelight_rdf::{Literal, NamedNode, Triple};

    /// An in-memory durable WAL: clones share one log, so a store dropped and reopened with a clone sees what the
    /// first one synced. A reopen (`replay`) loses bytes appended but never synced, as a crash would.
    #[derive(Clone, Default)]
    pub(crate) struct MemWal(Arc<Mutex<MemLog>>);
    #[derive(Default)]
    pub(crate) struct MemLog { bytes: Vec<u8>, synced: usize }

    impl WalBackend for MemWal {
        fn append(&mut self, batch: &[u8]) -> std::io::Result<()> { self.0.lock().unwrap().bytes.extend_from_slice(batch); Ok(()) }
        fn sync(&mut self) -> std::io::Result<()> { let mut l = self.0.lock().unwrap(); l.synced = l.bytes.len(); Ok(()) }
        fn replay(&mut self) -> std::io::Result<Vec<u8>> {
            let mut l = self.0.lock().unwrap();
            let synced = l.synced;
            l.bytes.truncate(synced);
            Ok(l.bytes.clone())
        }
        fn truncate(&mut self, len: u64) -> std::io::Result<()> {
            let mut l = self.0.lock().unwrap();
            l.bytes.truncate(len as usize);
            l.synced = l.bytes.len();
            Ok(())
        }
        fn reset(&mut self) -> std::io::Result<()> { *self.0.lock().unwrap() = MemLog::default(); Ok(()) }
        fn reset_with(&mut self, first: &[u8]) -> std::io::Result<()> {
            *self.0.lock().unwrap() = MemLog { bytes: first.to_vec(), synced: first.len() };
            Ok(())
        }
        fn name(&self) -> &str { "memory" }
    }

    #[test]
    fn file_wal_conforms() { wal_backend_conformance(|| -> Box<dyn WalBackend> { Box::new(FileWal::default()) }) }

    #[test]
    fn the_in_memory_wal_conforms() {
        let log = MemWal::default();
        wal_backend_conformance(move || -> Box<dyn WalBackend> { Box::new(log.clone()) });
    }

    #[test]
    fn no_wal_is_not_durable_and_never_appends() {
        let mut b = NoWal::default();
        assert!(!b.durable());
        assert!(b.append(b"x").is_err());
    }

    fn iri(s: &str) -> NamedNode { NamedNode::new(format!("http://ex/{s}")).unwrap() }
    fn t(k: u64) -> Triple { Triple::new(iri(&format!("s{k}")), iri("p"), Literal::new_simple_literal(k.to_string())) }

    /// The store's recovery and compaction crash windows on the in-memory durable backend, over an N-Triples base
    /// (so compaction carries named graphs through `reset_with`).
    #[test]
    fn store_crash_windows_on_an_in_memory_wal() {
        let named = |k: u64| DatasetChange::Quad(GraphTarget::Named(iri("g")), Change::Insert, t(k));
        for (case, carried) in [("default", false), ("named", true)] {
            let dir = std::env::temp_dir().join(format!("rdf-memwal-store-{case}-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            let log = MemWal::default();
            let open = || Store::open_with_options(&dir, None, Box::new(NTriplesBase { workers: 1 }), StoreOptions { wal: Box::new(log.clone()) }).unwrap();
            let store = open();
            store.commit(&[(Change::Insert, t(0)), (Change::Insert, t(1))]).unwrap();
            if carried { store.commit_dataset(&[named(2)]).unwrap(); }
            store.commit(&[(Change::Delete, t(0))]).unwrap();
            let want = state(&store.snapshot());
            drop(store);
            assert_eq!(state(&open().snapshot()), want, "{case}: commits replay");
            // A torn last batch and bytes never synced are dropped, and the log is cut back to its last batch.
            let len = log.0.lock().unwrap().bytes.len();
            { let mut l = log.0.lock().unwrap(); l.bytes.extend_from_slice(b"B 99 0000000000000000\n+ <x"); l.synced = l.bytes.len(); l.bytes.extend_from_slice(b"unsynced"); }
            assert_eq!(state(&open().snapshot()), want, "{case}: torn tail");
            assert_eq!(log.0.lock().unwrap().bytes.len(), len, "{case}: cut back");
            // Compaction fails after CURRENT switched but before the log is reset: the whole old log re-applies on
            // the new base.
            let store = open();
            fault::arm("current-after-rename", Mode::NoSpace);
            assert!(store.compact().is_err(), "{case}");
            fault::disarm();
            drop(store);
            assert_eq!(state(&open().snapshot()), want, "{case}: switched, old log");
            // With named graphs, fails right after `reset_with`: the new base and the carried record. Without, the
            // compaction succeeds and the log is empty.
            let store = open();
            if carried {
                *store.fail_at.lock().unwrap() = Some("after-wal-rename".to_string());
                assert!(store.compact().is_err(), "{case}");
            } else {
                store.compact().unwrap();
                assert!(log.0.lock().unwrap().bytes.is_empty(), "{case}: reset");
            }
            drop(store);
            let store = open();
            assert_eq!(state(&store.snapshot()), want, "{case}: after the reset");
            store.commit(&[(Change::Insert, t(9))]).unwrap();
            assert_eq!(store.snapshot().count(Perm::Spo, &[]).unwrap(), 2, "{case}");
            drop(store);
            let _ = std::fs::remove_dir_all(&dir);
        }
    }
}
