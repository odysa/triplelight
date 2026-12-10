//! Range-count views (#192, views v2): `(R, X) -> COUNT(*)` over a declared pattern's solutions, stored as a
//! three-column index `(R_id, X_id, count)` sorted by `(R_id, X_id)`. A query asking for the count per `X` over an
//! interval of `R` reads the rows with `R` in `[lo, hi)` (`RangeView::for_each_between`) and sums them by `X`.
//!
//! As in version 1 (`views.rs`), a view is exact for the base it was built from and is bound to that base's identity;
//! the caller uses it only while the query's snapshot has not touched any predicate the view reads. Rows are read
//! through index blocks with their own checksums, so opening reads the manifest and checks the index file's length
//! and directory digest, never the rows.

use std::io::{self, BufReader, Read, Seek, SeekFrom};
use std::path::Path;
use std::sync::Arc;

use triplelight_core::model::TermId;

use crate::block_codec::crc32c::crc32c;
use crate::disk_index::DiskIndex;
use crate::fixed_sort::{read_fixed, FixedSort};

const MANIFEST_MAGIC: &[u8; 8] = b"RDFVWM02";
const MANIFEST_FILE: &str = "MANIFEST";
const INDEX_FILE: &str = "rows.idx";
/// The only semantics this format stores: the bag count of the pattern's solutions per `(R, X)`.
const SEMANTICS_BAG_COUNT: u8 = 1;
/// Column roles: the interval is on column 0, the group key is column 1, the count is column 2.
const RANGE_COLUMN: u8 = 0;
const GROUP_COLUMN: u8 = 1;
/// The digest at the end of every index file (its directory's SHA-256).
const FOOTER: u64 = 32;

/// What a stored range view says about itself (`base-N/views/<id>/MANIFEST`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RangeViewManifest {
    /// The logical definition hash; the planner computes it over the pattern, the range and group roles and the
    /// aggregate.
    pub definition: [u8; 32],
    /// The base it was built from (`views::base_identity`).
    pub base: [u8; 32],
    pub entailment: String,
    pub dataset: String,
    /// Predicates the pattern reads: a write to any of them makes the view ineligible for that snapshot.
    pub predicates: Vec<TermId>,
    /// Distinct `(R, X)` keys, and the sum of their counts (the pattern's solutions).
    pub rows: u64,
    pub solutions: u64,
    pub build_ms: u64,
    pub disk_bytes: u64,
    index_bytes: u64,
    index_footer: [u8; 32],
}

/// The fixed part of a manifest, given by whoever declares the view.
pub struct RangeViewHeader<'a> {
    pub definition: [u8; 32],
    pub base: [u8; 32],
    pub entailment: &'a str,
    pub dataset: &'a str,
    pub predicates: &'a [TermId],
}

impl RangeViewManifest {
    fn encode(&self) -> Vec<u8> {
        let mut b = Vec::new();
        b.extend_from_slice(MANIFEST_MAGIC);
        b.extend_from_slice(&[SEMANTICS_BAG_COUNT, RANGE_COLUMN, GROUP_COLUMN]);
        b.extend_from_slice(&self.definition);
        b.extend_from_slice(&self.base);
        for s in [&self.entailment, &self.dataset] { b.extend_from_slice(&(s.len() as u32).to_le_bytes()); b.extend_from_slice(s.as_bytes()); }
        b.extend_from_slice(&(self.predicates.len() as u32).to_le_bytes());
        for p in &self.predicates { b.extend_from_slice(&p.0.to_le_bytes()); }
        for v in [self.rows, self.solutions, self.build_ms, self.disk_bytes, self.index_bytes] { b.extend_from_slice(&v.to_le_bytes()); }
        b.extend_from_slice(&self.index_footer);
        let crc = crc32c(&b);
        b.extend_from_slice(&crc.to_le_bytes());
        b
    }

