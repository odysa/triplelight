//! Precomputed views (#192): storage-side support. A view is exact for the base it was built from; version 1 uses it
//! only while the query's snapshot has no change to any predicate the view reads (`Overlay::touches_predicate`),
//! otherwise the query takes the base plan. See `deliverables/views192/STORAGE.md` for the full design.

use std::collections::HashMap;
use std::io::{self, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};

use sha2::{Digest, Sha256};
use triplelight_core::memory::Reservation;
use triplelight_core::model::{Perm, TermId};
use triplelight_core::storage::Snapshot;

use crate::block_codec::crc32c::{crc32c, crc32c_append};

const MANIFEST_MAGIC: &[u8; 8] = b"RDFVWM01";
const ROWS_MAGIC: &[u8; 8] = b"RDFVWR01";
const MANIFEST_FILE: &str = "MANIFEST";
/// The buffer `verify_rows` streams a rows file through (a multiple of a row's 16 bytes); `load_view` holds it in the
/// memory budget while it verifies.
pub const VERIFY_BUFFER_BYTES: usize = 64 << 10;
const ROWS_FILE: &str = "rows";

/// What a stored view says about itself (`base-N/views/<id>/MANIFEST`). Everything a matcher must check before using
/// the view is here: the definition, the base and regime it was built for, the predicates it reads, and the scalars.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ViewManifest {
    /// The logical definition hash (canonical IRIs, constants, roles and equality topology; the planner computes it).
    pub definition: [u8; 32],
    /// The base it was built from: sha256 of that base directory's MANIFEST (`base_identity`).
    pub base: [u8; 32],
    /// The entailment regime and dataset it was built under (e.g. `simple`, `default`): a query under another regime
    /// or dataset must not use it.
    pub entailment: String,
    pub dataset: String,
    /// Predicates its patterns read, `rdf:type` included: any write to one makes the view ineligible (version 1).
    pub predicates: Vec<TermId>,
    /// Rows (positive keys), the sum of their witness counts, build wall time and bytes on disk.
    pub rows: u64,
    pub total_witnesses: u64,
    pub build_ms: u64,
    pub disk_bytes: u64,
    rows_crc: u32,
}

/// The identity a view is bound to: sha256 of the base directory's MANIFEST (immutable for that base).
pub fn base_identity(base_dir: &Path) -> io::Result<[u8; 32]> {
    Ok(Sha256::digest(std::fs::read(base_dir.join("MANIFEST"))?).into())
}

/// Writes a view into `dir` (created; an existing one is replaced only once the new one is complete): `rows` sorted by
/// key with positive counts, the scalars derived from them. Fails, writing nothing visible, on unsorted or zero rows or
/// a count overflow.
#[allow(clippy::too_many_arguments)]
pub fn write_view(
    dir: &Path, definition: [u8; 32], base: [u8; 32], entailment: &str, dataset: &str, predicates: &[TermId],
    rows: &[(TermId, u64)], build_ms: u64,
) -> io::Result<ViewManifest> {
    let bad = |m: &str| io::Error::new(io::ErrorKind::InvalidInput, format!("view not written: {m}"));
    if rows.windows(2).any(|w| w[0].0 >= w[1].0) { return Err(bad("rows not strictly sorted by key")) }
    if rows.iter().any(|r| r.1 == 0) { return Err(bad("a row with no witnesses")) }
    let total = rows.iter().try_fold(0u64, |a, r| a.checked_add(r.1)).ok_or_else(|| bad("witness count overflow"))?;
    let mut body = Vec::with_capacity(16 + rows.len() * 16);
    body.extend_from_slice(ROWS_MAGIC);
    body.extend_from_slice(&(rows.len() as u64).to_le_bytes());
    for (x, n) in rows { body.extend_from_slice(&x.0.to_le_bytes()); body.extend_from_slice(&n.to_le_bytes()); }
    let rows_crc = crc32c(&body);
    body.extend_from_slice(&rows_crc.to_le_bytes());
    let mut manifest = ViewManifest {
        definition, base, entailment: entailment.into(), dataset: dataset.into(), predicates: predicates.to_vec(),
        rows: rows.len() as u64, total_witnesses: total, build_ms, disk_bytes: 0, rows_crc,
    };
    let tmp = dir.with_extension("tmp");
    let _ = std::fs::remove_dir_all(&tmp);
    std::fs::create_dir_all(&tmp)?;
    write_synced(&tmp.join(ROWS_FILE), &body)?;
    manifest.disk_bytes = body.len() as u64 + manifest.encode().len() as u64;
    write_synced(&tmp.join(MANIFEST_FILE), &manifest.encode())?;
    let _ = std::fs::remove_dir_all(dir);
    std::fs::rename(&tmp, dir)?;
    if let Some(parent) = dir.parent() { super::sync_dir(parent)? }
    Ok(manifest)
}

