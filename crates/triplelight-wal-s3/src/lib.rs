//! A single-writer S3 implementation of TripleLight's opaque WAL backend.
//!
//! Each store needs a dedicated bucket prefix. The local store lock does not exclude a writer on
//! another machine. This v1 backend deliberately retains old generations after reset/truncate.

use opendal::{EntryMode, ErrorKind, Operator, blocking, options::WriteOptions, services};
use std::io;
use std::path::Path;
use std::sync::{Arc, OnceLock};
use tokio::runtime::Runtime;
use triplelight_storage::store::WalBackend;

/// OpenDAL's S3 builder, re-exported so a root `wal-s3` user can configure this backend.
pub use opendal::services::S3 as S3Builder;

const MARKER_MAGIC: &str = "TLWAL2:";
const INITIAL_GENERATION: &str = "initial";

#[derive(PartialEq, Eq)]
struct Head {
    generation: String,
    segments: u64,
}

/// A one-shot failure boundary for the optional MinIO crash tests.
#[cfg(feature = "wal-fault-injection")]
#[derive(Clone, Copy)]
pub enum FailurePoint {
    BeforeSegment,
    AfterSegment,
    BeforeHead,
    AfterHead,
}

/// The S3 WAL. Construct it with an OpenDAL S3 builder and a prefix owned by one store.
/// `open` still runs under TripleLight's local directory lock, but that lock is not distributed.
pub struct S3Wal {
    op: blocking::Operator,
    _runtime: Arc<Runtime>,
    prefix: String,
    generation: String,
    next_segment: u64,
    head_etag: Option<String>,
    pending: Vec<u8>,
    opened: bool,
    poisoned: bool,
    #[cfg(test)]
    allow_unconditional: bool,
    #[cfg(any(test, feature = "wal-fault-injection"))]
    fail_before_segment: bool,
    #[cfg(any(test, feature = "wal-fault-injection"))]
    fail_after_segment: bool,
    #[cfg(any(test, feature = "wal-fault-injection"))]
    fail_before_marker: bool,
    #[cfg(any(test, feature = "wal-fault-injection"))]
    fail_after_marker: bool,
}

impl S3Wal {
    /// Arm exactly one failure boundary in this handle. Only available in explicit test builds.
    #[cfg(feature = "wal-fault-injection")]
    pub fn fail_once(&mut self, point: FailurePoint) {
        match point {
            FailurePoint::BeforeSegment => self.fail_before_segment = true,
            FailurePoint::AfterSegment => self.fail_after_segment = true,
            FailurePoint::BeforeHead => self.fail_before_marker = true,
            FailurePoint::AfterHead => self.fail_after_marker = true,
        }
    }