    fn decode(b: &[u8]) -> Option<Self> {
        let (body, crc) = b.split_at(b.len().checked_sub(4)?);
        if crc32c(body).to_le_bytes() != crc || body.get(..8)? != MANIFEST_MAGIC { return None }
        if body.get(8..11)? != [SEMANTICS_BAG_COUNT, RANGE_COLUMN, GROUP_COLUMN] { return None }
        let mut at = 11;
        let mut take = |n: usize| { let s = body.get(at..at + n)?; at += n; Some(s) };
        let definition = take(32)?.try_into().ok()?;
        let base = take(32)?.try_into().ok()?;
        let mut text = || { let n = u32::from_le_bytes(take(4)?.try_into().ok()?) as usize; String::from_utf8(take(n)?.to_vec()).ok() };
        let (entailment, dataset) = (text()?, text()?);
        let n = u32::from_le_bytes(take(4)?.try_into().ok()?) as usize;
        let predicates = (0..n).map(|_| Some(TermId(u64::from_le_bytes(take(8)?.try_into().ok()?)))).collect::<Option<Vec<_>>>()?;
        let mut num = || Some(u64::from_le_bytes(take(8)?.try_into().ok()?));
        let (rows, solutions, build_ms, disk_bytes, index_bytes) = (num()?, num()?, num()?, num()?, num()?);
        let index_footer = take(32)?.try_into().ok()?;
        (at == body.len()).then_some(Self {
            definition, base, entailment, dataset, predicates, rows, solutions, build_ms, disk_bytes, index_bytes, index_footer,
        })
    }

    /// Reads the manifest in `dir` and checks it belongs to `base` and to the index file beside it (length and
    /// directory digest). `Err` says why the view cannot be used.
    pub fn open(dir: &Path, base: &[u8; 32]) -> Result<Self, String> {
        let bytes = std::fs::read(dir.join(MANIFEST_FILE)).map_err(|e| format!("manifest unreadable: {e}"))?;
        let m = Self::decode(&bytes).ok_or("manifest corrupt or of another format")?;
        if &m.base != base { return Err("built for another base".into()) }
        let mut file = std::fs::File::open(dir.join(INDEX_FILE)).map_err(|e| format!("rows unreadable: {e}"))?;
        let len = file.metadata().map_err(|e| format!("rows unreadable: {e}"))?.len();
        if len != m.index_bytes || len < FOOTER { return Err("rows do not match the manifest".into()) }
        let mut footer = [0u8; 32];
        file.seek(SeekFrom::Start(len - FOOTER)).and_then(|_| file.read_exact(&mut footer)).map_err(|e| format!("rows unreadable: {e}"))?;
        if footer != m.index_footer { return Err("rows do not match the manifest".into()) }
        Ok(m)
    }
}

/// Builds one range view from the pattern's solutions in any order: each `push` is one solution's `(R, X)`, and
/// `push_count` adds `n` solutions at once (for an executor that has already grouped some). Grouping spills through
/// `FixedSort` within `memory_bytes`, so a view larger than memory still builds.
pub struct RangeViewBuilder {
    sort: FixedSort<24>,
    solutions: u64,
}

impl RangeViewBuilder {
    /// Spill files go under `scratch` and are removed when the builder is dropped.
    pub fn new(scratch: &Path, memory_bytes: usize) -> io::Result<Self> {
        Ok(Self { sort: FixedSort::new(scratch, memory_bytes)?, solutions: 0 })
    }

    pub fn push(&mut self, r: TermId, x: TermId) -> io::Result<()> { self.push_count(r, x, 1) }

    pub fn push_count(&mut self, r: TermId, x: TermId, n: u64) -> io::Result<()> {
        if n == 0 { return Ok(()) }
        let mut record = [0u8; 24];
        record[..8].copy_from_slice(&r.0.to_be_bytes());
        record[8..16].copy_from_slice(&x.0.to_be_bytes());
        record[16..].copy_from_slice(&n.to_be_bytes());
        self.solutions = self.solutions.checked_add(n).ok_or_else(|| bad("solution count overflow"))?;
        self.sort.push(record)
    }