fn write_synced(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let mut f = std::fs::File::create(path)?;
    f.write_all(bytes)?;
    f.sync_all()
}

impl ViewManifest {
    /// `COUNT(DISTINCT ?x)` over the view's pattern: the number of keys with a witness.
    pub fn positive_keys(&self) -> u64 { self.rows }

    fn encode(&self) -> Vec<u8> {
        let mut b = Vec::new();
        b.extend_from_slice(MANIFEST_MAGIC);
        b.extend_from_slice(&self.definition);
        b.extend_from_slice(&self.base);
        for s in [&self.entailment, &self.dataset] { b.extend_from_slice(&(s.len() as u32).to_le_bytes()); b.extend_from_slice(s.as_bytes()); }
        b.extend_from_slice(&(self.predicates.len() as u32).to_le_bytes());
        for p in &self.predicates { b.extend_from_slice(&p.0.to_le_bytes()); }
        for v in [self.rows, self.total_witnesses, self.build_ms, self.disk_bytes] { b.extend_from_slice(&v.to_le_bytes()); }
        b.extend_from_slice(&self.rows_crc.to_le_bytes());
        let crc = crc32c(&b);
        b.extend_from_slice(&crc.to_le_bytes());
        b
    }

    /// Opens the view in `dir` for the base whose identity is `base`: metadata only (the manifest, checksummed, holds
    /// both scalars), so opening costs one small read whatever the view's size. `Err` says why the view cannot be used
    /// (unreadable, corrupt, built for another base); the caller then takes the base plan. Rows are checked separately
    /// (`verify_rows`) before anything reads them.
    pub fn open(dir: &Path, base: &[u8; 32]) -> Result<Self, String> {
        let bytes = std::fs::read(dir.join(MANIFEST_FILE)).map_err(|e| format!("manifest unreadable: {e}"))?;
        let m = Self::decode(&bytes).ok_or("manifest corrupt")?;
        if &m.base != base { return Err("built for another base".into()) }
        Ok(m)
    }

    /// Checks the rows file against this manifest: its length, row count, checksum, and that its witness counts sum to
    /// `total_witnesses`. Streams the file in 64 KiB pieces, so checking a view of any size holds 64 KiB, not the table.
    /// For a view's first load (`Store::load_view`) and for keyed reads.
    pub fn verify_rows(&self, dir: &Path) -> Result<(), String> {
        use std::io::Read;
        let corrupt = || "rows corrupt".to_string();
        let mut file = std::fs::File::open(dir.join(ROWS_FILE)).map_err(|e| format!("rows unreadable: {e}"))?;
        let len = file.metadata().map_err(|e| format!("rows unreadable: {e}"))?.len();
        let body = self.rows.checked_mul(16).ok_or_else(corrupt)?;
        if len != 20 + body { return Err(corrupt()) }
        let mut header = [0u8; 16];
        file.read_exact(&mut header).map_err(|_| corrupt())?;
        if &header[..8] != ROWS_MAGIC || u64::from_le_bytes(header[8..].try_into().unwrap()) != self.rows { return Err(corrupt()) }
        let (mut crc, mut sum, mut left) = (crc32c(&header), Some(0u64), body);
        let mut buf = vec![0u8; VERIFY_BUFFER_BYTES];
        while left > 0 {
            let n = VERIFY_BUFFER_BYTES.min(left as usize);
            file.read_exact(&mut buf[..n]).map_err(|_| corrupt())?;
            crc = crc32c_append(crc, &buf[..n]);
            for row in buf[..n].as_chunks::<16>().0 {
                sum = sum.and_then(|s| s.checked_add(u64::from_le_bytes(row[8..].try_into().unwrap())));
            }
            left -= n as u64;
        }
        let mut trailer = [0u8; 4];
        file.read_exact(&mut trailer).map_err(|_| corrupt())?;
        if crc != self.rows_crc || u32::from_le_bytes(trailer) != self.rows_crc { return Err(corrupt()) }
        if sum != Some(self.total_witnesses) { return Err("scalars disagree with rows".into()) }
        Ok(())
    }