    /// The builder holds the bucket, endpoint, region and credential configuration. This crate
    /// never logs or persists those values. `prefix` must be unique to this store and writer.
    pub fn new(builder: services::S3, prefix: &str) -> io::Result<Self> {
        // OpenDAL may reuse an HTTP transport across handles. Its dispatch
        // tasks must survive the first handle closing before a WAL reopen.
        static RUNTIME: OnceLock<Arc<Runtime>> = OnceLock::new();
        let runtime = if let Some(runtime) = RUNTIME.get() {
            runtime.clone()
        } else {
            let fresh = Arc::new(
                tokio::runtime::Builder::new_multi_thread()
                    .enable_all()
                    .build()?,
            );
            let _ = RUNTIME.set(fresh);
            RUNTIME.get().expect("S3 WAL runtime initialized").clone()
        };
        let _guard = runtime.enter();
        let op =
            blocking::Operator::new(Operator::new(builder).map_err(io_error)?).map_err(io_error)?;
        let cap = op.info().capability();
        if !cap.write_with_if_match || !cap.write_with_if_not_exists {
            return Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "S3 WAL requires conditional head writes (If-Match and If-Not-Exists)",
            ));
        }
        Self::from_blocking(op, runtime, prefix)
    }

    fn from_blocking(
        op: blocking::Operator,
        runtime: Arc<Runtime>,
        prefix: &str,
    ) -> io::Result<Self> {
        let prefix = normalized_prefix(prefix)?;
        Ok(Self {
            op,
            _runtime: runtime,
            prefix,
            generation: INITIAL_GENERATION.to_owned(),
            next_segment: 0,
            head_etag: None,
            pending: Vec::new(),
            opened: false,
            poisoned: false,
            #[cfg(test)]
            allow_unconditional: false,
            #[cfg(any(test, feature = "wal-fault-injection"))]
            fail_before_segment: false,
            #[cfg(any(test, feature = "wal-fault-injection"))]
            fail_after_segment: false,
            #[cfg(any(test, feature = "wal-fault-injection"))]
            fail_before_marker: false,
            #[cfg(any(test, feature = "wal-fault-injection"))]
            fail_after_marker: false,
        })
    }

    fn ready(&self) -> io::Result<()> {
        if !self.opened {
            return Err(io::Error::other("S3Wal used before open"));
        }
        if self.poisoned {
            return Err(io::Error::other(
                "S3Wal state uncertain; reopen before writing",
            ));
        }
        Ok(())
    }

    fn marker_key(&self) -> String {
        format!("{}active", self.prefix)
    }
    fn generation_prefix(&self, generation: &str) -> String {
        format!("{}generations/{generation}/", self.prefix)
    }
    fn segment_key(&self, generation: &str, number: u64) -> String {
        format!("{}{:020}", self.generation_prefix(generation), number)
    }

    fn read_head(&self) -> io::Result<Head> {
        let bytes = match self.op.read(&self.marker_key()) {
            Ok(bytes) => bytes.to_vec(),
            Err(e) if e.kind() == ErrorKind::NotFound => {
                return Ok(Head {
                    generation: INITIAL_GENERATION.to_owned(),
                    segments: 0,
                });
            }
            Err(e) => return Err(io_error(e)),
        };
        let text = std::str::from_utf8(&bytes).map_err(|_| invalid("invalid WAL marker UTF-8"))?;
        let body = text
            .strip_prefix(MARKER_MAGIC)
            .and_then(|s| s.strip_suffix('\n'))
            .ok_or_else(|| invalid("invalid WAL marker format"))?;
        let (generation, count) = body
            .split_once(':')
            .ok_or_else(|| invalid("invalid WAL marker fields"))?;
        if !valid_generation(generation) {
            return Err(invalid("invalid WAL generation ID"));
        }
        let segments = count
            .parse::<u64>()
            .map_err(|_| invalid("invalid WAL segment count"))?;
        if count != segments.to_string() {
            return Err(invalid("noncanonical WAL segment count"));
        }
        Ok(Head {
            generation: generation.to_owned(),
            segments,
        })
    }

    fn read_head_etag(&self) -> io::Result<Option<String>> {
        match self.op.stat(&self.marker_key()) {
            Ok(meta) => meta
                .etag()
                .map(str::to_owned)
                .ok_or_else(|| invalid("WAL head has no ETag"))
                .map(Some),
            Err(e) if e.kind() == ErrorKind::NotFound => Ok(None),
            Err(e) => Err(io_error(e)),
        }
    }

    fn segment_keys(&self, generation: &str, committed: u64) -> io::Result<Vec<String>> {
        let prefix = self.generation_prefix(generation);
        let mut numbers = Vec::new();
        for entry in self.op.list(&prefix).map_err(io_error)? {
            let path = entry.path();
            if path == prefix && entry.metadata().mode() == EntryMode::DIR {
                continue;
            }
            let name = path
                .strip_prefix(&prefix)
                .ok_or_else(|| invalid("WAL segment outside generation"))?;
            if entry.metadata().mode() != EntryMode::FILE
                || name.len() != 20
                || !name.bytes().all(|b| b.is_ascii_digit())
            {
                return Err(invalid("invalid WAL segment name"));
            }
            let number = name
                .parse::<u64>()
                .map_err(|_| invalid("WAL segment number overflow"))?;
            numbers.push(number);
        }
        numbers.sort_unstable();
        // A segment staged before a failed head PUT is an uncommitted tail and may be overwritten.
        numbers.retain(|&number| number < committed);
        for (expected, &number) in numbers.iter().enumerate() {
            if number != expected as u64 {
                return Err(invalid("missing or duplicate WAL segment"));
            }
        }
        if numbers.len() as u64 != committed {
            return Err(invalid("missing committed WAL segment"));
        }
        Ok(numbers
            .into_iter()
            .map(|n| self.segment_key(generation, n))
            .collect())
    }

    fn read_active(&self) -> io::Result<Vec<u8>> {
        let head = self.read_head()?;
        if head.generation != self.generation || head.segments != self.next_segment {
            return Err(invalid("WAL head changed behind this writer"));
        }
        let mut bytes = Vec::new();
        for key in self.segment_keys(&head.generation, head.segments)? {
            let segment = self.op.read(&key).map_err(io_error)?;
            bytes.extend_from_slice(&segment.to_vec());
        }
        Ok(bytes)
    }

    fn put_head(&mut self, generation: &str, segments: u64) -> io::Result<()> {
        let marker = format!("{MARKER_MAGIC}{generation}:{segments}\n");
        #[cfg(test)]
        let result = if self.allow_unconditional {
            self.op.write(&self.marker_key(), marker.into_bytes())
        } else {
            self.op.write_options(
                &self.marker_key(),
                marker.into_bytes(),
                WriteOptions {
                    if_match: self.head_etag.clone(),
                    if_not_exists: self.head_etag.is_none(),
                    ..Default::default()
                },
            )
        };
        #[cfg(not(test))]
        let result = self.op.write_options(
            &self.marker_key(),
            marker.into_bytes(),
            WriteOptions {
                if_match: self.head_etag.clone(),
                if_not_exists: self.head_etag.is_none(),
                ..Default::default()
            },
        );
        if let Err(write_error) = result {
            match self.read_head() {
                Ok(head) if head.generation == generation && head.segments == segments => {}
                Ok(head)
                    if head.generation == self.generation && head.segments == self.next_segment =>
                {
                    self.poisoned = true;
                    return Err(io_error(write_error));
                }
                _ => {
                    self.poisoned = true;
                    return Err(invalid("WAL marker outcome uncertain; reopen required"));
                }
            }
        }
        #[cfg(test)]
        if self.allow_unconditional {
            return Ok(());
        }
        self.head_etag = match self.read_head_etag() {
            Ok(Some(etag)) => Some(etag),
            Ok(None) => {
                self.poisoned = true;
                return Err(invalid("committed WAL head disappeared"));
            }
            Err(error) => {
                self.poisoned = true;
                return Err(error);
            }
        };
        match self.read_head() {
            Ok(head)
                if head
                    == (Head {
                        generation: generation.to_owned(),
                        segments,
                    }) => {}
            _ => {
                self.poisoned = true;
                return Err(invalid("WAL head changed after PUT"));
            }
        }
        Ok(())
    }

    // A failed PUT can have committed remotely. Treat an exact matching object as success;
    // otherwise leave the buffer untouched so a retry writes the same bytes at the same key.
    fn put_segment(&self, key: &str, bytes: &[u8]) -> io::Result<()> {
        match self.op.write(key, bytes.to_vec()) {
            Ok(_) => Ok(()),
            Err(write_error) => match self.op.read(key) {
                Ok(got) if got.to_vec().as_slice() == bytes => Ok(()),
                Ok(_) => Err(invalid("WAL segment differs after failed PUT")),
                Err(read_error) if read_error.kind() == ErrorKind::NotFound => {
                    Err(io_error(write_error))
                }
                Err(read_error) => Err(io_error(read_error)),
            },
        }
    }

    fn switch_generation(&mut self, first: &[u8]) -> io::Result<()> {
        self.ready()?;
        let mut random = [0u8; 16];
        getrandom::fill(&mut random)
            .map_err(|_| io::Error::other("WAL generation entropy unavailable"))?;
        let generation: String = random.iter().map(|byte| format!("{byte:02x}")).collect();
        // A collision, even with an orphan from an earlier failed marker PUT, must never be reused.
        if !self
            .op
            .list(&self.generation_prefix(&generation))
            .map_err(io_error)?
            .is_empty()
        {
            return Err(invalid("WAL generation collision"));
        }
        if !first.is_empty() {
            self.put_segment(&self.segment_key(&generation, 0), first)?;
        }
        #[cfg(any(test, feature = "wal-fault-injection"))]
        if std::mem::take(&mut self.fail_before_marker) {
            return Err(io::Error::other("injected failure before marker PUT"));
        }
        self.put_head(&generation, u64::from(!first.is_empty()))?;
        self.generation = generation;
        self.next_segment = u64::from(!first.is_empty());
        self.pending.clear();
        #[cfg(any(test, feature = "wal-fault-injection"))]
        if std::mem::take(&mut self.fail_after_marker) {
            return Err(io::Error::other("injected failure after marker PUT"));
        }
        Ok(())
    }
}