    /// Writes the view into `dir`; an existing view there is replaced only once the new one is complete. On any error
    /// nothing visible is written.
    pub fn finish(mut self, dir: &Path, header: &RangeViewHeader<'_>, build_ms: u64) -> io::Result<RangeViewManifest> {
        let sorted = self.sort.finish()?;
        // The index writer needs the row count first: one pass counts distinct keys, the second writes them.
        let rows = Grouped::new(&sorted)?.try_fold(0u64, |n, row| row.map(|_| n + 1))?;
        let tmp = dir.with_extension("tmp");
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&tmp)?;
        let written = (|| {
            let index = tmp.join(INDEX_FILE);
            let mut out = io::BufWriter::new(std::fs::File::create(&index)?);
            let mut total = 0u64;
            let stream = Grouped::new(&sorted)?.map(|row| {
                let [r, x, n] = row?;
                total = total.checked_add(n.0).ok_or_else(|| bad("solution count overflow"))?;
                Ok([r, x, n])
            });
            crate::disk_index::write_index_stream::<3>(&mut out, rows, stream)?;
            let file = out.into_inner().map_err(|e| e.into_error())?;
            file.sync_all()?;
            if total != self.solutions { return Err(bad("grouped counts disagree with the solutions pushed")) }
            let index_bytes = file.metadata()?.len();
            let mut index_footer = [0u8; 32];
            let mut file = std::fs::File::open(&index)?;
            file.seek(SeekFrom::Start(index_bytes.checked_sub(FOOTER).ok_or_else(|| bad("index file too short"))?))?;
            file.read_exact(&mut index_footer)?;
            let mut manifest = RangeViewManifest {
                definition: header.definition, base: header.base, entailment: header.entailment.into(),
                dataset: header.dataset.into(), predicates: header.predicates.to_vec(), rows, solutions: total, build_ms,
                disk_bytes: 0, index_bytes, index_footer,
            };
            manifest.disk_bytes = index_bytes + manifest.encode().len() as u64;
            let encoded = manifest.encode();
            let mut m = std::fs::File::create(tmp.join(MANIFEST_FILE))?;
            io::Write::write_all(&mut m, &encoded)?;
            m.sync_all()?;
            Ok(manifest)
        })();
        let manifest = match written {
            Ok(m) => m,
            Err(e) => { let _ = std::fs::remove_dir_all(&tmp); return Err(e) }
        };
        let _ = std::fs::remove_dir_all(dir);
        std::fs::rename(&tmp, dir)?;
        if let Some(parent) = dir.parent() { super::sync_dir(parent)? }
        Ok(manifest)
    }
}

/// The sorted `(R, X, n)` records of a spill file, summed into one `(R, X, count)` row per key.
struct Grouped {
    input: BufReader<std::fs::File>,
    next: Option<[u8; 24]>,
}

impl Grouped {
    fn new(path: &Path) -> io::Result<Self> {
        let mut input = BufReader::with_capacity(64 << 10, std::fs::File::open(path)?);
        let mut first = [0u8; 24];
        let next = read_fixed(&mut input, &mut first)?.then_some(first);
        Ok(Self { input, next })
    }

    fn step(&mut self) -> io::Result<Option<[TermId; 3]>> {
        let Some(first) = self.next.take() else { return Ok(None) };
        let n = |record: &[u8; 24]| u64::from_be_bytes(record[16..].try_into().unwrap());
        let key = &first[..16];
        let mut count = n(&first);
        let mut record = [0u8; 24];
        while read_fixed(&mut self.input, &mut record)? {
            if record[..16] != *key { self.next = Some(record); break }
            count = count.checked_add(n(&record)).ok_or_else(|| bad("solution count overflow"))?;
        }
        let r = u64::from_be_bytes(key[..8].try_into().unwrap());
        let x = u64::from_be_bytes(key[8..].try_into().unwrap());
        Ok(Some([TermId(r), TermId(x), TermId(count)]))
    }
}

impl Iterator for Grouped {
    type Item = io::Result<[TermId; 3]>;
    fn next(&mut self) -> Option<Self::Item> { self.step().transpose() }
}

/// An opened range view: its manifest and its rows index (blocks read on demand, each checked as it is read).
pub struct RangeView {
    manifest: RangeViewManifest,
    index: DiskIndex<3>,
}