    fn decode(b: &[u8]) -> Option<Self> {
        let (body, crc) = b.split_at(b.len().checked_sub(4)?);
        if crc32c(body).to_le_bytes() != crc || body.get(..8)? != MANIFEST_MAGIC { return None }
        let mut at = 8;
        let mut take = |n: usize| { let s = body.get(at..at + n)?; at += n; Some(s) };
        let definition = take(32)?.try_into().ok()?;
        let base = take(32)?.try_into().ok()?;
        let mut text = || { let n = u32::from_le_bytes(take(4)?.try_into().ok()?) as usize; String::from_utf8(take(n)?.to_vec()).ok() };
        let (entailment, dataset) = (text()?, text()?);
        let n = u32::from_le_bytes(take(4)?.try_into().ok()?) as usize;
        let predicates = (0..n).map(|_| Some(TermId(u64::from_le_bytes(take(8)?.try_into().ok()?)))).collect::<Option<Vec<_>>>()?;
        let mut num = || Some(u64::from_le_bytes(take(8)?.try_into().ok()?));
        let (rows, total_witnesses, build_ms, disk_bytes) = (num()?, num()?, num()?, num()?);
        let rows_crc = u32::from_le_bytes(take(4)?.try_into().ok()?);
        (at == body.len()).then_some(ViewManifest { definition, base, entailment, dataset, predicates, rows, total_witnesses, build_ms, disk_bytes, rows_crc })
    }
}

/// Builds the declared views for one immutable base (in `base_dir`, whose identity they bind), writing each under
/// `views_dir/<id>/` (`write_view`). Installed by the crate that holds the view registry and the executor
/// (`Store::set_view_builder`). It runs without the store's locks on an explicit build, but inside compaction.
pub trait ViewBuilder: Send + Sync {
    fn build_views(&self, base_dir: &Path, views_dir: &Path, base: &Arc<dyn Snapshot>) -> io::Result<()>;
}

static VIEW_BUILDS_FAILED: AtomicU64 = AtomicU64::new(0);
/// View builds that failed (compaction or explicit), process-wide: their bases serve without those views.
pub fn view_builds_failed() -> u64 { VIEW_BUILDS_FAILED.load(Ordering::Relaxed) }

/// Why `Store::load_view` did not load a view: the query then takes the base plan, reporting the reason.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ViewRefusal {
    /// The memory budget cannot hold the view's bytes now (caches already gave back what they could).
    MemoryBudget { requested: usize, available: usize },
    /// The view is missing, corrupt, built for another base, or its base cannot be read.
    Unavailable(String),
    /// The query's snapshot has writes newer than the base to `predicate`, which the view reads.
    Stale { predicate: TermId },
}

impl std::fmt::Display for ViewRefusal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ViewRefusal::MemoryBudget { requested, available } => {
                write!(f, "view metadata over the memory budget ({requested} bytes, {available} available)")
            }
            ViewRefusal::Unavailable(why) => write!(f, "view unavailable: {why}"),
            ViewRefusal::Stale { predicate } => write!(f, "view stale: predicate {} written since its base", predicate.0),
        }
    }
}

/// A view loaded for one base generation: its manifest, with its rows verified once, held in the memory budget.
/// An explicit rebuild of the same generation can replace the rows file on disk, so a holder may rely on its
/// manifest's scalars only; a keyed read of rows must check them against this manifest (`verify_rows`, or the
/// file kept open from the load) before using them.
pub struct LoadedView {
    pub manifest: ViewManifest,
    _resident: Reservation,
}