impl WalBackend for S3Wal {
    fn open(&mut self, _dir: &Path) -> io::Result<()> {
        if self.opened {
            return Err(io::Error::other("S3Wal opened twice"));
        }
        let head = self.read_head()?;
        self.segment_keys(&head.generation, head.segments)?;
        #[cfg(test)]
        if !self.allow_unconditional {
            self.head_etag = self.read_head_etag()?;
        }
        #[cfg(not(test))]
        {
            self.head_etag = self.read_head_etag()?;
        }
        if self.read_head()? != head {
            return Err(invalid("WAL head changed during open"));
        }
        self.generation = head.generation;
        self.next_segment = head.segments;
        self.opened = true;
        Ok(())
    }

    fn append(&mut self, batch: &[u8]) -> io::Result<()> {
        self.ready()?;
        self.pending.extend_from_slice(batch);
        Ok(())
    }

    fn sync(&mut self) -> io::Result<()> {
        self.ready()?;
        if self.pending.is_empty() {
            return Ok(());
        }
        let key = self.segment_key(&self.generation, self.next_segment);
        #[cfg(any(test, feature = "wal-fault-injection"))]
        if std::mem::take(&mut self.fail_before_segment) {
            return Err(io::Error::other("injected failure before segment PUT"));
        }
        if let Err(error) = self.put_segment(&key, &self.pending) {
            // A failed PUT has an uncertain remote outcome; a fresh handle must inspect it.
            self.poisoned = true;
            return Err(error);
        }
        #[cfg(any(test, feature = "wal-fault-injection"))]
        if std::mem::take(&mut self.fail_after_segment) {
            return Err(io::Error::other("injected failure after segment PUT"));
        }
        let next = self
            .next_segment
            .checked_add(1)
            .ok_or_else(|| invalid("WAL segment number overflow"))?;
        let generation = self.generation.clone();
        #[cfg(any(test, feature = "wal-fault-injection"))]
        if std::mem::take(&mut self.fail_before_marker) {
            return Err(io::Error::other("injected failure before head PUT"));
        }
        self.put_head(&generation, next)?;
        self.next_segment = next;
        self.pending.clear();
        #[cfg(any(test, feature = "wal-fault-injection"))]
        if std::mem::take(&mut self.fail_after_marker) {
            return Err(io::Error::other("injected failure after head PUT"));
        }
        Ok(())
    }