impl RangeView {
    /// Whether the view was built for `definition` (its SHA-256) under the regime a query serves (simple entailment,
    /// the default graph); `Err` is the refusal reason.
    pub fn serves(&self, definition: &[u8; 32]) -> Result<(), &'static str> {
        if &self.manifest.definition != definition { return Err("definition") }
        if self.manifest.entailment != "simple" || self.manifest.dataset != "default" { return Err("regime_or_dataset") }
        Ok(())
    }
    /// Whether the view declares exactly these predicates (as a set).
    pub fn declares(&self, predicates: &[TermId]) -> bool {
        let set = |p: &[TermId]| { let mut p = p.to_vec(); p.sort_unstable(); p.dedup(); p };
        set(&self.manifest.predicates) == set(predicates)
    }
    /// The first declared predicate `touched` says a snapshot has written since the view's base, if any.
    pub fn first_touched(&self, touched: impl Fn(TermId) -> bool) -> Option<TermId> {
        self.manifest.predicates.iter().copied().find(|&p| touched(p))
    }
    /// The view's distinct keys, and the solutions they count.
    pub fn rows(&self) -> u64 { self.manifest.rows }
    pub fn solutions(&self) -> u64 { self.manifest.solutions }
    /// Opens the view in `dir` for `base`. Its blocks are cached in a budget of one index file's share of the cache
    /// (`cache_budget_mb / DEFAULT_SHARES`), charged to `memory`, so they count against the process limit and give
    /// way under its pressure like a base's index blocks.
    pub fn open(dir: &Path, base: &[u8; 32], memory: &Arc<crate::memory_manager::MemoryManager>) -> Result<Arc<Self>, String> {
        let shares = crate::disk_index::DEFAULT_SHARES;
        let share = crate::disk_index::cache_budget_bytes() as u64 / shares as u64;
        let budget = crate::disk_index::SharedBlockBudget::in_memory(share, Arc::clone(memory));
        Self::open_with(dir, base, |rows| DiskIndex::<3>::open_in_budget(rows, shares, &budget, share / 2))
    }

    /// Opens the view in `dir` for `base`, its rows opened by `open_rows` (a disk base's block-budget join, so the
    /// view's blocks compete with the base's under one budget).
    pub fn open_with(dir: &Path, base: &[u8; 32], open_rows: impl FnOnce(&Path) -> io::Result<DiskIndex<3>>) -> Result<Arc<Self>, String> {
        let manifest = RangeViewManifest::open(dir, base)?;
        let index = open_rows(&dir.join(INDEX_FILE)).map_err(|e| format!("rows unreadable: {e}"))?;
        if index.len() != manifest.rows { return Err("rows do not match the manifest".into()) }
        Ok(Arc::new(Self { manifest, index }))
    }

    /// The positions of the rows with `R` in `[lo, hi)`; neither end needs to be a stored key.
    pub fn range_between(&self, lo: TermId, hi: TermId) -> io::Result<std::ops::Range<u64>> { self.index.range_between(lo, hi) }

    /// Calls `f(r, x, count)` for every row with `R` in `[lo, hi)`, in `(R, X)` order. A read error or a row that breaks
    /// the format (unsorted, zero count) stops the walk with `Err`; the caller must then discard what it summed and
    /// take the normal plan.
    pub fn for_each_between(&self, lo: TermId, hi: TermId, mut f: impl FnMut(TermId, TermId, u64)) -> io::Result<()> {
        let range = self.range_between(lo, hi)?;
        let mut at = range.start;
        let mut last: Option<(TermId, TermId)> = None;
        while at < range.end {
            let block = self.index.block_slice(at, range.end)?;
            if block.is_empty() { return Err(bad("view block shorter than its directory")) }
            for &[r, x, n] in &block {
                if n.0 == 0 || last.is_some_and(|k| k >= (r, x)) || r < lo || r >= hi { return Err(bad("view rows corrupt")) }
                last = Some((r, x));
                f(r, x, n.0);
            }
            at += block.len() as u64;
        }
        Ok(())
    }
}

/// A range view loaded for one base generation, its manifest and directory held in the memory budget (its blocks go
/// through the block cache like any index's).
pub struct LoadedRangeView {
    pub view: Arc<RangeView>,
    _resident: triplelight_core::memory::Reservation,
}

/// The range views a store has loaded, by base generation, view-build epoch (`Views::epoch`) and id: a rebuilt view
/// is never served from an older load.
#[derive(Default)]
pub(crate) struct LoadedRangeViews(std::sync::Mutex<std::collections::HashMap<(u64, u64, String), Arc<LoadedRangeView>>>);

impl super::Store {
    /// The stored range view `id` for a query on `snapshot`: the view of the snapshot's base, opened once per base
    /// and cached. Refused as `Stale` when the snapshot has written any predicate the view reads since that base, so
    /// a query never reads a view older than its own data. `Err` says why; the query then takes the normal plan.
    pub fn load_range_view(&self, snapshot: &super::Overlay, id: &str) -> Result<Arc<LoadedRangeView>, super::views::ViewRefusal> {
        self.load_range_view_in(&crate::process_memory(), snapshot, id)
    }

    fn load_range_view_in(
        &self, memory: &Arc<crate::memory_manager::MemoryManager>, snapshot: &super::Overlay, id: &str,
    ) -> Result<Arc<LoadedRangeView>, super::views::ViewRefusal> {
        use super::views::ViewRefusal;
        let view = self.open_range_view(memory, snapshot, id)?;
        if let Some(predicate) = view.view.first_touched(|p| snapshot.touches_predicate(p)) {
            return Err(ViewRefusal::Stale { predicate });
        }
        Ok(view)
    }