/// A store's view builder and the views loaded for its current base.
#[derive(Default)]
pub(crate) struct Views {
    builder: RwLock<Option<Arc<dyn ViewBuilder>>>,
    loaded: Mutex<HashMap<(u64, String), Arc<LoadedView>>>,
    /// Counts view builds, so caches of views loaded before a rebuild (range views) can tell they are stale.
    epoch: Mutex<u64>,
}
impl Views {
    /// Pins the view-build epoch: a rebuild holds it from moving its files into the base until it has counted itself,
    /// and a range-view load holds it from reading the epoch until it has cached what it loaded, so no load from
    /// before a rebuild is ever cached or served under the epoch after it.
    pub(super) fn pin_epoch(&self) -> std::sync::MutexGuard<'_, u64> { self.epoch.lock().unwrap_or_else(|e| e.into_inner()) }
    /// Whether the epoch is free right now (tests): takes and releases it if so.
    #[cfg(test)]
    pub(super) fn pin_epoch_try(&self) -> bool { self.epoch.try_lock().is_ok() }

    fn set_builder(&self, builder: Option<Arc<dyn ViewBuilder>>) {
        *self.builder.write().unwrap_or_else(|e| e.into_inner()) = builder;
    }

    /// Runs the installed builder for base `dir` into `views_dir`; `None` when no builder is installed.
    fn build(&self, dir: &Path, views_dir: &Path, base: &Arc<dyn Snapshot>) -> Option<io::Result<()>> {
        let builder = self.builder.read().unwrap_or_else(|e| e.into_inner()).clone()?;
        Some(builder.build_views(dir, views_dir, base))
    }

    /// Drops what was loaded for `generation` (its views were rebuilt).
    fn forget(&self, generation: u64) {
        self.loaded.lock().unwrap_or_else(|e| e.into_inner()).retain(|(g, _), _| *g != generation);
    }

    /// View `id` of `generation` from the cache, or opened by `open` and cached. Views of other generations are
    /// dropped, and the cache stays locked while `open` runs, so one view is never opened twice.
    fn load(&self, generation: u64, id: &str, open: impl FnOnce() -> Result<Arc<LoadedView>, ViewRefusal>) -> Result<Arc<LoadedView>, ViewRefusal> {
        let mut loaded = self.loaded.lock().unwrap_or_else(|e| e.into_inner());
        loaded.retain(|(g, _), _| *g == generation);
        if let Some(view) = loaded.get(&(generation, id.to_string())) { return Ok(Arc::clone(view)) }
        let view = open()?;
        loaded.insert((generation, id.to_string()), Arc::clone(&view));
        Ok(view)
    }
}

/// Where a test can pause a store's range-view load or view rebuild (tests only; keyed by the store's directory, so
/// tests running beside each other never pause one another).
#[cfg(test)]
#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Pause { LoadPinned, RebuildBeforeMove }
#[cfg(test)]
type PauseHook = (std::path::PathBuf, Pause, Arc<dyn Fn() + Send + Sync>);
#[cfg(test)]
pub(super) static PAUSES: Mutex<Vec<PauseHook>> = Mutex::new(Vec::new());
/// Runs the hook a test set for this store and point, if any.
#[cfg(test)]
pub(super) fn pause(dir: &Path, at: Pause) {
    let hook = PAUSES.lock().unwrap().iter().find(|(d, p, _)| d == dir && *p == at).map(|(_, _, f)| Arc::clone(f));
    if let Some(hook) = hook { hook() }
}

impl super::Store {
    /// Installs (or with `None` removes) the builder compaction runs on every new base; default none.
    pub fn set_view_builder(&self, builder: Option<Arc<dyn ViewBuilder>>) {
        self.views.set_builder(builder);
    }

    /// Builds the declared views for base `dir` (the new base inside compaction, before CURRENT switches, or the
    /// current one on `build_views`). A failure is counted and logged and leaves the base without the view.
    pub(super) fn build_views_for(&self, dir: &Path, views_dir: &Path, base: &Arc<dyn Snapshot>) {
        if let Some(Err(e)) = self.views.build(dir, views_dir, base) {
            VIEW_BUILDS_FAILED.fetch_add(1, Ordering::Relaxed);
            eprintln!("warning: view build failed for {} ({e}); the base serves without it", dir.display());
        }
    }