    fn replay(&mut self) -> io::Result<Vec<u8>> {
        self.ready()?;
        self.read_active()
    }

    fn truncate(&mut self, len: u64) -> io::Result<()> {
        self.ready()?;
        let current = self.read_active()?;
        let keep = usize::try_from(len).map_err(|_| invalid("WAL truncate length overflow"))?;
        if keep > current.len() {
            return Err(invalid("WAL truncate exceeds replay length"));
        }
        if keep == current.len() {
            self.pending.clear();
            return Ok(());
        }
        self.switch_generation(&current[..keep])
    }

    fn reset(&mut self) -> io::Result<()> {
        self.switch_generation(&[])
    }
    fn reset_with(&mut self, first: &[u8]) -> io::Result<()> {
        self.switch_generation(first)
    }
    fn name(&self) -> &str {
        "s3"
    }
}

fn normalized_prefix(prefix: &str) -> io::Result<String> {
    let trimmed = prefix.trim_matches('/');
    if trimmed.is_empty()
        || trimmed
            .split('/')
            .any(|part| part.is_empty() || part == "." || part == "..")
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "S3 WAL needs a dedicated, valid prefix",
        ));
    }
    Ok(format!("{trimmed}/"))
}

fn valid_generation(value: &str) -> bool {
    value == INITIAL_GENERATION
        || (value.len() == 32
            && value
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)))
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}
fn io_error(error: impl std::error::Error + Send + Sync + 'static) -> io::Error {
    io::Error::other(error)
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight_core::model::{DatasetChange, GraphTarget};
    use triplelight_core::storage::{DatasetView, Snapshot};
    use triplelight_rdf::{Literal, NamedNode, Triple};
    use triplelight_storage::store::wal_conformance::wal_backend_conformance;
    use triplelight_storage::store::{Change, NTriplesBase, Store, StoreOptions};

    fn memory() -> (blocking::Operator, Arc<Runtime>) {
        let runtime = Arc::new(
            tokio::runtime::Builder::new_multi_thread()
                .enable_all()
                .build()
                .unwrap(),
        );
        let op = {
            let _guard = runtime.enter();
            blocking::Operator::new(Operator::new(services::Memory::default()).unwrap()).unwrap()
        };
        (op, runtime)
    }

    fn opened(op: &blocking::Operator, runtime: &Arc<Runtime>, prefix: &str) -> S3Wal {
        let mut wal = S3Wal::from_blocking(op.clone(), runtime.clone(), prefix).unwrap();
        wal.allow_unconditional = true;
        wal.open(Path::new("/unused-local-store-lock")).unwrap();
        wal
    }

    #[test]
    fn shared_contract() {
        let (op, runtime) = memory();
        wal_backend_conformance(|| {
            let mut wal = S3Wal::from_blocking(op.clone(), runtime.clone(), "conformance").unwrap();
            wal.allow_unconditional = true;
            Box::new(wal)
        });
    }

    #[test]
    fn segment_and_head_failure_boundaries() {
        let (op, runtime) = memory();
        let mut wal = opened(&op, &runtime, "fail-sync");
        wal.append(b"old").unwrap();
        wal.sync().unwrap();
        for point in 0..4 {
            let mut trial = opened(&op, &runtime, "fail-sync");
            trial.append(b"new").unwrap();
            match point {
                0 => trial.fail_before_segment = true,
                1 => trial.fail_after_segment = true,
                2 => trial.fail_before_marker = true,
                _ => trial.fail_after_marker = true,
            }
            assert!(trial.sync().is_err());
            drop(trial);
            let mut reopened = opened(&op, &runtime, "fail-sync");
            let got = reopened.replay().unwrap();
            assert!(got == b"old" || got == b"oldnew", "point {point}: {got:?}");
            reopened.reset_with(b"old").unwrap();
        }
    }

    #[test]
    fn reset_and_truncate_are_atomic_at_head() {
        let (op, runtime) = memory();
        let mut wal = opened(&op, &runtime, "fail-reset");
        wal.append(b"original").unwrap();
        wal.sync().unwrap();
        wal.fail_before_marker = true;
        assert!(wal.reset_with(b"replacement").is_err());
        assert_eq!(
            opened(&op, &runtime, "fail-reset").replay().unwrap(),
            b"original"
        );

        let mut wal = opened(&op, &runtime, "fail-reset");
        wal.fail_after_marker = true;
        assert!(wal.truncate(3).is_err());
        assert_eq!(
            opened(&op, &runtime, "fail-reset").replay().unwrap(),
            b"ori"
        );
        let mut wal = opened(&op, &runtime, "fail-reset");
        wal.fail_before_marker = true;
        assert!(wal.reset().is_err());
        assert_eq!(
            opened(&op, &runtime, "fail-reset").replay().unwrap(),
            b"ori"
        );
    }

    #[test]
    fn missing_committed_segment_and_bad_head_fail_closed() {
        let (op, runtime) = memory();
        let mut wal = opened(&op, &runtime, "corrupt");
        wal.append(b"bytes").unwrap();
        wal.sync().unwrap();
        op.delete(&wal.segment_key(INITIAL_GENERATION, 0)).unwrap();
        assert!(opened_error(&op, &runtime, "corrupt"));

        op.write("corrupt/active", b"not-a-head".to_vec()).unwrap();
        assert!(opened_error(&op, &runtime, "corrupt"));
    }

    fn opened_error(op: &blocking::Operator, runtime: &Arc<Runtime>, prefix: &str) -> bool {
        let mut wal = S3Wal::from_blocking(op.clone(), runtime.clone(), prefix).unwrap();
        wal.allow_unconditional = true;
        wal.open(Path::new("/unused-local-store-lock")).is_err()
    }

    #[test]
    fn store_commit_reopen_and_named_graph_compaction() {
        let (op, runtime) = memory();
        let dir = std::env::temp_dir().join(format!("rdf-s3-wal-store-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let open = || {
            let mut wal = S3Wal::from_blocking(op.clone(), runtime.clone(), "store-level").unwrap();
            wal.allow_unconditional = true;
            Store::open_with_options(
                &dir,
                None,
                Box::new(NTriplesBase { workers: 1 }),
                StoreOptions { wal: Box::new(wal) },
            )
            .unwrap()
        };
        let iri = |name: &str| NamedNode::new(format!("urn:s3:{name}")).unwrap();
        let triple = Triple::new(
            iri("subject"),
            iri("predicate"),
            Literal::new_simple_literal("value"),
        );
        let store = open();
        store
            .commit_dataset(&[
                DatasetChange::Quad(GraphTarget::Default, Change::Insert, triple.clone()),
                DatasetChange::Quad(GraphTarget::Named(iri("graph")), Change::Insert, triple),
            ])
            .unwrap();
        assert_eq!(
            store
                .snapshot()
                .count(triplelight_core::model::Perm::Spo, &[])
                .unwrap(),
            1
        );
        assert_eq!(store.snapshot().graph_names().unwrap().len(), 1);
        drop(store);
        let store = open();
        assert_eq!(store.snapshot().graph_names().unwrap().len(), 1);
        store.compact().unwrap(); // NTriplesBase carries the named graph through reset_with.
        drop(store);
        let store = open();
        assert_eq!(
            store
                .snapshot()
                .count(triplelight_core::model::Perm::Spo, &[])
                .unwrap(),
            1
        );
        assert_eq!(store.snapshot().graph_names().unwrap().len(), 1);
        drop(store);
        std::fs::remove_dir_all(dir).unwrap();
    }
}