    fn open_range_view(
        &self, memory: &Arc<crate::memory_manager::MemoryManager>, snapshot: &super::Overlay, id: &str,
    ) -> Result<Arc<LoadedRangeView>, super::views::ViewRefusal> {
        use super::views::ViewRefusal;
        let generation = snapshot.base_generation();
        // Held until this load is cached: a rebuild cannot move files in or count itself in between.
        let pinned = self.views.pin_epoch();
        let epoch = *pinned;
        #[cfg(test)]
        super::views::pause(&self.dir, super::views::Pause::LoadPinned);
        let mut loaded = self.range_views.0.lock().unwrap_or_else(|e| e.into_inner());
        loaded.retain(|(g, e, _), _| *g == generation && *e == epoch);
        if let Some(view) = loaded.get(&(generation, epoch, id.to_string())) { return Ok(Arc::clone(view)) }
        let base_dir = self.dir.join(format!("base-{generation}"));
        let identity = super::views::base_identity(&base_dir).map_err(|e| ViewRefusal::Unavailable(format!("base identity unreadable: {e}")))?;
        let dir = base_dir.join("views").join(id);
        let manifest = RangeViewManifest::open(&dir, &identity).map_err(ViewRefusal::Unavailable)?;
        // Reserved before the index directory is read; the directory is about 56 bytes per 256-row block.
        let bytes = std::mem::size_of::<LoadedRangeView>() + std::mem::size_of::<RangeView>()
            + manifest.predicates.len() * 8 + manifest.entailment.len() + manifest.dataset.len()
            + manifest.rows.div_ceil(256) as usize * 56;
        let resident = memory.reserve(crate::memory_manager::Pool::Resident, bytes)
            .map_err(|need| ViewRefusal::MemoryBudget { requested: need.requested, available: need.available })?;
        // On a disk base the view joins the base's block budget; a base without one gives the view its own share.
        // The rows are opened only after the manifest has been checked, so a refused view never joins the budget.
        let view = match snapshot.block_budget_join() {
            Some(join) => RangeView::open_with(&dir, &identity, |rows| join(rows)),
            None => RangeView::open(&dir, &identity, memory),
        }.map_err(ViewRefusal::Unavailable)?;
        let view = Arc::new(LoadedRangeView { view, _resident: resident });
        loaded.insert((generation, epoch, id.to_string()), Arc::clone(&view));
        Ok(view)
    }
}

fn bad(m: &str) -> io::Error { io::Error::new(io::ErrorKind::InvalidData, format!("range view: {m}")) }

#[cfg(test)]
mod tests {
    use super::*;