    /// Builds the declared views for the current base now (an explicit administrator build), without holding any lock
    /// a query or a write needs: the views are built in a staging directory, then moved into the base only if it is
    /// still the active one (a base that compaction replaced meanwhile drops them).
    pub fn build_views(&self) {
        let (generation, snapshot) = self.generation_snapshot();
        let base_dir = self.dir.join(format!("base-{generation}"));
        let staging = self.dir.join(format!("views-staging-{generation}"));
        let _ = std::fs::remove_dir_all(&staging);
        self.build_views_for(&base_dir, &staging, &snapshot.immutable_base());
        #[cfg(test)]
        pause(&self.dir, Pause::RebuildBeforeMove);
        let mut epoch = self.views.pin_epoch();
        let moved = staging.exists().then(|| self.with_generation(generation, |dir| -> io::Result<()> {
            let views = dir.join(format!("base-{generation}")).join("views");
            std::fs::create_dir_all(&views)?;
            for entry in std::fs::read_dir(&staging)? {
                let entry = entry?;
                let target = views.join(entry.file_name());
                let _ = std::fs::remove_dir_all(&target);
                std::fs::rename(entry.path(), &target)?;
            }
            super::sync_dir(&views)
        }));
        // Nothing staged (no builder, or every view refused) / moved / move failed / base replaced meanwhile.
        match moved {
            None | Some(Some(Ok(()))) => {}
            Some(Some(Err(e))) => {
                VIEW_BUILDS_FAILED.fetch_add(1, Ordering::Relaxed);
                eprintln!("warning: built views could not be moved into base-{generation} ({e})");
            }
            Some(None) => {
                VIEW_BUILDS_FAILED.fetch_add(1, Ordering::Relaxed);
                eprintln!("warning: base-{generation} was replaced during the view build; its views are dropped");
            }
        }
        let _ = std::fs::remove_dir_all(&staging);
        // A rebuilt view replaces what this generation had loaded.
        self.views.forget(generation);
        *epoch += 1;
    }

    /// The stored view `id` of base `generation` (pair it with the snapshot from `generation_snapshot`), verified once
    /// per base (manifest against the base's identity, then every row) and cached; `Err` says why it cannot be used.
    pub fn load_view(&self, generation: u64, id: &str) -> Result<Arc<LoadedView>, ViewRefusal> {
        self.load_view_in(&crate::process_memory(), generation, id)
    }

    /// `load_view` against `memory`: the view's bytes are a fallible Resident reservation (caches give back first), so
    /// a view the budget cannot hold is refused, never held over the limit.
    fn load_view_in(&self, memory: &Arc<crate::memory_manager::MemoryManager>, generation: u64, id: &str) -> Result<Arc<LoadedView>, ViewRefusal> {
        self.views.load(generation, id, || {
            let base_dir = self.dir.join(format!("base-{generation}"));
            let identity = base_identity(&base_dir).map_err(|e| ViewRefusal::Unavailable(format!("base identity unreadable: {e}")))?;
            let dir = base_dir.join("views").join(id);
            let manifest = ViewManifest::open(&dir, &identity).map_err(ViewRefusal::Unavailable)?;
            // The view's bytes and the verification buffer are reserved before any read; the buffer is given back after.
            let bytes = std::mem::size_of::<LoadedView>() + manifest.predicates.len() * 8 + manifest.entailment.len() + manifest.dataset.len();
            let mut resident = memory.reserve(crate::memory_manager::Pool::Resident, bytes + VERIFY_BUFFER_BYTES)
                .map_err(|need| ViewRefusal::MemoryBudget { requested: need.requested, available: need.available })?;
            manifest.verify_rows(&dir).map_err(ViewRefusal::Unavailable)?;
            resident.shrink(VERIFY_BUFFER_BYTES);
            Ok(Arc::new(LoadedView { manifest, _resident: resident }))
        })
    }
}

impl super::Overlay {
    /// Whether this snapshot's delta inserts or deletes any default-graph triple with predicate `p`. Answered from the
    /// snapshot's own frozen delta (two binary searches on its PSO rows), so it is consistent with every read of the
    /// same snapshot: a view checked here and the query run on this snapshot see the same writes.
    pub fn touches_predicate(&self, p: TermId) -> bool { !self.delta.untouched(Perm::Pso, &[p]) }
    /// The immutable base under this snapshot's delta, for building views from it.
    fn immutable_base(&self) -> Arc<dyn Snapshot> { Arc::clone(&self.base) }
}

#[cfg(test)]
mod tests {
    use super::super::{Change, Overlay, Store, Triple};
    use triplelight_core::storage::Dictionary;
    use triplelight_rdf::{NamedNode, Term};

    fn id(snap: &Overlay, iri: &str) -> triplelight_core::model::TermId {
        snap.lookup(&Term::from(NamedNode::new(iri).unwrap())).unwrap().expect("term present")
    }

    use super::{ViewManifest, write_view};
    use triplelight_core::model::TermId;

    fn view_dir(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("rdf-view-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir.join("v1")
    }

    /// A written view opens for its own base with the scalars both aggregates need, and is refused for another base,
    /// with damaged rows or a damaged manifest; bad input writes nothing.
    #[test]
    fn a_view_opens_only_intact_and_for_its_own_base() {
        let dir = view_dir("roundtrip");
        let rows = [(TermId(3), 2), (TermId(7), 1)];
        let preds = [TermId(10), TermId(11)];
        let m = write_view(&dir, [1; 32], [2; 32], "simple", "default", &preds, &rows, 5).unwrap();
        assert_eq!((m.total_witnesses, m.positive_keys()), (3, 2), "COUNT(*) and COUNT(DISTINCT ?x)");
        assert_eq!(ViewManifest::open(&dir, &[2; 32]).unwrap(), m);
        assert_eq!(m.verify_rows(&dir), Ok(()));
        assert_eq!(ViewManifest::open(&dir, &[9; 32]).unwrap_err(), "built for another base");
        let rows_file = dir.join("rows");
        let mut bytes = std::fs::read(&rows_file).unwrap();
        bytes[24] ^= 1;
        std::fs::write(&rows_file, &bytes).unwrap();
        assert_eq!(ViewManifest::open(&dir, &[2; 32]).unwrap(), m, "open reads metadata only");
        assert_eq!(m.verify_rows(&dir).unwrap_err(), "rows corrupt");
        write_view(&dir, [1; 32], [2; 32], "simple", "default", &preds, &rows, 5).unwrap();
        let manifest_file = dir.join("MANIFEST");
        let mut bytes = std::fs::read(&manifest_file).unwrap();
        bytes[40] ^= 1;
        std::fs::write(&manifest_file, &bytes).unwrap();
        assert_eq!(ViewManifest::open(&dir, &[2; 32]).unwrap_err(), "manifest corrupt");
        for bad in [&[(TermId(7), 1), (TermId(3), 2)][..], &[(TermId(3), 0)][..], &[(TermId(1), u64::MAX), (TermId(2), 1)][..]] {
            let other = dir.with_file_name("v2");
            assert!(write_view(&other, [1; 32], [2; 32], "simple", "default", &preds, bad, 5).is_err());
            assert!(!other.exists(), "nothing visible after a refused write");
        }
        std::fs::remove_dir_all(dir.parent().unwrap()).unwrap();
    }

    /// Compaction runs the installed builder on the new base before switching to it, and the stored view loads for
    /// that generation; a failing builder is counted and the compaction still succeeds, serving without the view.
    #[test]
    fn compaction_builds_views_for_the_new_base_and_survives_a_failed_build() {
        use super::{ViewBuilder, base_identity, view_builds_failed};
        use std::sync::Arc;
        struct OneRow(bool);
        impl ViewBuilder for OneRow {
            fn build_views(&self, dir: &std::path::Path, views: &std::path::Path, _: &Arc<dyn triplelight_core::storage::Snapshot>) -> std::io::Result<()> {
                if self.0 { return Err(std::io::Error::other("injected build failure")) }
                write_view(&views.join("v"), [1; 32], base_identity(dir)?, "simple", "default", &[TermId(9)], &[(TermId(4), 3)], 1).map(|_| ())
            }
        }
        let dir = std::env::temp_dir().join(format!("rdf-view-compact-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(crate::DiskBase { workers: 1 })).unwrap();
        let t = |s: &str| Triple::new(NamedNode::new(s).unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
        store.set_view_builder(Some(Arc::new(OneRow(false))));
        store.commit(&[(Change::Insert, t("urn:a"))]).unwrap();
        store.compact().unwrap();
        let (generation, _) = store.generation_snapshot();
        let tiny = crate::memory_manager::MemoryManager::new(8);
        let refused = store.load_view_in(&tiny, generation, "v").err().expect("over budget");
        assert!(matches!(refused, super::ViewRefusal::MemoryBudget { .. }), "{refused}");
        assert_eq!(tiny.total(), 0, "a refused load holds nothing, and caches nothing");
        let view = store.load_view(generation, "v").unwrap();
        assert_eq!((view.manifest.total_witnesses, view.manifest.positive_keys()), (3, 1));
        let failed = view_builds_failed();
        store.set_view_builder(Some(Arc::new(OneRow(true))));
        store.commit(&[(Change::Insert, t("urn:b"))]).unwrap();
        store.compact().unwrap();
        let (next, _) = store.generation_snapshot();
        assert!(next > generation && view_builds_failed() > failed, "switched, failure counted");
        assert!(store.load_view(next, "v").is_err(), "the new base has no view");
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A slow view build, explicit or inside compaction, never makes a reader wait: `generation_snapshot` returns at
    /// once while it runs, and the explicit build's views appear in the base when it finishes.
    #[test]
    fn readers_never_wait_for_a_view_build() {
        use super::{ViewBuilder, base_identity};
        use std::sync::Arc;
        use std::time::{Duration, Instant};
        struct Slow;
        impl ViewBuilder for Slow {
            fn build_views(&self, dir: &std::path::Path, views: &std::path::Path, _: &Arc<dyn triplelight_core::storage::Snapshot>) -> std::io::Result<()> {
                std::thread::sleep(Duration::from_millis(1500));
                write_view(&views.join("v"), [1; 32], base_identity(dir)?, "simple", "default", &[TermId(9)], &[(TermId(4), 3)], 1).map(|_| ())
            }
        }
        let dir = std::env::temp_dir().join(format!("rdf-view-concurrent-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(crate::DiskBase { workers: 1 })).unwrap();
        let t = |s: &str| Triple::new(NamedNode::new(s).unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t("urn:a"))]).unwrap();
        store.compact().unwrap();
        store.set_view_builder(Some(Arc::new(Slow)));
        for compaction in [false, true] {
            if compaction { store.commit(&[(Change::Insert, t("urn:b"))]).unwrap(); }
            std::thread::scope(|scope| {
                let builder = scope.spawn(|| if compaction { store.compact().unwrap() } else { store.build_views() });
                std::thread::sleep(Duration::from_millis(300));
                let start = Instant::now();
                let (generation, snapshot) = store.generation_snapshot();
                assert!(start.elapsed() < Duration::from_millis(500), "a reader waited for the build ({compaction})");
                assert!(snapshot.delta_len() <= 1 && generation >= 1);
                builder.join().unwrap();
            });
            let (generation, _) = store.generation_snapshot();
            assert_eq!(store.load_view(generation, "v").unwrap().manifest.total_witnesses, 3, "built ({compaction})");
        }
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// An explicit build whose base compaction replaces before it finishes is dropped and counted: the new base's
    /// views are untouched and the staging output is gone. Staging left by a crash is removed at the next open.
    #[test]
    fn an_explicit_build_for_a_replaced_base_is_dropped_and_counted() {
        use super::{ViewBuilder, base_identity, view_builds_failed};
        use std::sync::Arc;
        use std::time::Duration;
        struct SlowExplicit;
        impl ViewBuilder for SlowExplicit {
            fn build_views(&self, dir: &std::path::Path, views: &std::path::Path, _: &Arc<dyn triplelight_core::storage::Snapshot>) -> std::io::Result<()> {
                let explicit = views.file_name().is_some_and(|n| n.to_string_lossy().starts_with("views-staging-"));
                if !explicit { return Ok(()) }
                std::thread::sleep(Duration::from_millis(1200));
                write_view(&views.join("v"), [1; 32], base_identity(dir)?, "simple", "default", &[TermId(9)], &[(TermId(4), 3)], 1).map(|_| ())
            }
        }
        let dir = std::env::temp_dir().join(format!("rdf-view-replaced-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let open = || Store::open_with(&dir, None, Box::new(crate::DiskBase { workers: 1 })).unwrap();
        let store = open();
        let t = |s: &str| Triple::new(NamedNode::new(s).unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t("urn:a"))]).unwrap();
        store.compact().unwrap();
        store.set_view_builder(Some(Arc::new(SlowExplicit)));
        let (generation, _) = store.generation_snapshot();
        let failed = view_builds_failed();
        std::thread::scope(|scope| {
            let build = scope.spawn(|| store.build_views());
            std::thread::sleep(Duration::from_millis(300));
            store.commit(&[(Change::Insert, t("urn:b"))]).unwrap();
            store.compact().unwrap();
            build.join().unwrap();
        });
        let (next, _) = store.generation_snapshot();
        assert_eq!(next, generation + 1);
        assert!(!dir.join(format!("base-{next}")).join("views").join("v").exists(), "the new base is untouched");
        assert!(!dir.join(format!("views-staging-{generation}")).exists(), "the stale output is gone");
        assert!(view_builds_failed() > failed, "the dropped build is counted");
        assert!(store.load_view(next, "v").is_err());
        drop(store);
        std::fs::create_dir_all(dir.join("views-staging-7").join("v")).unwrap();
        drop(open());
        assert!(!dir.join("views-staging-7").exists(), "a crash's staging is removed at open");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A view whose rows file is larger than the whole memory budget still loads: verification streams the file
    /// through a fixed buffer held in the budget, so the budget's total never passes its limit.
    #[test]
    fn a_view_larger_than_the_budget_verifies_within_it() {
        use super::{VERIFY_BUFFER_BYTES, ViewBuilder, base_identity};
        use std::sync::Arc;
        struct Big;
        impl ViewBuilder for Big {
            fn build_views(&self, dir: &std::path::Path, views: &std::path::Path, _: &Arc<dyn triplelight_core::storage::Snapshot>) -> std::io::Result<()> {
                let rows: Vec<(TermId, u64)> = (1..=40_000).map(|k| (TermId(k), 2)).collect();
                write_view(&views.join("big"), [1; 32], base_identity(dir)?, "simple", "default", &[TermId(9)], &rows, 1).map(|_| ())
            }
        }
        let dir = std::env::temp_dir().join(format!("rdf-view-big-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(crate::DiskBase { workers: 1 })).unwrap();
        store.set_view_builder(Some(Arc::new(Big)));
        let t = Triple::new(NamedNode::new("urn:a").unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t)]).unwrap();
        store.compact().unwrap();
        let (generation, _) = store.generation_snapshot();
        let rows_bytes = std::fs::metadata(dir.join(format!("base-{generation}/views/big/rows"))).unwrap().len() as usize;
        let limit = VERIFY_BUFFER_BYTES + 4096;
        assert!(rows_bytes > 4 * limit, "the rows file ({rows_bytes}) dwarfs the budget ({limit})");
        let memory = crate::memory_manager::MemoryManager::new(limit);
        let view = store.load_view_in(&memory, generation, "big").unwrap();
        assert_eq!((view.manifest.total_witnesses, view.manifest.positive_keys()), (80_000, 40_000));
        assert!(memory.total() < 4096, "only the view's own bytes stay held after verifying");
        drop(view);
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A write touches its predicate in the snapshots after it, never in one taken before; deletes count as touches;
    /// a compaction folds the delta into the base and the predicate is untouched again.
    #[test]
    fn a_snapshot_reports_exactly_the_predicates_its_writes_touch() {
        let dir = std::env::temp_dir().join(format!("rdf-view-touch-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open(&dir, None, 1).unwrap();
        let t = |s: &str, p: &str| Triple::new(NamedNode::new(s).unwrap(), NamedNode::new(p).unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t("urn:a", "urn:p")), (Change::Insert, t("urn:a", "urn:q"))]).unwrap();
        store.compact().unwrap();
        let before = store.snapshot();
        let (p, q) = (id(&before, "urn:p"), id(&before, "urn:q"));
        assert!(!before.touches_predicate(p) && !before.touches_predicate(q), "a compacted base has no delta");
        store.commit(&[(Change::Insert, t("urn:b", "urn:p"))]).unwrap();
        let after_insert = store.snapshot();
        assert!(after_insert.touches_predicate(p) && !after_insert.touches_predicate(q), "only the written predicate");
        assert!(!before.touches_predicate(p), "an earlier snapshot keeps its own view of the writes");
        store.commit(&[(Change::Delete, t("urn:a", "urn:q"))]).unwrap();
        assert!(store.snapshot().touches_predicate(q), "a delete touches its predicate too");
        store.compact().unwrap();
        let compacted = store.snapshot();
        assert!(!compacted.touches_predicate(p) && !compacted.touches_predicate(q));
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