    fn scratch(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("rdf-rview-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// The smallest budget the external sort accepts is two merge buffers (64 KiB each) plus a record; this one gives
    /// runs of about 10k solutions, so the larger tests still spill.
    const SORT: usize = 256 << 10;

    fn memory() -> Arc<crate::memory_manager::MemoryManager> { crate::memory_manager::MemoryManager::new(256 << 20) }

    fn header(predicates: &[TermId]) -> RangeViewHeader<'_> {
        RangeViewHeader { definition: [7; 32], base: [9; 32], entailment: "simple", dataset: "default", predicates }
    }

    fn build(dir: &Path, solutions: &[(u64, u64)], memory: usize) -> RangeViewManifest {
        let mut b = RangeViewBuilder::new(dir, memory).unwrap();
        for &(r, x) in solutions { b.push(TermId(r), TermId(x)).unwrap() }
        b.finish(&dir.join("v"), &header(&[TermId(3)]), 5).unwrap()
    }

    /// As `build`, but checks that the solutions did not fit in one run, so the test covers the spill path.
    fn build_spilling(dir: &Path, solutions: &[(u64, u64)]) -> RangeViewManifest {
        let mut b = RangeViewBuilder::new(dir, SORT).unwrap();
        for &(r, x) in solutions { b.push(TermId(r), TermId(x)).unwrap() }
        assert!(b.sort.spilled_runs() >= 2, "the sort budget should force spilling");
        b.finish(&dir.join("v"), &header(&[TermId(3)]), 5).unwrap()
    }

    fn sum(view: &RangeView, lo: u64, hi: u64) -> std::collections::BTreeMap<u64, u64> {
        let mut by_x = std::collections::BTreeMap::new();
        view.for_each_between(TermId(lo), TermId(hi), |_, x, n| *by_x.entry(x.0).or_insert(0) += n).unwrap();
        by_x
    }

    fn naive(solutions: &[(u64, u64)], lo: u64, hi: u64) -> std::collections::BTreeMap<u64, u64> {
        let mut by_x = std::collections::BTreeMap::new();
        for &(r, x) in solutions { if r >= lo && r < hi { *by_x.entry(x).or_insert(0) += 1 } }
        by_x
    }

    /// Duplicate solutions are counted (bag semantics), and every interval, including ones whose ends are not stored
    /// keys, empty, reversed and open on either side, sums as a scan of the solutions does. A small sort budget forces
    /// spilling and a multi-block index.
    #[test]
    fn interval_sums_match_a_scan_of_the_solutions() {
        let dir = scratch("sums");
        let mut solutions = Vec::new();
        for i in 0..30000u64 { solutions.push((100 + (i * 7919) % 900 * 2, 1 + i % 37)) }
        solutions.extend([(500, 5), (500, 5), (500, 5)]);
        let manifest = build_spilling(&dir, &solutions);
        assert_eq!(manifest.solutions, solutions.len() as u64);
        let memory = memory();
        let view = RangeView::open(&dir.join("v"), &[9; 32], &memory).unwrap();
        assert!(manifest.rows > 256, "the test should span several index blocks");
        for (lo, hi) in [(0, u64::MAX), (0, 500), (500, 501), (501, 1100), (101, 103), (2000, 3000), (700, 300), (500, 500)] {
            assert_eq!(sum(&view, lo, hi), naive(&solutions, lo, hi), "[{lo}, {hi})");
        }
        assert!(memory.total() > 0, "cached view blocks are charged to the process budget");
        drop(view);
        assert_eq!(memory.total(), 0, "and given back with the view");
    }

    /// Pre-grouped counts and single solutions of the same key sum into one row.
    #[test]
    fn pushed_counts_and_solutions_sum_per_key() {
        let dir = scratch("counts");
        let mut b = RangeViewBuilder::new(&dir, SORT).unwrap();
        b.push_count(TermId(5), TermId(1), 3).unwrap();
        b.push(TermId(5), TermId(1)).unwrap();
        b.push_count(TermId(5), TermId(2), 0).unwrap();
        b.push_count(TermId(6), TermId(1), 2).unwrap();
        let manifest = b.finish(&dir.join("v"), &header(&[]), 0).unwrap();
        assert_eq!((manifest.rows, manifest.solutions), (2, 6));
        let view = RangeView::open(&dir.join("v"), &[9; 32], &memory()).unwrap();
        let mut rows = Vec::new();
        view.for_each_between(TermId(0), TermId(10), |r, x, n| rows.push((r.0, x.0, n))).unwrap();
        assert_eq!(rows, [(5, 1, 4), (6, 1, 2)]);
    }

    #[test]
    fn an_empty_pattern_builds_an_empty_view() {
        let dir = scratch("empty");
        let manifest = build(&dir, &[], SORT);
        assert_eq!((manifest.rows, manifest.solutions), (0, 0));
        let view = RangeView::open(&dir.join("v"), &[9; 32], &memory()).unwrap();
        assert!(sum(&view, 0, u64::MAX).is_empty());
    }

    /// Another base, a damaged manifest, a truncated or replaced rows file, and a version-1 manifest are all refused
    /// at open.
    #[test]
    fn open_refuses_what_does_not_match() {
        let dir = scratch("refuse");
        build(&dir, &[(1, 2), (3, 4)], SORT);
        let v = dir.join("v");
        assert!(RangeView::open(&v, &[8; 32], &memory()).err().unwrap().contains("another base"));
        let manifest = std::fs::read(v.join(MANIFEST_FILE)).unwrap();
        let mut damaged = manifest.clone();
        damaged[20] ^= 1;
        std::fs::write(v.join(MANIFEST_FILE), &damaged).unwrap();
        assert!(RangeView::open(&v, &[9; 32], &memory()).is_err());
        let mut old = manifest.clone();
        old[..8].copy_from_slice(b"RDFVWM01");
        std::fs::write(v.join(MANIFEST_FILE), &old).unwrap();
        assert!(RangeView::open(&v, &[9; 32], &memory()).is_err());
        std::fs::write(v.join(MANIFEST_FILE), &manifest).unwrap();
        let rows = std::fs::read(v.join(INDEX_FILE)).unwrap();
        std::fs::write(v.join(INDEX_FILE), &rows[..rows.len() - 1]).unwrap();
        assert!(RangeView::open(&v, &[9; 32], &memory()).is_err());
        let other = scratch("refuse-other");
        build(&other, &[(1, 2), (3, 5)], SORT);
        std::fs::copy(other.join("v").join(INDEX_FILE), v.join(INDEX_FILE)).unwrap();
        assert!(RangeView::open(&v, &[9; 32], &memory()).is_err());
        std::fs::write(v.join(INDEX_FILE), &rows).unwrap();
        assert!(RangeView::open(&v, &[9; 32], &memory()).is_ok());
    }

    /// A block damaged after the view was opened (its directory still matches) is caught by the block's own checksum
    /// partway through a read: rows before it are delivered, then the walk fails, so the caller can discard the
    /// partial sums and take the normal plan.
    #[test]
    fn a_damaged_block_fails_the_read_after_earlier_rows() {
        let dir = scratch("damaged");
        let solutions: Vec<(u64, u64)> = (0..30000u64).map(|i| (100 + i, 1 + i % 7)).collect();
        build_spilling(&dir, &solutions);
        let index = dir.join("v").join(INDEX_FILE);
        let mut bytes = std::fs::read(&index).unwrap();
        let middle = bytes.len() / 2;
        bytes[middle] ^= 0x5a;
        std::fs::write(&index, &bytes).unwrap();
        let view = RangeView::open(&dir.join("v"), &[9; 32], &memory()).expect("open reads only the manifest and directory");
        let mut delivered = 0;
        let read = view.for_each_between(TermId(0), TermId(u64::MAX), |_, _, _| delivered += 1);
        assert!(read.is_err(), "the damaged block is detected");
        assert!(delivered > 0 && delivered < solutions.len(), "after at least one valid block: {delivered}");
    }

    /// A failed build leaves an existing view in place and no staging directory behind.
    #[test]
    fn a_failed_build_leaves_the_old_view() {
        let dir = scratch("failed");
        build(&dir, &[(1, 2)], SORT);
        let mut b = RangeViewBuilder::new(&dir, SORT).unwrap();
        b.push(TermId(1), TermId(2)).unwrap();
        b.solutions += 1; // the grouped counts now disagree with what was pushed
        assert!(b.finish(&dir.join("v"), &header(&[]), 0).is_err());
        assert!(!dir.join("v.tmp").exists());
        let view = RangeView::open(&dir.join("v"), &[9; 32], &memory()).unwrap();
        assert_eq!(sum(&view, 0, 10), [(2, 1)].into());
    }
    /// The rows are opened only once the manifest has been checked: a view built for another base, or with a damaged
    /// manifest, is refused without its rows file being opened (on a disk base, without joining the base's budget).
    #[test]
    fn a_refused_manifest_never_opens_the_rows() {
        let dir = scratch("refused-rows");
        build(&dir, &[(1, 2)], SORT);
        let opened = std::cell::Cell::new(false);
        let refused = RangeView::open_with(&dir.join("v"), &[8; 32], |rows| { opened.set(true); DiskIndex::<3>::open(rows) });
        assert!(refused.err().unwrap().contains("another base"));
        assert!(!opened.get(), "the rows were not opened for a refused manifest");
        assert!(RangeView::open_with(&dir.join("v"), &[9; 32], |rows| { opened.set(true); DiskIndex::<3>::open(rows) }).is_ok());
        assert!(opened.get(), "and are opened once the manifest matches");
    }
    /// A rebuild and a load exclude each other on the view-build epoch (#192 10ea9ace), with the two actually overlapping:
    /// a load is paused after pinning the epoch, a rebuild is started and reaches the point just before it moves its
    /// files, and it cannot pin the epoch until the load has cached what it read; the next load is then a fresh one.
    #[test]
    fn a_rebuild_is_never_served_a_load_from_before_it() {
        use super::super::views::{base_identity, Pause, ViewBuilder, PAUSES};
        use super::super::{Change, Store, Triple};
        use std::sync::atomic::{AtomicUsize, Ordering};
        use std::sync::Barrier;
        use triplelight_rdf::NamedNode;
        struct One;
        impl ViewBuilder for One {
            fn build_views(&self, dir: &Path, views: &Path, _: &Arc<dyn triplelight_core::storage::Snapshot>) -> io::Result<()> {
                let mut b = RangeViewBuilder::new(dir, SORT)?;
                b.push(TermId(1), TermId(2))?;
                let header = RangeViewHeader { definition: [1; 32], base: base_identity(dir)?, entailment: "simple", dataset: "default", predicates: &[] };
                b.finish(&views.join("v"), &header, 0).map(|_| ())
            }
        }
        let dir = scratch("rebuild-race");
        let db = dir.join("db");
        let store = Arc::new(Store::open_with(&db, None, Box::new(crate::DiskBase { workers: 1 })).unwrap());
        let t = Triple::new(NamedNode::new("urn:s").unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t)]).unwrap();
        store.set_view_builder(Some(Arc::new(One)));
        store.compact().unwrap();
        let (load_pinned, release_load) = (Arc::new(Barrier::new(2)), Arc::new(Barrier::new(2)));
        let rebuild_at_move = Arc::new(Barrier::new(2));
        let pinned_rebuilds = Arc::new(AtomicUsize::new(0));
        {
            let (a, b, c) = (Arc::clone(&load_pinned), Arc::clone(&release_load), Arc::clone(&rebuild_at_move));
            let mut pauses = PAUSES.lock().unwrap();
            pauses.push((db.clone(), Pause::LoadPinned, Arc::new(move || { a.wait(); b.wait(); })));
            pauses.push((db.clone(), Pause::RebuildBeforeMove, Arc::new(move || { c.wait(); })));
        }
        let loader = { let store = Arc::clone(&store); std::thread::spawn(move || store.load_range_view(&store.snapshot(), "v").unwrap()) };
        load_pinned.wait();
        let rebuilder = { let (store, pinned) = (Arc::clone(&store), Arc::clone(&pinned_rebuilds)); std::thread::spawn(move || {
            store.build_views();
            pinned.fetch_add(1, Ordering::SeqCst);
        }) };
        rebuild_at_move.wait();
        // The rebuild is at its move, the load holds the epoch: the rebuild cannot get past the pin meanwhile.
        // Observe first and assert only after both threads are released and joined, so a failure cannot hang them.
        let epoch_free = (0..50).any(|_| { let free = store.views.pin_epoch_try(); std::thread::yield_now(); free });
        let rebuilds_meanwhile = pinned_rebuilds.load(Ordering::SeqCst);
        release_load.wait();
        let before = loader.join();
        let rebuilt = rebuilder.join();
        PAUSES.lock().unwrap().retain(|(d, _, _)| d != &db);
        assert!(!epoch_free, "the rebuild must not take the epoch while the load holds it");
        assert_eq!(rebuilds_meanwhile, 0, "the rebuild waited");
        let before = before.unwrap();
        rebuilt.unwrap();
        let after = store.load_range_view(&store.snapshot(), "v").unwrap();
        assert!(!Arc::ptr_eq(&before, &after), "after the rebuild the view is loaded afresh, never the earlier load");
        drop((before, after, store));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A view built by compaction loads for a query on that base; once the query's snapshot has written a declared
    /// predicate it is refused as stale, while a write to another predicate leaves it usable.
    #[test]
    fn a_write_to_a_declared_predicate_makes_the_view_stale() {
        use super::super::{Change, Store, Triple};
        use super::super::views::{base_identity, ViewBuilder, ViewRefusal};
        use triplelight_rdf::NamedNode;
        use triplelight_core::storage::Dictionary;
        let date_iri = || triplelight_rdf::Term::from(NamedNode::new("urn:date").unwrap());
        // The declared predicate is looked up in the base being built, as the real builder does: a compaction
        // numbers terms afresh, so an ID taken from the snapshot before it may name nothing in the new base.
        struct Counted(fn() -> triplelight_rdf::Term);
        impl ViewBuilder for Counted {
            fn build_views(&self, dir: &Path, views: &Path, base: &Arc<dyn triplelight_core::storage::Snapshot>) -> io::Result<()> {
                let predicate = base.lookup(&(self.0)()).map_err(|e| io::Error::other(e.to_string()))?.ok_or_else(|| bad("declared predicate not in the base"))?;
                let mut b = RangeViewBuilder::new(dir, SORT)?;
                b.push(TermId(1), TermId(2))?;
                let header = RangeViewHeader { definition: [1; 32], base: base_identity(dir)?, entailment: "simple", dataset: "default", predicates: &[predicate] };
                b.finish(&views.join("v"), &header, 0).map(|_| ())
            }
        }
        let dir = scratch("stale");
        let store = Store::open_with(&dir.join("db"), None, Box::new(crate::DiskBase { workers: 1 })).unwrap();
        let t = |p: &str, o: &str| Triple::new(NamedNode::new("urn:s").unwrap(), NamedNode::new(p).unwrap(), NamedNode::new(o).unwrap());
        store.commit(&[(Change::Insert, t("urn:date", "urn:d1")), (Change::Insert, t("urn:other", "urn:x"))]).unwrap();
        store.set_view_builder(Some(Arc::new(Counted(date_iri))));
        store.compact().unwrap();
        let date = store.snapshot().lookup(&date_iri()).unwrap().unwrap();
        let fresh = store.load_range_view(&store.snapshot(), "v").unwrap();
        assert_eq!(fresh.view.solutions(), 1);
        assert!(fresh.view.declares(&[date]), "the manifest names the predicate by the new base's ID");
        store.commit(&[(Change::Insert, t("urn:other", "urn:y"))]).unwrap();
        assert!(store.load_range_view(&store.snapshot(), "v").is_ok(), "an unrelated write keeps the view");
        store.commit(&[(Change::Insert, t("urn:date", "urn:d2"))]).unwrap();
        let refused = store.load_range_view(&store.snapshot(), "v").err().expect("stale");
        assert_eq!(refused, ViewRefusal::Stale { predicate: date });
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
