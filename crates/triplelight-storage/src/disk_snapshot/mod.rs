//! Read-only disk-backed snapshot with an in-memory dictionary and bounded index caches.
//! Snapshot files must remain immutable while open.
mod text_index;
use super::base_format::stats_file;
#[cfg(test)]
use super::base_format::{STAGED_MANIFEST, stats_file::STATS_FILE};
/// Computes the planner statistics of a finished, unpublished base (#192): `Stats::encode()` bytes. The planner
/// crate depends on storage, so storage cannot compute them itself; the top level registers one producer per process.
pub type StatsProducer = dyn Fn(&DiskSnapshot) -> io::Result<Vec<u8>> + Send + Sync;
fn staged(producer: Box<StatsProducer>) -> Box<super::base_format::StagedProducer> {
    Box::new(move |dir: &Path, manifest: &str| producer(&DiskSnapshot::open_manifest(dir, manifest)?))
}
/// Registers the producer: from then on this process's builds write `RDFSNAP8` bases with a `stats` file. `Err` if
/// one is already registered.
pub fn set_stats_producer(producer: Box<StatsProducer>) -> io::Result<()> {
    super::base_format::set_stats_producer(staged(producer)).map_err(|_| io::Error::other("a statistics producer is already registered"))
}
#[cfg(test)]
fn set_stats_producer_on_this_thread(producer: Option<Box<StatsProducer>>) { super::base_format::set_stats_producer_on_this_thread(producer.map(staged)) }

use super::disk_index::{DiskIndex, ScanPrefetch, write_index};
use crate::memory_manager::MemoryManager;
use super::{Dictionary, MemorySnapshot, Snapshot, StorageError};
use crate::model::{Perm, TermId, TripleBatch};
use triplelight_rdf::Term;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::path::Path;
use std::sync::Arc;

use super::base_format::{ALL_ORDERS, CATALOG_FILE, FILES, QUAD_FILES, REQUIRED_ORDERS};
fn bad(s: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, s)
}
/// Hashes the exact bytes consumed by the existing manifest parser.
struct ManifestReader<R> {
    input: R,
    hash: Sha256,
}

impl<R: Read> Read for ManifestReader<R> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        let n = self.input.read(out)?;
        self.hash.update(&out[..n]);
        Ok(n)
    }
}

pub(super) fn digest(path: &Path) -> io::Result<[u8; 32]> {
    let mut f = BufReader::new(File::open(path)?);
    let mut hash = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = f.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hash.update(&buf[..n]);
    }
    Ok(hash.finalize().into())
}
/// Reads and checks the graph catalog: checksum equal to the manifest identity, strictly ascending nonzero IDs,
/// and counts that add up to the quad orders' row count.
fn read_catalog(path: &Path, identity: [u8; 32], quads: u64) -> io::Result<Vec<(TermId, u64)>> {
    let bytes = fs::read(path)?;
    if bytes.len() < 48 || &bytes[..8] != b"RDFGRA01" {
        return Err(bad("bad graph catalog"));
    }
    let (body, sum) = bytes.split_at(bytes.len() - 32);
    if Sha256::digest(body).as_slice() != sum || sum != identity {
        return Err(bad("graph catalog checksum mismatch"));
    }
    let n = u64::from_le_bytes(body[8..16].try_into().unwrap());
    if (body.len() as u64 - 16) != n.checked_mul(16).ok_or_else(|| bad("bad graph catalog"))? {
        return Err(bad("bad graph catalog length"));
    }
    let mut out: Vec<(TermId, u64)> = Vec::with_capacity(n as usize);
    let mut total = 0u64;
    for entry in body[16..].as_chunks::<16>().0 {
        let g = TermId(u64::from_le_bytes(entry[..8].try_into().unwrap()));
        let count = u64::from_le_bytes(entry[8..].try_into().unwrap());
        if g.0 == 0 || out.last().is_some_and(|&(prev, _)| prev >= g) {
            return Err(bad("graph catalog IDs not ascending"));
        }
        total = total.checked_add(count).ok_or_else(|| bad("bad graph catalog"))?;
        out.push((g, count));
    }
    if total != quads {
        return Err(bad("graph catalog counts disagree with the quad orders"));
    }
    Ok(out)
}
fn number(r: &mut impl Read) -> io::Result<u64> {
    let mut b = [0; 8];
    r.read_exact(&mut b)?;
    Ok(u64::from_le_bytes(b))
}
fn write_dictionary(source: &MemorySnapshot, path: &Path) -> io::Result<()> {
    let mut out = BufWriter::new(File::create(path)?);
    out.write_all(b"RDFDIC01")?;
    let entries = source.terms();
    out.write_all(&(entries.len() as u64).to_le_bytes())?;
    for (id, term) in entries {
        let text = term.to_string();
        out.write_all(&id.0.to_le_bytes())?;
        out.write_all(&(text.len() as u64).to_le_bytes())?;
        out.write_all(text.as_bytes())?;
    }
    out.flush()?;
    out.get_ref().sync_all()
}
fn read_dictionary(path: &Path) -> io::Result<(HashMap<Term, TermId>, HashMap<TermId, Term>)> {
    let mut input = BufReader::new(File::open(path)?);
    let mut header = [0; 8];
    input.read_exact(&mut header)?;
    if &header != b"RDFDIC01" {
        return Err(bad("bad dictionary magic"));
    }
    let n = number(&mut input)?;
    if n > 100_000_000 {
        return Err(bad("dictionary count too large"));
    }
    let (mut forward, mut reverse) = (HashMap::new(), HashMap::new());
    for _ in 0..n {
        let id = TermId(number(&mut input)?);
        let len = number(&mut input)?;
        if id.0 == 0 || len > 16_777_216 {
            return Err(bad("invalid dictionary entry"));
        }
        let mut bytes = vec![0; len as usize];
        input.read_exact(&mut bytes)?;
        let term: Term = std::str::from_utf8(&bytes)
            .map_err(|_| bad("invalid term UTF-8"))?
            .parse()
            .map_err(|_| bad("invalid term"))?;
        if forward.insert(term.clone(), id).is_some() || reverse.insert(id, term).is_some() {
            return Err(bad("duplicate dictionary entry"));
        }
    }
    let mut extra = [0];
    if input.read(&mut extra)? != 0 {
        return Err(bad("dictionary trailing bytes"));
    }
    Ok((forward, reverse))
}
/// Build a new immutable disk snapshot from a consistent read snapshot using scratch-backed sorting.
pub fn write_disk_snapshot(dir: impl AsRef<Path>, source: &dyn Snapshot) -> io::Result<()> {
    super::external_build::from_snapshot(dir.as_ref(), source)
}
/// Build a base of a whole dataset (task #36): the default graph plus every named graph as `RDFSNAP5`, or a plain
/// `RDFSNAP4` base when there are no named graphs.
pub fn write_disk_dataset(dir: impl AsRef<Path>, source: &dyn triplelight_core::storage::DatasetView) -> io::Result<()> {
    super::external_build::from_dataset(dir.as_ref(), source)
}
/// Build a new immutable disk snapshot from N-Triples using scratch-backed sorting.
pub fn build_disk_snapshot(dir: impl AsRef<Path>, source: Option<&Path>) -> io::Result<()> {
    adaptive(
        dir.as_ref(),
        source,
        std::thread::available_parallelism().map_or(1, |n| n.get()),
    )
}
/// Build from N-Triples with an explicit number of ingestion workers.
pub fn build_disk_snapshot_with_workers(dir: impl AsRef<Path>, source: Option<&Path>, workers: usize) -> io::Result<()> {
    if workers == 0 { return Err(io::Error::new(io::ErrorKind::InvalidInput, "workers must be positive")); }
    adaptive(dir.as_ref(), source, workers)
}
/// The orders the base in `dir` keeps (bits of `Perm::ALL` positions): its RDFSNAP6 order set, or all six.
pub(super) fn kept_orders(dir: &Path) -> io::Result<u8> {
    let mut head = [0u8; 9];
    let mut manifest = File::open(dir.join("MANIFEST"))?;
    manifest.read_exact(&mut head[..8])?;
    if &head[..8] != b"RDFSNAP6" && &head[..8] != b"RDFSNAP7" { return Ok(ALL_ORDERS) }
    manifest.read_exact(&mut head[8..])?;
    Ok(head[8])
}
/// Persistent Store base format backed by immutable checksummed disk indexes.
pub struct DiskBase {
    pub workers: usize,
}
impl crate::store::BaseFormat for DiskBase {
    fn write(&self, dir: &Path, src: &dyn Snapshot) -> io::Result<()> {
        write_disk_snapshot(dir, src)
    }
    fn import(&self, dir: &Path, ntriples: Option<&Path>) -> io::Result<()> {
        adaptive(dir, ntriples, self.workers)
    }
    fn open(&self, dir: &Path) -> io::Result<std::sync::Arc<dyn Snapshot>> {
        Ok(std::sync::Arc::new(DiskSnapshot::open(dir)?))
    }
    fn holds_named_graphs(&self) -> bool { true }
    fn write_dataset(&self, dir: &Path, src: &crate::store::Overlay) -> io::Result<()> {
        write_disk_dataset(dir, src)
    }
    fn rewrite(&self, previous: &Path, dir: &Path, src: &crate::store::Overlay, dataset: bool) -> io::Result<()> {
        // The new base keeps the previous base's orders, whatever this process's build setting.
        let orders = kept_orders(previous)?;
        if dataset {
            super::external_build::from_dataset_keeping(dir, src, orders)
        } else {
            super::external_build::from_snapshot_keeping(dir, src, orders)
        }
    }
    fn open_dataset(&self, dir: &Path) -> io::Result<(std::sync::Arc<dyn Snapshot>, Vec<(TermId, std::sync::Arc<dyn Snapshot>)>)> {
        let snap = std::sync::Arc::new(DiskSnapshot::open(dir)?);
        let named = snap.graph_names().into_iter().map(|g| {
            let view = snap.graph_view(g).expect("a listed graph has a view");
            (g, std::sync::Arc::new(view) as std::sync::Arc<dyn Snapshot>)
        }).collect();
        Ok((snap, named))
    }
}
enum DictionaryBackend {
    Legacy {
        forward: HashMap<Term, TermId>,
        reverse: HashMap<TermId, Term>,
    },
    Lazy {
        by_term: super::lazy_dictionary::LazyIndex,
        by_id: super::lazy_dictionary::LazyIndex,
    },
    /// One file in ID order serving both lookups (manifest `RDFSNAP4`).
    Unified(super::lazy_dictionary::LazyIndex),
}
pub struct DiskSnapshot {
    /// The base directory: derived-order regrouping spills large groups into scratch here (on the store's device,
    /// not a tmpfs `/tmp` whose pages a cgroup charges as memory).
    dir: std::path::PathBuf,
    dictionary: DictionaryBackend,
    text_index: std::sync::OnceLock<Option<crate::store::text_postings::TextIndex>>,
    manifest_sha: [u8; 32],
    /// The six triple orders in `Perm::ALL` order; `None` for an order this base does not keep (SOP and OPS are then
    /// served from the others, see `derived_order`).
    indexes: Vec<Option<DiskIndex>>,
    read_ahead: bool,
    /// Named graphs (`RDFSNAP5` only): the six graph-first quad orders and the catalog `(graph ID, triples)`,
    /// ascending by ID.
    named: Option<NamedBase>,
    seek_memo: super::derived_order::SeekMemo,
    /// `Snapshot::object_memo`: a base never changes, so the memo lives as long as it.
    object_memo: triplelight_core::storage::ObjectMemo,
    /// The base holds an RDF 1.2 term (manifest `RDFSNAP7`).
    rdf12: bool,
    /// `RDFSNAP7` only: rows `(triple term, s, p, o)` sorted by term ID (`Dictionary::triple_term_parts`).
    #[cfg_attr(not(feature = "rdf-12"), allow(dead_code))] // only RDF 1.2 builds open RDFSNAP7
    triple_terms: Option<DiskIndex<4>>,
    /// The memory budget (L3) the index caches charge; scans reserve read-ahead buffers from it.
    memory: std::sync::Arc<crate::memory_manager::MemoryManager>,
    /// The resident directory bytes (index files and dictionary), held in `memory` for this base's whole life
    /// (#177/L3); released when the snapshot drops. `None` only while `open` is still building the snapshot.
    resident: Option<crate::memory_manager::Reservation>,
    /// The byte budget the index files' block caches share (#105), with the shares and per-file share it was opened
    /// with; files opened later (a view's index, `join_block_budget`) join it as late members.
    block_budget: (std::sync::Arc<crate::disk_index::SharedBlockBudget>, usize, u64),
    /// `RDFSNAP8`: the statistics trailer and the manifest's core-prefix SHA-256 (`persisted_stats`).
    stats: Option<(stats_file::Written, [u8; 32])>,
}
/// File name of the triple-term parts table of an `RDFSNAP7` base.
use super::base_format::TRIPLE_TERMS_FILE;
struct NamedBase {
    /// The graph-first quad orders, in `Perm::ALL` order of their triple part; `None` as for `indexes`.
    quads: Vec<Option<DiskIndex<4>>>,
    catalog: Vec<(TermId, u64)>,
}
impl DiskSnapshot {
    /// Writes a new snapshot; the manifest is written last and old paths are never replaced.
    pub fn create(dir: impl AsRef<Path>, source: &MemorySnapshot) -> io::Result<()> {
        let dir = dir.as_ref();
        fs::create_dir(dir)?;
        write_dictionary(source, &dir.join(FILES[0]))?;
        let (term_identity, id_identity) = super::lazy_dictionary::convert_legacy(dir)?;
        let mut identities = vec![term_identity, id_identity];
        for (i, name) in FILES[1..].iter().enumerate() {
            let file = File::create(dir.join(name))?;
            let mut out = BufWriter::new(file);
            write_index(&mut out, source.index_rows(i))?;
            out.flush()?;
            out.get_ref().sync_all()?;
            let index = DiskIndex::<3>::open(dir.join(name))?;
            index.validate()?;
            identities.push(index.identity());
        }
        let mut manifest = BufWriter::new(File::create(dir.join("MANIFEST"))?);
        // Deliberately RDFSNAP3: this path writes a legacy dictionary in memory-ID order, which is not term-text
        // order, so it cannot become the unified layout without a sort. Production builds (external) write RDFSNAP4.
        manifest.write_all(b"RDFSNAP3")?;
        for identity in identities {
            manifest.write_all(&identity)?;
        }
        manifest.flush()?;
        manifest.get_ref().sync_all()?;
        File::open(dir)?.sync_all()?;
        File::open(
            dir.parent()
                .filter(|p| !p.as_os_str().is_empty())
                .unwrap_or(Path::new(".")),
        )?
        .sync_all()?;
        Ok(())
    }
    /// Resident directory bytes of the whole base, `(index files, dictionary)` (#162 memory breakdown): what it keeps
    /// outside the cache budget for its whole life. A legacy in-memory dictionary (RDFSNAP2) reports 0 here.
    pub fn directory_bytes(&self) -> (usize, usize) {
        let index = self.indexes.iter().flatten().map(DiskIndex::directory_bytes).sum::<usize>()
            + self.named.as_ref().map_or(0, |n| n.quads.iter().flatten().map(|q| q.directory_bytes()).sum::<usize>())
            + self.triple_terms.as_ref().map_or(0, |t| t.directory_bytes());
        let dictionary = match &self.dictionary {
            DictionaryBackend::Unified(u) => u.directory_bytes(),
            DictionaryBackend::Lazy { by_term, by_id } => by_term.directory_bytes() + by_id.directory_bytes(),
            DictionaryBackend::Legacy { .. } => 0,
        };
        (index, dictionary)
    }
    /// Checks the dictionary, index lengths and checksummed block directories. Data blocks are checked on cache miss.
    /// Files must remain immutable after opening; previously cached blocks are not re-read automatically.
    pub fn open(dir: impl AsRef<Path>) -> io::Result<Self> {
        Self::open_in(dir.as_ref(), "MANIFEST", crate::process_memory())
    }
    /// `open` charging the given memory budget (L3) instead of a manager of its own, so a server can hand every
    /// store one shared manager. The base's resident directory bytes are held in it for the snapshot's whole life.
    pub fn open_with_memory(dir: impl AsRef<Path>, memory: std::sync::Arc<crate::memory_manager::MemoryManager>) -> io::Result<Self> {
        Self::open_in(dir.as_ref(), "MANIFEST", memory)
    }
    /// The persisted planner statistics of an `RDFSNAP8` base (#192): the `stats` payload when the manifest's trailer
    /// names one, it fits the cap and every check holds (`stats_file::read`), else `None` and the caller computes them.
    /// The cap is limit/8 of this base's memory budget (the two-level directory rule) and never above
    /// `stats_file::MAX_FILE`. The payload's bytes are held in the budget's `Pool::Resident` from before the read; the
    /// loader keeps the hold beside the decoded statistics and adds to it if they are larger than the payload.
    pub fn persisted_stats(&self) -> Option<PersistedStats> {
        let (trailer, core) = self.stats?;
        let cap = stats_cap(self.memory.limit());
        if trailer.len > cap {
            eprintln!("warning: persisted statistics ({} bytes) exceed limit/8 of the memory budget ({cap} bytes): recomputing", trailer.len);
            return None;
        }
        let mut hold = self.memory.hold_resident(trailer.len as usize);
        let payload = stats_file::read(&self.dir, Some(trailer), core, cap)?;
        hold.shrink(hold.bytes().saturating_sub(payload.len()));
        Some(PersistedStats { payload, hold, extra: None, memory: std::sync::Arc::clone(&self.memory), cap })
    }
    /// `open` from the manifest file `name` (the build opens a staged base from `STAGED_MANIFEST` this way).
    fn open_manifest(dir: &Path, name: &str) -> io::Result<Self> { Self::open_in(dir, name, crate::process_memory()) }
    fn open_in(dir: &Path, name: &str, memory: std::sync::Arc<crate::memory_manager::MemoryManager>) -> io::Result<Self> {
        let mut manifest = ManifestReader {
            input: BufReader::new(File::open(dir.join(name))?),
            hash: Sha256::new(),
        };
        let mut magic = [0; 8];
        manifest.read_exact(&mut magic)?;
        // RDFSNAP2: one legacy dictionary file; RDFSNAP3: dictionary.term + dictionary.id; RDFSNAP4: one unified file.
        let version = match &magic {
            b"RDFSNAP2" => 2,
            b"RDFSNAP3" => 3,
            b"RDFSNAP4" => 4,
            b"RDFSNAP5" => 5,
            b"RDFSNAP6" => 6,
            // RDFSNAP7 (task #101): RDFSNAP6's layout, for a base holding RDF 1.2 terms.
            b"RDFSNAP7" if cfg!(feature = "rdf-12") => 7,
            b"RDFSNAP7" => return Err(io::Error::new(io::ErrorKind::Unsupported, "this store holds RDF 1.2 terms; open it with a build that has the rdf-12 feature")),
            // RDFSNAP8 (#192, generation 7): RDFSNAP6's layout plus an RDF 1.2 flag byte, then a statistics trailer.
            b"RDFSNAP8" => 8,
            _ => return Err(bad("bad snapshot manifest or version")),
        };
        // RDFSNAP6 (task #73): a byte of kept orders (bit i = `Perm::ALL[i]`, at least `REQUIRED_ORDERS`), a byte that
        // is 1 when the base holds named graphs (else 0), then the RDFSNAP4/5 identities of only the kept orders.
        let (orders, named_graphs) = if version >= 6 {
            let mut flags = [0u8; 2];
            manifest.read_exact(&mut flags)?;
            if flags[0] & !ALL_ORDERS != 0 || flags[0] & REQUIRED_ORDERS != REQUIRED_ORDERS || flags[1] > 1 {
                return Err(bad("bad RDFSNAP6 order set"));
            }
            (flags[0], flags[1] == 1)
        } else {
            (ALL_ORDERS, version == 5)
        };
        // RDFSNAP8: whether the base holds RDF 1.2 terms (RDFSNAP7's meaning), as a third flag byte.
        let rdf12_base = version == 7 || (version == 8 && {
            let mut flag = [0u8];
            manifest.read_exact(&mut flag)?;
            if flag[0] > 1 { return Err(bad("bad RDFSNAP8 flags")) }
            if flag[0] == 1 && !cfg!(feature = "rdf-12") {
                return Err(io::Error::new(io::ErrorKind::Unsupported, "this store holds RDF 1.2 terms; open it with a build that has the rdf-12 feature"));
            }
            flag[0] == 1
        });
        let kept = |slot: usize| orders & (1 << slot) != 0;
        let order_count = orders.count_ones() as usize;
        // Cache shares: three for the dictionary and one per kept order file (9, or 15 with the six quad orders, for
        // a six-order base), so a base that keeps fewer orders gives the rest more cache instead of leaving it unused.
        let shares = 3 + order_count + if named_graphs { order_count } else { 0 };
        // RDFSNAP5: the RDFSNAP4 identities, then six quad orders and the catalog.
        let mut expected = vec![[0u8; 32]; if version == 3 { 2 } else { 1 } + order_count + if named_graphs { order_count + 1 } else { 0 } + usize::from(rdf12_base)];
        let last = expected.len() - 1;
        for (i, item) in expected.iter_mut().enumerate() {
            match manifest.read_exact(item) {
                // RDFSNAP7 bases written before the parts table existed (unreleased, `rdf-12` builds of e51312ec)
                // end one identity early.
                Err(e) if version == 7 && i == last && e.kind() == io::ErrorKind::UnexpectedEof => {
                    return Err(bad("RDFSNAP7 base without a triple-term table: rebuild it"));
                }
                r => r?,
            }
        }
        // RDFSNAP8: the statistics trailer. The statistics file binds to the core prefix read so far (magic, flags and
        // identities), which avoids a manifest <-> stats hash cycle; the base's identity hashes the whole manifest.
        let stats = if version == 8 {
            let core: [u8; 32] = manifest.hash.clone().finalize().into();
            let mut present = [0u8];
            manifest.read_exact(&mut present)?;
            match present[0] {
                0 => None,
                1 => {
                    let len = number(&mut manifest)?;
                    let mut sha256 = [0u8; 32];
                    manifest.read_exact(&mut sha256)?;
                    Some((stats_file::Written { len, sha256 }, core))
                }
                _ => return Err(bad("bad RDFSNAP8 statistics trailer")),
            }
        } else {
            None
        };
        let mut extra = [0];
        if manifest.read(&mut extra)? != 0 {
            return Err(bad("manifest trailing bytes"));
        }
        let manifest_sha = manifest.hash.finalize().into();
        let (dictionary, index_offset) = if version >= 4 {
            use super::lazy_dictionary::{DictionaryCache, LazyIndex, Order, UNIFIED_FILE};
            let unified = LazyIndex::open_shared(&dir.join(UNIFIED_FILE), Order::Unified, DictionaryCache::with_shares(shares, std::sync::Arc::clone(&memory)))?;
            if unified.identity() != expected[0] {
                return Err(bad("dictionary directory checksum mismatch"));
            }
            (DictionaryBackend::Unified(unified), 1)
        } else if version == 3 {
            use super::lazy_dictionary::{DictionaryCache, LazyIndex, Order};
            let cache = DictionaryCache::with_shares(crate::disk_index::DEFAULT_SHARES, std::sync::Arc::clone(&memory));
            let by_term = LazyIndex::open_shared(&dir.join("dictionary.term"), Order::Term, std::sync::Arc::clone(&cache))?;
            let by_id = LazyIndex::open_shared(&dir.join("dictionary.id"), Order::Id, cache)?;
            if by_term.identity() != expected[0] || by_id.identity() != expected[1] {
                return Err(bad("dictionary directory checksum mismatch"));
            }
            (DictionaryBackend::Lazy { by_term, by_id }, 2)
        } else {
            if digest(&dir.join(FILES[0]))? != expected[0] {
                return Err(bad("dictionary checksum mismatch"));
            }
            let (forward, reverse) = read_dictionary(&dir.join(FILES[0]))?;
            (DictionaryBackend::Legacy { forward, reverse }, 1)
        };
        let mut indexes = Vec::new();
        // With the six quad orders, every index takes a smaller share so the snapshot stays within its cache budget.
        // The index files share their shares as one byte budget (#105), each keeping half of its own as a floor.
        let index_files = order_count + if named_graphs { order_count } else { 0 };
        let share = crate::disk_index::cache_budget_mb() as u64 * 1024 * 1024 / shares.max(1) as u64;
        let budget = crate::disk_index::SharedBlockBudget::in_memory(share * index_files as u64, std::sync::Arc::clone(&memory));
        let mut identities = expected[index_offset..].iter();
        for (i, name) in FILES[1..].iter().enumerate() {
            if !kept(i) { indexes.push(None); continue }
            let index = DiskIndex::<3>::open_in_budget(dir.join(name), shares, &budget, share / 2)?;
            if Some(&index.identity()) != identities.next() {
                return Err(bad("index directory checksum mismatch"));
            }
            indexes.push(Some(index));
        }
        let rows = indexes[0].as_ref().map_or(0, DiskIndex::len);
        if indexes.iter().flatten().any(|index| index.len() != rows) {
            return Err(bad("index counts differ"));
        }
        let named = if named_graphs {
            let mut quads = Vec::new();
            for (i, name) in QUAD_FILES.iter().enumerate() {
                if !kept(i) { quads.push(None); continue }
                let index = DiskIndex::<4>::open_in_budget(dir.join(name), shares, &budget, share / 2)?;
                if Some(&index.identity()) != identities.next() {
                    return Err(bad("quad index directory checksum mismatch"));
                }
                quads.push(Some(index));
            }
            let rows = quads[0].as_ref().map_or(0, DiskIndex::len);
            if quads.iter().flatten().any(|q| q.len() != rows) {
                return Err(bad("quad index counts differ"));
            }
            let catalog = read_catalog(&dir.join(CATALOG_FILE), *identities.next().expect("sized above"), rows)?;
            Some(NamedBase { quads, catalog })
        } else {
            None
        };
        // Every index file is registered: the shared budget can freeze its member list.
        budget.seal();
        // RDFSNAP7 (and RDFSNAP8 with its RDF 1.2 flag): the triple-term parts table, the last identity.
        let triple_terms = if rdf12_base {
            let index = DiskIndex::<4>::open(dir.join(TRIPLE_TERMS_FILE))?;
            if Some(&index.identity()) != identities.next() {
                return Err(bad("triple-term table checksum mismatch"));
            }
            Some(index)
        } else {
            None
        };
        Self {
            dictionary,
            text_index: Default::default(),
            manifest_sha,
            indexes,
            read_ahead: matches!(std::env::var("TRIPLELIGHT_SCAN_READ_AHEAD").as_deref(), Ok("1")),
            named,
            seek_memo: Default::default(),
            object_memo: Default::default(),
            dir: dir.to_path_buf(),
            rdf12: rdf12_base,
            triple_terms,
            memory,
            resident: None,
            block_budget: (budget, shares, share),
            stats,
        }.hold_directories()
    }
    /// Holds the base's resident directory bytes in its memory budget (always succeeds: the caches shrink around
    /// them), and warns when the resident bytes of every store sharing the budget then pass limit/8, where the L2
    /// design switches to a two-level directory.
    ///
    /// Opening refuses (`ErrorKind::OutOfMemory`, naming the bytes) when the directories, beside what the budget
    /// already holds resident, exceed its limit: a store that cannot fit its own directories fails cleanly at open
    /// instead of being killed later (#192, the 480 MiB startup run).
    fn hold_directories(mut self) -> io::Result<Self> {
        let (index, dictionary) = self.directory_bytes();
        let held = index + dictionary;
        // Check and hold are not one atomic step: two opens racing can both pass. Opens are rare (start, compaction).
        let already = self.memory.used(crate::memory_manager::Pool::Resident);
        if already.saturating_add(held) > self.memory.limit() {
            return Err(io::Error::new(io::ErrorKind::OutOfMemory, format!(
                "store directories need {held} bytes (index {index}, dictionary {dictionary}) beside {already} already \
                 resident, over the memory budget of {} bytes: open refused",
                self.memory.limit()
            )));
        }
        self.resident = Some(self.memory.hold_resident(held));
        if self.resident_over_threshold() {
            eprintln!(
                "warning: resident bytes of all open stores ({}; this store's directories: index {index}, dictionary \
                 {dictionary}) exceed limit/8 of the memory budget ({} bytes): two-level directory threshold crossed",
                self.memory.used(crate::memory_manager::Pool::Resident),
                self.memory.limit()
            );
        }
        Ok(self)
    }
    /// Whether the resident bytes held in this base's memory budget, by every store sharing it, exceed limit/8 (the
    /// two-level directory threshold of the L2 design), for gate runs to record.
    pub fn resident_over_threshold(&self) -> bool {
        exceeds_two_level_threshold(self.memory.used(crate::memory_manager::Pool::Resident), self.memory.limit())
    }
}
impl DiskSnapshot {
    /// Opens a three-column index file of this base's (a view's rows, #192 views v2) inside the base's shared block
    /// budget, as a late member with the floor a base file has (half its share): its blocks compete with the base's
    /// under the one CLOCK hand and charge the same memory manager. Dropping the index leaves the budget and gives
    /// back every byte its cache was charged.
    pub(crate) fn join_block_budget(&self, path: &Path) -> io::Result<DiskIndex<3>> {
        let (budget, shares, share) = &self.block_budget;
        DiskIndex::<3>::open_in_budget(path, *shares, budget, share / 2)
    }
}
/// The L2 design's two-level directory threshold: resident directory bytes above limit/8 of the memory budget.
fn exceeds_two_level_threshold(bytes: usize, limit: usize) -> bool { bytes.saturating_mul(8) > limit }
/// The largest statistics file a base reads: limit/8 of its memory budget, and never above `stats_file::MAX_FILE`.
fn stats_cap(limit: usize) -> u64 { ((limit / 8) as u64).min(stats_file::MAX_FILE) }
/// Statistics read from an `RDFSNAP8` base (`DiskSnapshot::persisted_stats`) and their bytes, held in the base's
/// memory budget (`Pool::Resident`) until `hold` drops.
pub struct PersistedStats {
    pub payload: Vec<u8>,
    /// The payload's bytes, then (after `hold_decoded`) up to the decoded statistics' bytes.
    hold: crate::memory_manager::Reservation,
    /// Decoded bytes beyond the payload's (`hold_decoded`); `hold_resident` because a grow could fail on a full budget.
    extra: Option<crate::memory_manager::Reservation>,
    /// The budget both holds are in.
    memory: std::sync::Arc<crate::memory_manager::MemoryManager>,
    /// The cap the payload was read under (`stats_cap`); the decoded statistics must fit it too (Kaiming b09204e2).
    cap: u64,
}
impl PersistedStats {
    /// Bytes held in the budget for these statistics now.
    pub fn held(&self) -> usize { self.hold.bytes() + self.extra.as_ref().map_or(0, |e| e.bytes()) }
    /// Holds exactly the decoded statistics' `heap_bytes` once the loader has decoded them. Returns false, changing
    /// nothing, when they pass the cap the payload was read under (limit/8 of the budget): the loader then drops the
    /// decoded statistics and this value (releasing every hold), logs once and computes the statistics, as for an
    /// oversized file. Keep this value for as long as the decoded statistics live.
    #[must_use]
    pub fn hold_decoded(&mut self, heap_bytes: usize) -> bool {
        if heap_bytes as u64 > self.cap { return false }
        self.extra = None;
        let held = self.hold.bytes();
        if heap_bytes > held {
            self.extra = Some(self.memory.hold_resident(heap_bytes - held));
        } else {
            self.hold.shrink(held - heap_bytes);
        }
        true
    }
}
impl DiskSnapshot {
    /// The memory budget (L3) this base's index caches charge: a scan takes its read-ahead buffers from it with
    /// `try_reserve(Pool::Pipeline, ..)`, which the caches then leave free, and never displaces a cached block.
    pub fn memory(&self) -> &std::sync::Arc<crate::memory_manager::MemoryManager> { &self.memory }
    /// Exhaustive, exact verification. The phases run in this order because the later ones rely on the earlier:
    /// 1. Dictionary: every term-order entry `(id, term)` must equal `by_id[id]`, adjacent term-order terms must
    ///    differ, and both indexes must hold the same number of entries. The term index is strictly sorted, so its
    ///    N terms are distinct and map injectively into the ID index; with equal counts the two are one bijection,
    ///    and no reverse lookup is needed.
    /// 2. Indexes (in parallel): every block re-read and validated (strictly sorted, so no duplicate rows), and all
    ///    six indexes have the same row count.
    /// 3. Permutations (in parallel): every row of every order is in SPO. With phase 2 (no duplicates, equal counts)
    ///    this makes all six orders the same triple set.
    /// 4. References: every ID in SPO resolves in the dictionary. Because of phases 2 and 3 this covers every ID in
    ///    every order. Do not reorder these phases.
    pub fn verify(&self) -> io::Result<()> {
        use rayon::prelude::*;
        if let DictionaryBackend::Unified(unified) = &self.dictionary {
            // Every block decode already enforces: one kind per block, strictly increasing IDs and, inside a kind,
            // strictly increasing term text that agrees with the kind. That makes (ID <-> term) one bijection and
            // `find_term` exact, so a single pass over all blocks is the whole dictionary check.
            unified.clear_cache()?;
            let count = unified.check_text_order()?;
            if count == 0 && !self.index(Perm::Spo).is_empty() {
                return Err(bad("dictionary is empty but the indexes are not"));
            }
            // RDFSNAP7: the parts table has exactly one row per triple term (kind 4), in ID order, and each row's
            // parts are that term's subject, predicate and object.
            #[cfg(feature = "rdf-12")]
            if let Some(table) = &self.triple_terms {
                table.validate()?;
                let mut row = 0u64;
                unified.for_each_of_kind(crate::model::id_tag::TRIPLE_TERM, &mut |id, term| {
                    let Term::Triple(t) = term else { return Err(bad("kind 4 entry is not a triple term")) };
                    if row >= table.len() { return Err(bad("triple-term table is missing a row")) }
                    let [tt, s, p, o] = table.get(row)?;
                    let parts: [Term; 3] = [t.subject.clone().into(), t.predicate.clone().into(), t.object.clone()];
                    if tt != id || [s, p, o].iter().zip(&parts).any(|(&pid, part)| self.resolve(pid).ok().as_ref() != Some(part)) {
                        return Err(bad("triple-term table disagrees with the dictionary"));
                    }
                    row += 1;
                    Ok(())
                })?;
                if row != table.len() { return Err(bad("triple-term table has extra rows")) }
            }
        }
        if let DictionaryBackend::Lazy { by_term, by_id } = &self.dictionary {
            by_term.clear_cache()?;
            by_id.clear_cache()?;
            let mut term_count = 0u64;
            let mut previous: Option<Term> = None;
            by_term.for_each(&mut |id, term| {
                if previous.as_ref() == Some(term) {
                    return Err(bad("dictionary term index repeats a term"));
                }
                let mut found = None;
                by_id.with_id(id, &mut |v| found = Some(v.into_owned()))?;
                if found.as_ref() != Some(term) {
                    return Err(bad("dictionary index disagreement"));
                }
                previous = Some(term.clone());
                term_count += 1;
                Ok(())
            })?;
            let mut id_count = 0u64;
            by_id.for_each(&mut |_, _| {
                id_count += 1;
                Ok(())
            })?;
            if term_count != id_count {
                return Err(bad("dictionary index count mismatch"));
            }
        }
        // Phase 2.
        self.indexes.par_iter().flatten().try_for_each(|index| -> io::Result<()> {
            index.clear_cache()?;
            index.validate()
        })?;
        let rows = self.index(Perm::Spo).len();
        if self.indexes.iter().flatten().any(|index| index.len() != rows) {
            return Err(bad("permutation row counts differ"));
        }
        // Phase 3.
        self.verify_permutations()?;
        // Phase 4: SPO only, skipping an ID equal to the previous row's in the same column.
        let spo = self.index(Perm::Spo);
        let mut last = [None; 3];
        for i in 0..spo.len() {
            for (k, id) in spo.get(i)?.into_iter().enumerate() {
                if last[k] != Some(id) {
                    self.with_term(id, &mut |_| ())?;
                    last[k] = Some(id);
                }
            }
        }
        self.verify_named()
    }
    /// Phases 2-4 for the named graphs (`RDFSNAP5`): every quad block, every quad order's rows in G+SPO, every ID
    /// of G+SPO in the dictionary, every catalog ID an IRI with the triple count G+SPO holds for it.
    fn verify_named(&self) -> io::Result<()> {
        use rayon::prelude::*;
        let Some(named) = &self.named else { return Ok(()) };
        named.quads.par_iter().flatten().try_for_each(|index| -> io::Result<()> {
            index.clear_cache()?;
            index.validate()
        })?;
        let base = named.quads[0].as_ref().expect("a base keeps GSPO");
        if named.quads.iter().flatten().any(|q| q.len() != base.len()) {
            return Err(bad("quad index counts differ"));
        }
        Perm::ALL.par_iter().enumerate().try_for_each(|(slot, &perm)| -> io::Result<()> {
            let Some(index) = &named.quads[slot] else { return Ok(()) };
            let order = perm.order();
            for i in 0..index.len() {
                let row = index.get(i)?;
                let mut gspo = [row[0], TermId(0), TermId(0), TermId(0)];
                for k in 0..3 { gspo[1 + order[k]] = row[1 + k] }
                let matching = base.range(&gspo)?;
                if matching.end - matching.start != 1 {
                    return Err(bad("quad order contents disagree"));
                }
            }
            Ok(())
        })?;
        let mut last = [None; 4];
        for i in 0..base.len() {
            for (k, id) in base.get(i)?.into_iter().enumerate() {
                if last[k] != Some(id) {
                    self.with_term(id, &mut |_| ())?;
                    last[k] = Some(id);
                }
            }
        }
        for &(g, count) in &named.catalog {
            let mut iri = false;
            self.with_term(g, &mut |t| iri = matches!(t, triplelight_rdf::TermRef::NamedNode(_)))?;
            let range = base.range(&[g])?;
            if !iri || range.end - range.start != count {
                return Err(bad("graph catalog disagrees with the quad orders"));
            }
        }
        Ok(())
    }
    /// The named graphs of this base, ascending by ID, empty graphs included (none unless `RDFSNAP5`).
    pub fn graph_names(&self) -> Vec<TermId> {
        self.named.as_ref().map_or_else(Vec::new, |n| n.catalog.iter().map(|&(g, _)| g).collect())
    }
    /// A read view of named graph `g`, or `None` if the catalog does not list it.
    pub fn graph_view(self: &std::sync::Arc<Self>, g: TermId) -> Option<DiskGraph> {
        let named = self.named.as_ref()?;
        named.catalog.binary_search_by_key(&g, |&(id, _)| id).ok()?;
        Some(DiskGraph { snap: std::sync::Arc::clone(self), g, seek_memo: Default::default() })
    }
    /// Exhaustively check that every row of every permutation is in SPO (the six orders in parallel). Together with
    /// strictly sorted indexes of equal length (`verify` phase 2) this means all permutations hold the same set.
    /// This can be expensive; open() does not perform it.
    pub fn verify_permutations(&self) -> io::Result<()> {
        use rayon::prelude::*;
        let base = self.index(Perm::Spo);
        Perm::ALL.par_iter().try_for_each(|&perm| -> io::Result<()> {
            let Some(index) = self.kept(perm) else { return Ok(()) };
            let order = perm.order();
            for i in 0..index.len() {
                let row = index.get(i)?;
                let mut spo = [TermId(0); 3];
                for k in 0..3 {
                    spo[order[k]] = row[k];
                }
                let matching = base.range(&spo)?;
                if matching.end - matching.start != 1 {
                    return Err(bad("permutation contents disagree"));
                }
            }
            Ok(())
        })
    }
    pub(crate) fn manifest_identity(&self) -> [u8; 32] { self.manifest_sha }
    /// This base with its wide tables (#140), kept beside it as `tables.v1` and bound to its manifest identity: read
    /// when that file matches, else built and, when `persist`, written (`WithTables::open_persisted`). A store opened
    /// read-only passes `persist` false and never writes to the base directory.
    pub fn with_tables(self, options: crate::wide_tables::BuildOptions, persist: bool)
        -> io::Result<(crate::wide_tables::WithTables<DiskSnapshot>, crate::wide_tables::TablesSource)> {
        let (dir, base) = (self.dir.clone(), self.manifest_sha);
        crate::wide_tables::WithTables::open_persisted(self, &dir, base, options, persist)
    }

    /// Visits stored literals in ID order without populating the query dictionary cache.
    pub(crate) fn visit_unified_literals(&self, visit: &mut dyn FnMut(TermId, &triplelight_rdf::Literal) -> io::Result<()>) -> io::Result<()> {
        match &self.dictionary {
            DictionaryBackend::Unified(dictionary) => dictionary.for_each_literal_uncached(visit),
            _ => Err(io::Error::new(io::ErrorKind::Unsupported, "text index requires a unified disk dictionary")),
        }
    }

    fn kept(&self, perm: Perm) -> Option<&DiskIndex> {
        self.indexes[Perm::ALL.iter().position(|x| *x == perm).unwrap()].as_ref()
    }
    /// A kept order. SPO, PSO, POS and OSP are always kept.
    fn index(&self, perm: Perm) -> &DiskIndex {
        self.kept(perm).expect("a base keeps every order it is asked for directly")
    }
}
impl Dictionary for DiskSnapshot {
    /// From the `triple_terms` table: one block read. A base without the table (anything but `RDFSNAP7`) holds no
    /// triple term.
    #[cfg(feature = "rdf-12")]
    fn triple_term_parts(&self, id: TermId) -> Result<Option<[TermId; 3]>, StorageError> {
        let Some(table) = &self.triple_terms else { return Ok(None) };
        let range = table.range(&[id])?;
        if range.is_empty() { return Ok(None) }
        let [_, s, p, o] = table.get(range.start)?;
        Ok(Some([s, p, o]))
    }
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        match &self.dictionary {
            DictionaryBackend::Legacy { forward, .. } => Ok(forward.get(term).copied()),
            DictionaryBackend::Lazy { by_term, .. } => {
                Ok(by_term.find(term.to_string().as_bytes())?.map(|v| v.0))
            }
            DictionaryBackend::Unified(unified) => Ok(unified.find_term(term.to_string().as_bytes())?.map(|v| v.0)),
        }
    }
    /// Only the unified dictionary (`RDFSNAP4` and later) keeps a kind's IDs in term-text order; the legacy and
    /// two-file layouts number terms in load order.
    fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> {
        use crate::model::id_tag::LITERAL;
        match &self.dictionary {
            DictionaryBackend::Unified(unified) => Ok(Some(
                unified.text_lower_bound(LITERAL, text.as_bytes(), strict)?.unwrap_or(TermId((LITERAL + 1) << 60)),
            )),
            DictionaryBackend::Legacy { .. } | DictionaryBackend::Lazy { .. } => Ok(None),
        }
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        let mut value = None;
        self.with_term(id, &mut |v| value = Some(v.into_owned()))?;
        value.ok_or_else(|| bad("dictionary callback not invoked"))
    }
    fn with_term(
        &self,
        id: TermId,
        f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>),
    ) -> Result<(), StorageError> {
        match &self.dictionary {
            DictionaryBackend::Legacy { reverse, .. } => {
                f(reverse
                    .get(&id)
                    .ok_or_else(|| bad("unknown term ID"))?
                    .as_ref());
                Ok(())
            }
            DictionaryBackend::Lazy { by_id, .. } => by_id.with_id(id, f),
            DictionaryBackend::Unified(unified) => unified.with_id(id, f),
        }
    }
    fn with_terms(
        &self,
        ids: &[TermId],
        f: &mut dyn FnMut(usize, triplelight_rdf::TermRef<'_>),
    ) -> Result<(), StorageError> {
        match &self.dictionary {
            DictionaryBackend::Legacy { reverse, .. } => {
                for (i, id) in ids.iter().enumerate() {
                    f(
                        i,
                        reverse
                            .get(id)
                            .ok_or_else(|| bad("unknown term ID"))?
                            .as_ref(),
                    );
                }
                Ok(())
            }
            DictionaryBackend::Lazy { by_id, .. } => by_id.with_ids(ids, f),
            DictionaryBackend::Unified(unified) => unified.with_ids(ids, f),
        }
    }
}

impl Snapshot for DiskSnapshot {
    fn is_immutable_default_base(&self) -> bool { true }
    /// Batched probes (#192): each kept index's planned blocks (`prefetch_plan`), read `depth` at a time in one pool.
    fn prefetch(&self, probes: &[(Perm, &[TermId])], depth: usize) -> usize {
        let work: Vec<(&DiskIndex, u64)> = Perm::ALL.iter().filter_map(|&perm| self.kept(perm).map(|index| (perm, index)))
            .flat_map(|(perm, index)| {
                let prefixes: Vec<&[TermId]> = probes.iter().filter(|(p, _)| *p == perm).map(|(_, k)| *k).collect();
                index.prefetch_plan(&prefixes).into_iter().map(move |id| (index, id))
            }).collect();
        crate::disk_index::read_blocks_parallel(&work, depth);
        work.len()
    }
    fn has_rdf12_terms(&self) -> bool { self.rdf12 }
    fn text_candidates(&self, tokens: &[&str], limit: usize) -> Option<triplelight_core::storage::TextCandidates> {
        self.text_index.get_or_init(|| crate::store::text_postings::TextIndex::open(&self.dir, &self.manifest_sha).ok())
            .as_ref()?.candidates(tokens, limit).ok()
    }
    fn object_memo(&self) -> Option<&triplelight_core::storage::ObjectMemo> { Some(&self.object_memo) }
    fn scan<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        super::derived_order::scan(self, perm, prefix)
    }
    fn scan_for_stats(&self) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_> {
        let index = self.index(Perm::Spo);
        let mut pos = 0;
        Box::new(std::iter::from_fn(move || {
            if pos >= index.len() { return None; }
            let end = pos.saturating_add(4096).min(index.len());
            match index.block_slice_uncached(pos, end) {
                Ok(rows) => {
                    pos += rows.len() as u64;
                    let mut batch = TripleBatch::with_capacity(rows.len());
                    for row in rows { for (col, value) in batch.cols.iter_mut().zip(row) { col.push(value); } }
                    Some(Ok(batch))
                }
                Err(e) => { pos = index.len(); Some(Err(e)) }
            }
        }))
    }
    /// Positioned on a kept order: the first row at or after `(prefix, from)` by the block directory.
    fn scan_from<'a>(&'a self, perm: Perm, prefix: &[TermId], from: TermId) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        let Some(index) = self.kept(perm) else { return triplelight_core::storage::scan_from_by_scan(self, perm, prefix, from) };
        if prefix.len() >= 3 { return self.scan(perm, prefix) }
        let mut at = prefix.to_vec();
        at.push(from);
        match (index.range(&at), index.range(prefix)) {
            (Ok(a), Ok(r)) => scan_positions(index, a.start.max(r.start)..r.end, None),
            (Err(e), _) | (_, Err(e)) => Box::new(std::iter::once(Err(e))),
        }
    }
    /// From the always-kept order that shares `perm`'s first column (SPO, PSO or OSP), block-parallel.
    fn first_keys(&self, perm: Perm) -> Result<Vec<TermId>, StorageError> {
        let kept = match perm { Perm::Spo | Perm::Sop => Perm::Spo, Perm::Pso | Perm::Pos => Perm::Pso, Perm::Osp | Perm::Ops => Perm::Osp };
        self.index(kept).first_keys()
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { super::derived_order::count(self, perm, prefix) }
    fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        super::derived_order::seek(self, perm, prefix, target)
    }
    /// A kept order resumes each search from the previous probe's block; a derived order answers as `count` / `seek`.
    fn probe(&self, perm: Perm) -> Box<dyn triplelight_core::storage::Probe + '_> {
        match self.kept(perm) {
            Some(index) => Box::new(index.cursor()),
            None => Box::new(Derived(self, perm)),
        }
    }
}
/// `DiskSnapshot::probe` on an order that is not kept.
struct Derived<'a>(&'a DiskSnapshot, Perm);
impl triplelight_core::storage::Probe for Derived<'_> {
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> { self.0.count(self.1, prefix) }
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { self.0.seek(self.1, prefix, target) }
}
impl triplelight_core::storage::Probe for super::disk_index::Cursor<'_, 3> {
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> { super::disk_index::Cursor::count(self, prefix) }
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { self.seek_value(prefix, target) }
}
impl super::derived_order::KeptOrders for DiskSnapshot {
    fn scratch_dir(&self) -> &std::path::Path { &self.dir }
    fn has(&self, perm: Perm) -> bool { self.kept(perm).is_some() }
    fn seek_memo(&self) -> &super::derived_order::SeekMemo { &self.seek_memo }
    fn scan_kept<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        let index = self.index(perm);
        match index.range(prefix) {
            Err(e) => Box::new(std::iter::once(Err(e))),
            Ok(range) => scan_positions(index, range, self.read_ahead.then_some(self.memory())),
        }
    }
    fn count_kept(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        let r = self.index(perm).range(prefix)?;
        Ok(r.end - r.start)
    }
    fn seek_kept(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        self.index(perm).seek_value(prefix, target)
    }
}

/// Rows `range` (positions) of `index` as 4096-row batches.
fn scan_positions<'a>(
    index: &'a DiskIndex,
    range: std::ops::Range<u64>,
    read_ahead: Option<&'a Arc<MemoryManager>>,
) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
    let mut pos = range.start;
    let mut prefetch = read_ahead.and_then(|budget| ScanPrefetch::new(index, &range, budget));
    Box::new(std::iter::from_fn(move || {
        if pos >= range.end {
            return None;
        }
        let end = pos.saturating_add(4096).min(range.end);
        let mut batch = TripleBatch::with_capacity((end - pos) as usize);
        while pos < end {
            let rows = match &mut prefetch {
                Some(scan) => scan.block_slice(pos, end),
                None => index.block_slice(pos, end),
            };
            match rows {
                Ok(rows) => {
                    pos += rows.len() as u64;
                    for row in rows {
                        for (col, value) in batch.cols.iter_mut().zip(row) {
                            col.push(value);
                        }
                    }
                }
                Err(e) => {
                    prefetch = None;
                    pos = range.end;
                    return Some(Err(e));
                }
            }
        }
        if pos == range.end {
            prefetch = None;
        }
        Some(Ok(batch))
    }))
}

/// One named graph of an `RDFSNAP5` base: the graph-first quad orders with `g` bound, over the base's dictionary.
pub struct DiskGraph {
    snap: std::sync::Arc<DiskSnapshot>,
    g: TermId,
    seek_memo: super::derived_order::SeekMemo,
}
impl DiskGraph {
    fn kept(&self, perm: Perm) -> Option<&DiskIndex<4>> {
        self.snap.named.as_ref().expect("a graph view exists only for RDFSNAP5").quads[Perm::ALL.iter().position(|x| *x == perm).unwrap()].as_ref()
    }
    fn index(&self, perm: Perm) -> &DiskIndex<4> { self.kept(perm).expect("a base keeps every quad order it is asked for directly") }
    fn key(&self, prefix: &[TermId]) -> Vec<TermId> {
        let mut key = Vec::with_capacity(prefix.len() + 1);
        key.push(self.g);
        key.extend_from_slice(prefix);
        key
    }
}
impl Dictionary for DiskGraph {
    #[cfg(feature = "rdf-12")]
    fn triple_term_parts(&self, id: TermId) -> Result<Option<[TermId; 3]>, StorageError> { self.snap.triple_term_parts(id) }
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> { self.snap.lookup(term) }
    fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> { self.snap.literal_text_bound(text, strict) }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.snap.resolve(id) }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>)) -> Result<(), StorageError> { self.snap.with_term(id, f) }
    fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, triplelight_rdf::TermRef<'_>)) -> Result<(), StorageError> {
        self.snap.with_terms(ids, f)
    }
}
impl Snapshot for DiskGraph {
    fn scan<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        super::derived_order::scan(self, perm, prefix)
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { super::derived_order::count(self, perm, prefix) }
    fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        super::derived_order::seek(self, perm, prefix, target)
    }
}
impl super::derived_order::KeptOrders for DiskGraph {
    fn scratch_dir(&self) -> &std::path::Path { &self.snap.dir }
    fn has(&self, perm: Perm) -> bool { self.kept(perm).is_some() }
    fn seek_memo(&self) -> &super::derived_order::SeekMemo { &self.seek_memo }
    fn scan_kept<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        let index = self.index(perm);
        match index.range(&self.key(prefix)) {
            Err(e) => Box::new(std::iter::once(Err(e))),
            Ok(range) => {
                let mut pos = range.start;
                Box::new(std::iter::from_fn(move || {
                    if pos >= range.end { return None }
                    let end = pos.saturating_add(4096).min(range.end);
                    let mut batch = TripleBatch::with_capacity((end - pos) as usize);
                    while pos < end {
                        match index.block_slice(pos, end) {
                            Ok(rows) => {
                                pos += rows.len() as u64;
                                for row in rows {
                                    for (col, &value) in batch.cols.iter_mut().zip(&row[1..]) { col.push(value) }
                                }
                            }
                            Err(e) => { pos = range.end; return Some(Err(e)) }
                        }
                    }
                    Some(Ok(batch))
                }))
            }
        }
    }
    fn count_kept(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        let r = self.index(perm).range(&self.key(prefix))?;
        Ok(r.end - r.start)
    }
    fn seek_kept(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        if prefix.len() >= 3 { return Ok(None) }
        self.index(perm).seek_value(&self.key(prefix), target)
    }
}

/// Builds a base from N-Triples, choosing the in-memory writer (`DiskSnapshot::create`, `RDFSNAP3`) when the build
/// budget allows it and the input has no RDF 1.2 terms, and the external sort (`external_build`) otherwise.
pub(super) fn adaptive(dir: &Path, source: Option<&Path>, workers: usize) -> io::Result<()> {
    if let Some(path) = source
        && super::external_build::in_memory_fits(path)?
    {
        eprintln!("disk build strategy: in-memory (estimated 3x input; not an RSS limit)");
        let snapshot = MemorySnapshot::from_ntriples_parallel_file(path, workers.max(1))?;
        // That path writes RDFSNAP3, which has no RDF 1.2 flag: such input takes the external builder instead.
        if !snapshot.has_rdf12_terms() { return DiskSnapshot::create(dir, &snapshot) }
        eprintln!("disk build strategy: input holds RDF 1.2 terms; using the external sort");
        drop(snapshot);
        return super::external_build::from_nt_parallel(dir, source, workers.max(1));
    }
    eprintln!("disk build strategy: external sort (budget is advisory, not an RSS limit)");
    super::external_build::from_nt_parallel(dir, source, workers.max(1))
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight_rdf::{Literal, NamedNode, Triple};
    /// #177/L3: an open base holds its resident directory bytes in its memory budget for its whole life, and the
    /// two-level directory threshold is limit/8.
    #[test]
    fn open_holds_the_resident_directories_in_the_memory_budget() {
        assert!(!exceeds_two_level_threshold(100, 800));
        assert!(exceeds_two_level_threshold(101, 800));
        assert!(exceeds_two_level_threshold(usize::MAX, 800), "no overflow");
        use crate::store::Overlay;
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let dir = std::env::temp_dir().join(format!("rdf-resident-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir(&dir).unwrap();
        let triples: Vec<Triple> = (0..2000).map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(&format!("o{}", i % 97)))).collect();
        let src = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        crate::external_build::from_dataset_keeping(&dir.join("base"), &src, REQUIRED_ORDERS).unwrap();
        let snap = DiskSnapshot::open(dir.join("base")).unwrap();
        let (index, dictionary) = snap.directory_bytes();
        assert!(index > 0 && dictionary > 0, "{index} {dictionary}");
        assert!(snap.memory().total() >= index + dictionary, "held: total {} < {}", snap.memory().total(), index + dictionary);
        // The process budget is shared with other tests' stores: its resident total is at least this store's.
        if exceeds_two_level_threshold(index + dictionary, snap.memory().limit()) {
            assert!(snap.resident_over_threshold());
        }
        drop(snap);
        // A given manager: a limit of 8x the directories is at the threshold, one byte less crosses it, and the
        // hold is released when the snapshot drops.
        let held = index + dictionary;
        for (limit, over) in [(held * 8, false), (held * 8 - 1, true)] {
            let memory = crate::memory_manager::MemoryManager::new(limit);
            let snap = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).unwrap();
            assert!(std::sync::Arc::ptr_eq(snap.memory(), &memory));
            assert!(memory.total() >= held, "held: total {} < {held}", memory.total());
            assert_eq!(snap.resident_over_threshold(), over, "limit {limit}");
            drop(snap);
            assert_eq!(memory.total(), 0, "released on drop");
        }
        // Two stores on one budget: each alone is under limit/8 (12x its directories), together they cross it, and
        // the threshold falls back when one closes.
        let memory = crate::memory_manager::MemoryManager::new(held * 12);
        let first = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).unwrap();
        assert!(!first.resident_over_threshold());
        let second = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).unwrap();
        assert!(first.resident_over_threshold() && second.resident_over_threshold());
        drop(second);
        assert!(!first.resident_over_threshold());
        drop(first);
        // Over budget: open refuses with an error naming the bytes, and holds nothing.
        let memory = crate::memory_manager::MemoryManager::new(held - 1);
        let err = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).err().expect("over budget");
        assert_eq!(err.kind(), std::io::ErrorKind::OutOfMemory);
        assert!(err.to_string().contains(&held.to_string()), "{err}");
        assert_eq!(memory.total(), 0, "a refused open holds nothing");
        fs::remove_dir_all(&dir).unwrap();
    }

    /// #192: a scan batch's columns are sized once for its rows, with or without read-ahead, so filling them never
    /// regrows; the batches still cover the range in order.
    #[test]
    fn scan_batches_are_allocated_at_their_row_count() {
        use crate::disk_index::SharedBlockBudget;
        use crate::memory_manager::MemoryManager;
        let dir = std::env::temp_dir().join(format!("rdf-scan-presize-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let rows: Vec<[TermId; 3]> = (1..=10_000).map(|i| [TermId(i), TermId(i % 7 + 1), TermId(i % 13 + 1)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.iter().copied()).unwrap();
        fs::write(dir.join("f"), &bytes).unwrap();
        let memory = MemoryManager::new(1 << 30);
        let budget = SharedBlockBudget::in_memory(1 << 30, Arc::clone(&memory));
        let index = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &budget, 0).unwrap();
        budget.seal();
        for read_ahead in [None, Some(&memory)] {
            let mut seen = Vec::new();
            for batch in scan_positions(&index, 1..9_999, read_ahead) {
                let batch = batch.unwrap();
                assert!(batch.cols.iter().all(|c| c.capacity() == batch.len()), "{:?}", batch.cols.each_ref().map(Vec::capacity));
                seen.extend((0..batch.len()).map(|i| [batch.cols[0][i], batch.cols[1][i], batch.cols[2][i]]));
            }
            assert_eq!(seen, rows[1..9_999]);
        }
        fs::remove_dir_all(&dir).unwrap();
    }

    /// One memory manager shared across compactions (a server's, `open_with_memory`): each cycle builds the next
    /// generation, opens it in the shared manager, reads through every order's block cache, then drops the old base.
    /// After each drop the manager's charged bytes are back at the post-open baseline of the live base: a dropped
    /// base's caches give their bytes back (`BlockCache`'s Drop), as do its resident directories.
    #[test]
    fn a_shared_manager_returns_to_its_baseline_across_compactions() {
        use crate::memory_manager::{MemoryManager, Pool};
        use crate::store::Overlay;
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let dir = std::env::temp_dir().join(format!("rdf-shared-manager-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir(&dir).unwrap();
        let memory = MemoryManager::new(256 << 20);
        let read_all = |snap: &DiskSnapshot| {
            // `indexes` is in `Perm::ALL` order; a four-order base has `None` for the two it does not keep.
            for (i, perm) in Perm::ALL.into_iter().enumerate() {
                if snap.indexes[i].is_none() { continue }
                for batch in snap.scan(perm, &[]) { batch.unwrap(); }
                for id in 1..64 { snap.count(perm, &[TermId(id)]).unwrap(); }
            }
        };
        let mut live: Option<DiskSnapshot> = None;
        for generation in 0..4u32 {
            // The next generation: the previous rows plus 500 new subjects.
            let triples: Vec<Triple> = (0..2000 + 500 * generation)
                .map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(&format!("o{}", i % 97)))).collect();
            let src = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
            let path = dir.join(format!("base-{generation}"));
            crate::external_build::from_dataset_keeping(&path, &src, REQUIRED_ORDERS).unwrap();
            let next = DiskSnapshot::open_with_memory(&path, std::sync::Arc::clone(&memory)).unwrap();
            let opened = memory.total();
            read_all(&next);
            assert!(memory.used(Pool::Cache) > 0, "generation {generation}: the reads went through the caches");
            if let Some(old) = live.replace(next) {
                let (index, dictionary) = old.directory_bytes();
                let old_cache = old.indexes.iter().flatten().map(DiskIndex::cache_used).sum::<u64>() as usize;
                let before = memory.total();
                drop(old);
                assert_eq!(memory.total(), before - old_cache - index - dictionary, "generation {generation}: the old base gives everything back");
            }
            // Only the live base is charged: its directories and caches, nothing from earlier generations.
            let snap = live.as_ref().unwrap();
            let (index, dictionary) = snap.directory_bytes();
            let cache = snap.indexes.iter().flatten().map(DiskIndex::cache_used).sum::<u64>() as usize;
            assert!(opened >= index + dictionary);
            assert_eq!(memory.used(Pool::Resident), index + dictionary, "generation {generation}");
            assert_eq!(memory.used(Pool::Cache), cache, "generation {generation}: no cache bytes left from dropped bases");
        }
        drop(live);
        assert_eq!(memory.total(), 0, "nothing stays charged");
        fs::remove_dir_all(&dir).unwrap();
    }
    /// Task #73: compaction keeps the order set of the base it replaces, four or six, for default-graph and dataset
    /// bases alike, whatever this process's build setting.
    /// L3 step 1: an index file's cache charges the base's memory manager, so bytes it grants elsewhere (a scan's
    /// read-ahead buffer) are room the cache leaves free, and the cache never pushes such a reservation out.
    #[test]
    fn index_caches_leave_room_a_memory_reservation_holds() {
        use crate::disk_index::{DiskIndex, SharedBlockBudget, write_index};
        use crate::memory_manager::{MemoryManager, Pool};
        use crate::model::TermId;
        use std::sync::Arc;
        let dir = std::env::temp_dir().join(format!("rdf-l3-budget-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let rows: Vec<[TermId; 3]> = (1..=40 * 256).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.into_iter()).unwrap();
        std::fs::write(dir.join("f"), &bytes).unwrap();
        // One block's charge, measured: open a probe file in a large budget and read one block.
        let probe_memory = MemoryManager::new(1 << 30);
        let probe = SharedBlockBudget::in_memory(1 << 30, Arc::clone(&probe_memory));
        let p = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &probe, 0).unwrap();
        probe.seal();
        p.get(0).unwrap();
        let block = probe_memory.used(Pool::Cache);
        drop(p);
        let memory = MemoryManager::new(20 * block);
        let budget = SharedBlockBudget::in_memory((20 * block) as u64, Arc::clone(&memory));
        let index = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &budget, (2 * block) as u64).unwrap();
        budget.seal();
        // A read-ahead buffer of 8 blocks is granted from free memory before the scan fills the cache.
        let readahead = memory.try_reserve(Pool::Pipeline, 8 * block).expect("free at first");
        let scan = || for _ in 0..3 { for i in 0..20 { index.get(i * 256).unwrap(); } };
        scan();
        let cached = memory.used(Pool::Cache) / block;
        assert!(cached <= 12 + 1, "the cache left the reservation's room: {cached} blocks");
        assert!(memory.total() <= 21 * block);
        // Once the buffer is released, the cache may use that room again.
        drop(readahead);
        scan();
        assert!(memory.used(Pool::Cache) / block > 13, "room came back: {} blocks", memory.used(Pool::Cache) / block);
        // With the cache full, a speculative reservation is refused rather than evicting.
        let before = memory.used(Pool::Cache);
        assert!(memory.try_reserve(Pool::Pipeline, 4 * block).is_none());
        assert_eq!(memory.used(Pool::Cache), before);
        // A demand reservation takes index blocks back instead (step 3): the cache shrinks by what it needed.
        let operator = memory.reserve(Pool::Operator, 6 * block).expect("the index cache gives blocks back");
        assert!(memory.used(Pool::Cache) <= before - 5 * block, "cache {} of {before}", memory.used(Pool::Cache));
        assert!(memory.total() <= memory.limit() + block);
        drop(operator);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn compaction_keeps_the_order_set() {
        use crate::model::{Change, DatasetChange, GraphTarget};
        use crate::store::{Overlay, Store};
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        for (label, orders) in [("four", REQUIRED_ORDERS), ("six", ALL_ORDERS)] {
            let dir = std::env::temp_dir().join(format!("rdf-compact-orders-{label}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir(&dir).unwrap();
            let empty = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([])));
            crate::external_build::from_dataset_keeping(&dir.join("base-0"), &empty, orders).unwrap();
            fs::write(dir.join("CURRENT"), "base-0\n").unwrap();
            let store = Store::open_with(&dir, None, Box::new(DiskBase { workers: 1 })).unwrap();
            let t = |s: &str| Triple::new(iri(s), iri("p"), iri("o"));
            store.commit(&[(Change::Insert, t("a"))]).unwrap();
            store.compact().unwrap();
            assert_eq!(kept_orders(&dir.join("base-1")).unwrap(), orders, "{label} default-graph compaction");
            store.commit_dataset(&[DatasetChange::Quad(GraphTarget::Named(iri("g")), Change::Insert, t("b"))]).unwrap();
            store.compact().unwrap();
            let manifest = fs::read(dir.join("base-2").join("MANIFEST")).unwrap();
            assert_eq!(kept_orders(&dir.join("base-2")).unwrap(), orders, "{label} dataset compaction");
            assert_eq!(&manifest[..8], if orders == ALL_ORDERS { b"RDFSNAP5" } else { b"RDFSNAP6" });
            let base = DiskSnapshot::open(dir.join("base-2")).unwrap();
            base.verify().unwrap();
            assert_eq!(base.count(Perm::Sop, &[]).unwrap(), 1);
            assert_eq!(base.graph_names().len(), 1);
            drop(store);
            fs::remove_dir_all(&dir).unwrap();
        }
    }
    /// A base whose index files and dictionary are in the previous formats (`RDFIDX03`, `RDFDID02`, as an older binary
    /// wrote them) reads the same IDs in the same order, for every order and prefix, and resolves the same terms, as one
    /// written in the current formats.
    #[test]
    fn a_base_written_in_the_older_index_format_reads_the_same() {
        // Objects mix IRIs, literals and inline integers, so the current format rotates SPO's object column.
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let mut triples = Vec::new();
        for i in 0..3000u32 {
            let o: triplelight_rdf::Term = match i % 3 {
                0 => iri(&format!("o{}", i % 101)).into(),
                1 => Literal::new_simple_literal(format!("name {}", i % 211)).into(),
                _ => Literal::new_typed_literal(format!("{}", i % 97), NamedNode::new("http://www.w3.org/2001/XMLSchema#integer").unwrap()).into(),
            };
            triples.push(Triple::new(iri(&format!("s{}", i / 7)), iri(&format!("p{}", i % 4)), o));
        }
        let source = MemorySnapshot::from_triples(triples);
        let parent = std::env::temp_dir().join(format!("rdf-older-index-format-{}", std::process::id()));
        let _ = fs::remove_dir_all(&parent);
        fs::create_dir(&parent).unwrap();
        let (older, current) = (parent.join("older"), parent.join("current"));
        super::super::disk_index::write_older_format_on_this_thread(true);
        let written = write_disk_snapshot(&older, &source);
        super::super::disk_index::write_older_format_on_this_thread(false);
        written.unwrap();
        write_disk_snapshot(&current, &source).unwrap();
        assert_eq!(&fs::read(older.join("spo")).unwrap()[..8], b"RDFIDX03");
        assert_eq!(&fs::read(current.join("spo")).unwrap()[..8], b"RDFIDX05");
        assert_eq!(&fs::read(older.join("dictionary.unified")).unwrap()[..8], b"RDFDID02");
        assert_eq!(&fs::read(current.join("dictionary.unified")).unwrap()[..8], b"RDFDID04");
        assert!(fs::metadata(current.join("dictionary.unified")).unwrap().len() < fs::metadata(older.join("dictionary.unified")).unwrap().len());
        assert!(fs::metadata(current.join("spo")).unwrap().len() < fs::metadata(older.join("spo")).unwrap().len());
        let (a, b) = (DiskSnapshot::open(&older).unwrap(), DiskSnapshot::open(&current).unwrap());
        a.verify().unwrap();
        b.verify().unwrap();
        let rows = |v: &DiskSnapshot, p: Perm, prefix: &[TermId]| -> Vec<[TermId; 3]> {
            let mut out = Vec::new();
            for batch in v.scan(p, prefix) { let batch = batch.unwrap(); out.extend((0..batch.len()).map(|i| [batch.cols[0][i], batch.cols[1][i], batch.cols[2][i]])) }
            out
        };
        // Every ID resolves to the same term in both dictionaries, and every term looks up to the same ID.
        for r in rows(&a, Perm::Spo, &[]).iter().step_by(11) {
            for id in r { let t = a.resolve(*id).unwrap(); assert_eq!(t, b.resolve(*id).unwrap()); assert_eq!(b.lookup(&t).unwrap(), Some(*id)) }
        }
        for p in Perm::ALL {
            let all = rows(&a, p, &[]);
            assert_eq!(all, rows(&b, p, &[]), "{p:?}: same IDs in the same order");
            for r in all.iter().step_by(53) {
                for k in 1..=2 { assert_eq!(rows(&a, p, &r[..k]), rows(&b, p, &r[..k]), "{p:?} {:?}", &r[..k]) }
            }
        }
        fs::remove_dir_all(&parent).unwrap();
    }
    /// Task #73: a base without SOP and OPS answers every scan, count and seek on them exactly as the same base with
    /// all six orders, for the default graph and every named graph. The fixture has a subject and an object with more
    /// than one batch (4096 rows) of triples, so regrouped groups span batches.
    #[test]
    fn derived_orders_answer_like_stored_ones() {
        crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
        use crate::model::{Change, DatasetChange, GraphTarget};
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let mut changes = Vec::new();
        let mut add = |t: Triple, g: Option<&str>| changes.push(DatasetChange::Quad(g.map_or(GraphTarget::Default, |g| GraphTarget::Named(iri(g))), Change::Insert, t));
        for i in 0..600u32 {
            let t = Triple::new(iri(&format!("s{}", i % 29)), iri(&format!("p{}", i % 5)), Literal::new_simple_literal(format!("{}", i % 37)));
            add(t.clone(), None);
            add(t, Some(["g1", "g2"][(i % 2) as usize]));
        }
        for i in 0..5000u32 {
            add(Triple::new(iri("hub"), iri(&format!("p{}", i % 3)), iri(&format!("o{i}"))), None);
            add(Triple::new(iri(&format!("in{i}")), iri(&format!("p{}", i % 3)), iri("sink")), Some("g1"));
        }
        let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
        let parent = std::env::temp_dir().join(format!("rdf-derived-orders-{}", std::process::id()));
        let _ = fs::remove_dir_all(&parent);
        fs::create_dir(&parent).unwrap();
        let (six, four) = (parent.join("six"), parent.join("four"));
        write_disk_dataset(&six, &source).unwrap();
        crate::external_build::from_dataset_keeping(&four, &source, REQUIRED_ORDERS).unwrap();
        // The four-order base is RDFSNAP6 and has no SOP/OPS files; everything it keeps is byte-identical.
        let manifest = fs::read(four.join("MANIFEST")).unwrap();
        assert_eq!(&manifest[..10], b"RDFSNAP6\x1d\x01");
        assert_eq!(manifest.len(), 10 + 32 * (1 + 4 + 4 + 1));
        for name in ["sop", "ops", "gsop", "gops"] { assert!(!four.join(name).exists(), "{name}") }
        for name in ["dictionary.unified", "spo", "pso", "pos", "osp", "gspo", "gpso", "gpos", "gosp", "graphs"] {
            assert_eq!(fs::read(four.join(name)).unwrap(), fs::read(six.join(name)).unwrap(), "{name}");
        }
        let full = std::sync::Arc::new(DiskSnapshot::open(&six).unwrap());
        let derived = std::sync::Arc::new(DiskSnapshot::open(&four).unwrap());
        derived.verify().unwrap();
        // Positioned scans match a scan that skips, on kept and derived orders, at, between and past keys.
        for view in [&*full, &*derived] {
            for perm in Perm::ALL {
                let keys = view.first_keys(perm).unwrap();
                let collect = |it: Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_>| -> Vec<[TermId; 3]> {
                    it.flat_map(|b| { let b = b.unwrap(); (0..b.len()).map(move |i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]).collect::<Vec<_>>() }).collect()
                };
                for (i, &k) in keys.iter().enumerate().step_by(7) {
                    let seconds = view.first_keys(perm).unwrap(); // any IDs serve as `from` values
                    for from in [TermId(0), k, TermId(k.0 + 1), seconds[i % seconds.len()], TermId(u64::MAX)] {
                        assert_eq!(collect(view.scan_from(perm, &[], from)), collect(triplelight_core::storage::scan_from_by_scan(view, perm, &[], from)), "{perm:?} [] {from:?}");
                        assert_eq!(collect(view.scan_from(perm, &[k], from)), collect(triplelight_core::storage::scan_from_by_scan(view, perm, &[k], from)), "{perm:?} [{k:?}] {from:?}");
                    }
                }
            }
        }
        // The block-parallel first keys match a scan of every order, derived ones included.
        for view in [&*full, &*derived] {
            for perm in Perm::ALL {
                assert_eq!(view.first_keys(perm).unwrap(), triplelight_core::storage::first_keys_by_scan(view, perm).unwrap(), "{perm:?}");
            }
        }
        // Cache shares follow the kept files: 3 + 6 + 6 = 15 for the six-order dataset base, 3 + 4 + 4 = 11 for the
        // four-order one, so each kept index of the smaller base gets a larger share.
        let capacity = |shares: usize| (crate::disk_index::cache_budget_mb() * 1024 * 1024 / (shares * 16 * 256 * 24)).max(1);
        assert_eq!(full.index(Perm::Spo).shard_capacity(), capacity(15));
        assert_eq!(derived.index(Perm::Spo).shard_capacity(), capacity(11));
        let rows = |view: &dyn Snapshot, perm: Perm, prefix: &[TermId]| -> Vec<[TermId; 3]> {
            let mut v = Vec::new();
            for b in view.scan(perm, prefix) {
                let b = b.unwrap();
                assert!(!b.is_empty() && b.len() <= 4096, "{perm:?} {prefix:?} batch of {}", b.len());
                v.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]));
            }
            v
        };
        let check = |full: &dyn Snapshot, derived: &dyn Snapshot, label: &str| {
            for perm in [Perm::Sop, Perm::Ops] {
                let all = rows(full, perm, &[]);
                assert!(all.len() > 4096, "{label}: the fixture spans batches");
                assert_eq!(rows(derived, perm, &[]), all, "{label} {perm:?} full scan");
                let mut prefixes: Vec<Vec<TermId>> = vec![vec![], vec![TermId(1)], vec![TermId(u64::MAX), TermId(1)]];
                for r in all.iter().step_by(97) { for k in 1..=3 { prefixes.push(r[..k].to_vec()) } }
                prefixes.extend([all[0][..1].to_vec(), all[all.len() - 1][..1].to_vec()]);
                for prefix in &prefixes {
                    assert_eq!(rows(derived, perm, prefix), rows(full, perm, prefix), "{label} {perm:?} {prefix:?}");
                    assert_eq!(derived.count(perm, prefix).unwrap(), full.count(perm, prefix).unwrap(), "{label} {perm:?} {prefix:?}");
                    if prefix.len() < 3 {
                        let mut targets = vec![TermId(0), TermId(u64::MAX)];
                        targets.extend(all.iter().step_by(311).map(|r| r[prefix.len()]));
                        targets.extend(targets.clone().into_iter().map(|t| TermId(t.0.saturating_add(1))));
                        for t in targets {
                            assert_eq!(derived.seek(perm, prefix, t).unwrap(), full.seek(perm, prefix, t).unwrap(), "{label} {perm:?} {prefix:?} {t:?}");
                        }
                    }
                }
            }
        };
        check(&*full, &*derived, "default");
        // Bounded regroup: every group above 1, 7 or 300 rows goes through the external sorter in a private scratch
        // directory; the answers must not change, and no scratch may survive a finished or abandoned scan.
        let scratch = parent.join("spill");
        fs::create_dir(&scratch).unwrap();
        for limit in [1usize, 7, 300] {
            crate::derived_order::spill_on_this_thread(Some(limit), Some(scratch.clone()));
            check(&*full, &*derived, &format!("spill above {limit}"));
            assert_eq!(fs::read_dir(&scratch).unwrap().count(), 0, "scratch left after spill above {limit}");
        }
        {
            // Dropped after one batch, mid-way through a spilled group (the 5,000-row `sink` group): its scratch goes
            // with it.
            crate::derived_order::spill_on_this_thread(Some(1), Some(scratch.clone()));
            let sink = derived.lookup(&iri("sink").into()).unwrap().unwrap();
            let g1 = derived.graph_view(derived.lookup(&iri("g1").into()).unwrap().unwrap()).unwrap();
            let mut it = g1.scan(Perm::Ops, &[sink]);
            assert!(!it.next().unwrap().unwrap().is_empty());
            assert!(fs::read_dir(&scratch).unwrap().count() > 0, "a group is spilled");
        }
        assert_eq!(fs::read_dir(&scratch).unwrap().count(), 0, "scratch left after an abandoned scan");
        // Without an override, a base opened on its own (no CURRENT beside it) spills to the fallback, and the base
        // directory itself is never written to.
        crate::derived_order::spill_on_this_thread(Some(1), None);
        let before: Vec<_> = fs::read_dir(&four).unwrap().map(|e| e.unwrap().file_name()).collect();
        check(&*full, &*derived, "spill above 1, default location");
        let after: Vec<_> = fs::read_dir(&four).unwrap().map(|e| e.unwrap().file_name()).collect();
        assert_eq!(after, before, "the base directory is left as it was");
        derived.verify().unwrap();
        crate::derived_order::spill_on_this_thread(None, None);
        for g in full.graph_names() {
            let (f, d) = (full.graph_view(g).unwrap(), derived.graph_view(g).unwrap());
            if rows(&f, Perm::Spo, &[]).len() > 4096 { check(&f, &d, "g1") }
            else {
                for perm in [Perm::Sop, Perm::Ops] { assert_eq!(rows(&d, perm, &[]), rows(&f, perm, &[]), "{g:?} {perm:?}") }
            }
        }
        // A default-graph-only base keeps the same layout without the quad orders and catalog.
        let plain = parent.join("plain");
        crate::external_build::from_dataset_keeping(&plain, &crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([Triple::new(iri("a"), iri("b"), iri("c"))]))), REQUIRED_ORDERS).unwrap();
        let manifest = fs::read(plain.join("MANIFEST")).unwrap();
        assert_eq!((&manifest[..10], manifest.len()), (&b"RDFSNAP6\x1d\x00"[..], 10 + 32 * 5));
        let plain = DiskSnapshot::open(&plain).unwrap();
        plain.verify().unwrap();
        let [spo] = rows(&plain, Perm::Spo, &[])[..] else { panic!("one triple") };
        assert_eq!(rows(&plain, Perm::Sop, &[]), [[spo[0], spo[2], spo[1]]]);
        // Order sets that drop a required order, use reserved bits or a bad named-graph flag are refused.
        for (orders, named) in [(REQUIRED_ORDERS & !1, 0u8), (REQUIRED_ORDERS & !(1 << 4), 0), (REQUIRED_ORDERS | 0x40, 0), (REQUIRED_ORDERS, 2)] {
            let mut bad = manifest.clone();
            (bad[8], bad[9]) = (orders, named);
            let dir = parent.join(format!("bad-{orders}-{named}"));
            fs::create_dir(&dir).unwrap();
            fs::write(dir.join("MANIFEST"), &bad).unwrap();
            let err = DiskSnapshot::open(&dir).err().expect("refused");
            assert!(err.to_string().contains("order set"), "{orders:#b} {named}: {err}");
        }
        fs::remove_dir_all(&parent).unwrap();
    }
    /// Persisted statistics (#192, `RDFSNAP8`): with a producer registered, the build opens the staged base, writes
    /// `stats` and a manifest naming it, and the opened base returns exactly those bytes; a failing producer publishes
    /// the base without statistics; no staged manifest is left behind; a damaged `stats` file reads as absent.
    #[test]
    fn a_base_built_with_a_statistics_producer_carries_its_statistics() {
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let parent = std::env::temp_dir().join(format!("rdf-stats-base-{}", std::process::id()));
        let _ = fs::remove_dir_all(&parent);
        fs::create_dir(&parent).unwrap();
        let source = || crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples((0..50).map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(&format!("o{}", i % 7)))))));
        // The producer sees the finished base: here it records the base's SPO row count as its "statistics".
        set_stats_producer_on_this_thread(Some(Box::new(|snap: &DiskSnapshot| Ok(format!("rows={}", snap.count(Perm::Spo, &[])?).into_bytes()))));
        let with = parent.join("with");
        crate::external_build::from_dataset_keeping(&with, &source(), REQUIRED_ORDERS).unwrap();
        assert_eq!(&fs::read(with.join("MANIFEST")).unwrap()[..8], b"RDFSNAP8");
        assert!(!with.join(STAGED_MANIFEST).exists(), "the staged manifest is removed");
        let base = DiskSnapshot::open(&with).unwrap();
        base.verify().unwrap();
        let before = base.memory().used(crate::memory_manager::Pool::Resident);
        let stats = base.persisted_stats().unwrap();
        assert_eq!(stats.payload, b"rows=50");
        assert_eq!(stats.held(), stats.payload.len(), "the hold is the payload's bytes");
        assert_eq!(base.memory().used(crate::memory_manager::Pool::Resident), before + stats.payload.len());
        let mut stats = stats;
        // Decoded statistics larger than the payload: held exactly, within the cap.
        assert!(stats.hold_decoded(1000));
        assert_eq!((stats.held(), base.memory().used(crate::memory_manager::Pool::Resident)), (1000, before + 1000));
        // Smaller: the hold shrinks to them.
        assert!(stats.hold_decoded(3));
        assert_eq!((stats.held(), base.memory().used(crate::memory_manager::Pool::Resident)), (3, before + 3));
        // Over limit/8 of the budget: refused, nothing changes; dropping releases every hold.
        let cap = stats_cap(base.memory().limit()) as usize;
        assert!(!stats.hold_decoded(cap + 1));
        assert_eq!(stats.held(), 3);
        assert!(stats.hold_decoded(cap), "exactly the cap fits");
        drop(stats);
        assert_eq!(base.memory().used(crate::memory_manager::Pool::Resident), before, "released with the holds");
        // Over limit/8 of the budget: not read, nothing held, the caller recomputes.
        let small = crate::memory_manager::MemoryManager::new(8 * 8);
        let capped = DiskSnapshot::open_with_memory(&with, std::sync::Arc::clone(&small)).unwrap();
        let held = small.used(crate::memory_manager::Pool::Resident);
        assert!(capped.persisted_stats().is_none());
        assert_eq!(small.used(crate::memory_manager::Pool::Resident), held);
        assert_eq!(stats_cap(usize::MAX), stats_file::MAX_FILE);
        // A damaged statistics file reads as absent; the base still opens.
        let mut bytes = fs::read(with.join(STATS_FILE)).unwrap();
        *bytes.last_mut().unwrap() ^= 1;
        fs::write(with.join(STATS_FILE), &bytes).unwrap();
        assert_eq!(DiskSnapshot::open(&with).unwrap().persisted_stats().map(|s| s.payload), None);
        // A failing producer: the base is published without statistics.
        set_stats_producer_on_this_thread(Some(Box::new(|_: &DiskSnapshot| Err(io::Error::other("no statistics")))));
        let without = parent.join("without");
        crate::external_build::from_dataset_keeping(&without, &source(), REQUIRED_ORDERS).unwrap();
        assert_eq!(&fs::read(without.join("MANIFEST")).unwrap()[..8], b"RDFSNAP8");
        assert!(!without.join(STATS_FILE).exists() && !without.join(STAGED_MANIFEST).exists());
        assert_eq!(DiskSnapshot::open(&without).unwrap().persisted_stats().map(|s| s.payload), None);
        // No producer: the manifest is RDFSNAP6 exactly as before.
        set_stats_producer_on_this_thread(None);
        let plain = parent.join("plain");
        crate::external_build::from_dataset_keeping(&plain, &source(), REQUIRED_ORDERS).unwrap();
        assert_eq!(&fs::read(plain.join("MANIFEST")).unwrap()[..8], b"RDFSNAP6");
        assert_eq!(DiskSnapshot::open(&plain).unwrap().persisted_stats().map(|s| s.payload), None);
        fs::remove_dir_all(&parent).unwrap();
    }
    /// A dataset base (`RDFSNAP5`): every named graph view answers like the overlay it was written from (by term)
    /// and like a row model of its quad rows (by ID) for every order, prefix and seek; the catalog keeps empty graphs.
    #[test]
    fn dataset_base_matches_its_source_and_a_row_model() {
        crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
        use crate::model::{Change, DatasetChange, GraphTarget};
        use triplelight_core::storage::DatasetView;
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let mut changes = Vec::new();
        for i in 0..400u32 {
            let t = Triple::new(iri(&format!("s{}", i % 23)), iri(&format!("p{}", i % 4)), Literal::new_simple_literal(format!("{}", i % 31)));
            let g = ["g1", "g2", "g3"][(i % 3) as usize];
            changes.push(DatasetChange::Quad(GraphTarget::Named(iri(g)), Change::Insert, t.clone()));
            if i % 5 == 0 { changes.push(DatasetChange::Quad(GraphTarget::Default, Change::Insert, t)) }
        }
        changes.push(DatasetChange::Create { graph: iri("empty"), silent: false });
        let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
        let parent = std::env::temp_dir().join(format!("rdf-dataset-base-{}", std::process::id()));
        let _ = fs::remove_dir_all(&parent);
        fs::create_dir(&parent).unwrap();
        let dir = parent.join("base");
        write_disk_dataset(&dir, &source).unwrap();
        assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP5");
        let disk = std::sync::Arc::new(DiskSnapshot::open(&dir).unwrap());
        disk.verify().unwrap();
        let rows_as_text = |view: &dyn Snapshot, perm: Perm| -> Vec<String> {
            let mut v = Vec::new();
            for b in view.scan(perm, &[]) {
                let b = b.unwrap();
                let r = |id: TermId| view.resolve(id).unwrap().to_string();
                for ((&s, &p), &o) in b.cols[0].iter().zip(&b.cols[1]).zip(&b.cols[2]) { v.push(format!("{} {} {}", r(s), r(p), r(o))) }
            }
            v.sort();
            v
        };
        for p in Perm::ALL { assert_eq!(rows_as_text(&*disk, p), rows_as_text(&source, p), "default {p:?}") }
        let names = |ids: Vec<TermId>, d: &dyn Dictionary| -> Vec<String> { let mut v: Vec<String> = ids.into_iter().map(|g| d.resolve(g).unwrap().to_string()).collect(); v.sort(); v };
        assert_eq!(names(disk.graph_names(), &*disk), names(source.graph_names().unwrap(), &source));
        assert_eq!(disk.graph_names().len(), 4, "the empty graph is in the catalog");
        for g in disk.graph_names() {
            let view = disk.graph_view(g).unwrap();
            let src = source.graph(source.lookup(&disk.resolve(g).unwrap()).unwrap().unwrap()).unwrap().unwrap();
            let mut spo: Vec<[TermId; 3]> = Vec::new();
            for b in view.scan(Perm::Spo, &[]) { let b = b.unwrap(); spo.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])) }
            for p in Perm::ALL {
                assert_eq!(rows_as_text(&view, p), rows_as_text(src, p), "graph {g:?} {p:?}");
                let order = p.order();
                let mut rows: Vec<[TermId; 3]> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
                rows.sort();
                let mut prefixes: Vec<Vec<TermId>> = vec![vec![], vec![TermId(1)]];
                for r in rows.iter().step_by(7) { for k in 1..=3 { prefixes.push(r[..k].to_vec()) } }
                for prefix in &prefixes {
                    let want: Vec<[TermId; 3]> = rows.iter().filter(|r| r[..prefix.len()] == prefix[..]).copied().collect();
                    let mut got = Vec::new();
                    for b in view.scan(p, prefix) { let b = b.unwrap(); got.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])) }
                    assert_eq!(got, want, "{p:?} {prefix:?}");
                    assert_eq!(view.count(p, prefix).unwrap(), want.len() as u64);
                    if prefix.len() < 3 {
                        for target in want.iter().map(|r| r[prefix.len()]).chain([TermId(0), TermId(u64::MAX)]) {
                            let expect = want.iter().map(|r| r[prefix.len()]).filter(|&v| v >= target).min();
                            assert_eq!(view.seek(p, prefix, target).unwrap(), expect);
                        }
                    }
                }
            }
        }
        assert!(disk.graph_view(TermId(1)).is_none());
        // Without named graphs the dataset writer gives exactly the RDFSNAP4 base of the default graph.
        let plain = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_changes(
            &changes.iter().filter_map(|c| match c { DatasetChange::Quad(GraphTarget::Default, ch, t) => Some((*ch, t.clone())), _ => None }).collect::<Vec<_>>()).unwrap().0;
        let (a, b) = (parent.join("a"), parent.join("b"));
        write_disk_dataset(&a, &plain).unwrap();
        write_disk_snapshot(&b, &plain).unwrap();
        for entry in fs::read_dir(&b).unwrap() {
            let name = entry.unwrap().file_name();
            assert_eq!(fs::read(a.join(&name)).unwrap(), fs::read(b.join(&name)).unwrap(), "{name:?}");
        }
        assert_eq!(&fs::read(a.join("MANIFEST")).unwrap()[..8], b"RDFSNAP4");
        // Corruption: a catalog byte fails open; a quad row swapped in one order fails verify.
        drop(disk);
        let catalog = fs::read(dir.join(CATALOG_FILE)).unwrap();
        let mut bad_catalog = catalog.clone();
        bad_catalog[20] ^= 1;
        fs::write(dir.join(CATALOG_FILE), &bad_catalog).unwrap();
        assert!(DiskSnapshot::open(&dir).is_err());
        fs::write(dir.join(CATALOG_FILE), &catalog).unwrap();
        let gpos = DiskIndex::<4>::open(dir.join("gpos")).unwrap();
        let mut rows: Vec<[TermId; 4]> = (0..gpos.len()).map(|i| gpos.get(i).unwrap()).collect();
        drop(gpos);
        let last = rows.len() - 1;
        rows[last][3] = TermId(rows[last][3].0 + 1); // a row that is in no other order
        rows.sort();
        rows.dedup();
        let mut out = Vec::new();
        crate::disk_index::write_index(&mut out, rows.into_iter()).unwrap();
        fs::write(dir.join("gpos"), &out).unwrap();
        // Keep the manifest's identity in step, so only verify can notice.
        let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
        let slot = 7 + 3;
        manifest[8 + slot * 32..8 + slot * 32 + 32].copy_from_slice(&DiskIndex::<4>::open(dir.join("gpos")).unwrap().identity());
        fs::write(dir.join("MANIFEST"), &manifest).unwrap();
        let reopened = DiskSnapshot::open(&dir).unwrap();
        assert!(reopened.verify().is_err());
        fs::remove_dir_all(parent).unwrap();
    }

    /// A dataset whose named graphs are all empty (only `CREATE GRAPH`): the base builds with empty quad orders,
    /// lists every graph, verifies, and each view is empty.
    /// #45 step 4 store gate: every stored term reads back and is found again by its text, `lookup(resolve(id)) ==
    /// Some(id)`, in an in-memory build (`RDFSNAP3`), an external build (`RDFSNAP4`) and a dataset base (`RDFSNAP5`).
    /// The term dictionaries search by the text `Display` renders, so a rendering change would make stored terms
    /// unfindable while `verify` still passes. The stores are byte-identical to main's (PR #103), so this also covers
    /// stores built by main.
    #[test]
    fn every_stored_term_is_found_by_its_text() {
        crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
        use crate::model::{Change, DatasetChange, GraphTarget};
        use triplelight_core::storage::DatasetView;
        use triplelight_rdf::BlankNode;
        let iri = |s: &str| NamedNode::new(s).unwrap();
        let xsd = |t: &str| iri(&format!("http://www.w3.org/2001/XMLSchema#{t}"));
        let objects: Vec<Term> = vec![
            Literal::new_simple_literal("plain").into(),
            Literal::new_simple_literal("tab\t new\n line\r \"quote\" back\\slash").into(),
            Literal::new_simple_literal("control \u{0} \u{1} \u{1f} \u{7f}").into(),
            Literal::new_simple_literal("é ü 中文 \u{1F600}").into(),
            Literal::new_simple_literal("").into(),
            Literal::new_simple_literal("seven!!").into(), // a short string: an inline ID in memory stores
            Literal::new_language_tagged_literal("hello", "en-GB").unwrap().into(),
            Literal::new_language_tagged_literal("hallo", "DE-at").unwrap().into(),
            Literal::new_typed_literal("0042", xsd("integer")).into(),
            Literal::new_typed_literal("typed string", xsd("string")).into(),
            Literal::new_typed_literal("1.5e3", xsd("double")).into(),
            Literal::new_typed_literal("x", iri("http://ex/custom-type")).into(),
            iri("http://ex/é/%20?q=1#frag").into(),
            iri(&format!("http://ex/long/{}", "seg/".repeat(500))).into(),
            BlankNode::new("b1").unwrap().into(),
            BlankNode::new("a1b2c3d4e5f6a7b8").unwrap().into(), // hex: oxrdf's numeric-ID form
            BlankNode::new("0123").unwrap().into(),
            BlankNode::default().into(),
        ];
        let subjects = [iri("http://ex/s"), iri("http://ex/s2")];
        let mut triples = Vec::new();
        for (i, o) in objects.iter().enumerate() {
            let s: triplelight_rdf::NamedOrBlankNode = if i % 3 == 0 { BlankNode::new(format!("s{i}")).unwrap().into() } else { subjects[i % 2].clone().into() };
            triples.push(Triple::new(s, iri(&format!("http://ex/p{}", i % 4)), o.clone()));
        }
        let check = |label: &str, dir: &Path, named: bool| {
            let disk = std::sync::Arc::new(DiskSnapshot::open(dir).unwrap());
            disk.verify().unwrap();
            let mut ids: Vec<TermId> = Vec::new();
            let mut views: Vec<&dyn Snapshot> = vec![&*disk];
            let graph_views: Vec<DiskGraph> = disk.graph_names().into_iter().filter_map(|g| { ids.push(g); disk.graph_view(g) }).collect();
            for v in &graph_views { views.push(v) }
            for view in views {
                for b in view.scan(Perm::Spo, &[]) { let b = b.unwrap(); for c in &b.cols { ids.extend(c.iter().copied()) } }
            }
            ids.sort_unstable();
            ids.dedup();
            assert!(ids.len() > objects.len(), "{label}: {} IDs", ids.len());
            for &id in &ids {
                let term = disk.resolve(id).unwrap();
                assert_eq!(disk.lookup(&term).unwrap(), Some(id), "{label}: {term} (id {id:?}) is not found by its text");
            }
            assert_eq!(disk.lookup(&Literal::new_simple_literal("never stored").into()).unwrap(), None, "{label}");
            if named { assert_eq!(disk.graph_names().len(), 2, "{label}") }
            assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], match (label, named) { ("in-memory", _) => b"RDFSNAP3", (_, false) => b"RDFSNAP4", (_, true) => b"RDFSNAP5" }, "{label}");
        };
        let parent = std::env::temp_dir().join(format!("rdf-lookup-round-trip-{}", std::process::id()));
        let _ = fs::remove_dir_all(&parent);
        fs::create_dir(&parent).unwrap();
        // In-memory build: RDFSNAP3 (two dictionary files).
        let memory = MemorySnapshot::from_triples(triples.clone());
        DiskSnapshot::create(parent.join("memory"), &memory).unwrap();
        check("in-memory", &parent.join("memory"), false);
        // External build: RDFSNAP4 (the unified dictionary).
        write_disk_snapshot(parent.join("external"), &memory).unwrap();
        check("external", &parent.join("external"), false);
        // Dataset base: RDFSNAP5, with the same terms also in named graphs and as graph names.
        let mut changes: Vec<DatasetChange> = triples.iter().map(|t| DatasetChange::Quad(GraphTarget::Default, Change::Insert, t.clone())).collect();
        for (i, t) in triples.iter().enumerate() {
            changes.push(DatasetChange::Quad(GraphTarget::Named(iri(if i % 2 == 0 { "http://ex/g/é" } else { "http://ex/g2" })), Change::Insert, t.clone()));
        }
        let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
        assert_eq!(source.graph_names().unwrap().len(), 2);
        write_disk_dataset(parent.join("dataset"), &source).unwrap();
        check("dataset", &parent.join("dataset"), true);
        fs::remove_dir_all(parent).unwrap();
    }

    #[test]
    fn dataset_base_with_only_empty_named_graphs() {
        crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
        use crate::model::{Change, DatasetChange, GraphTarget};
        let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
        let changes = vec![
            DatasetChange::Quad(GraphTarget::Default, Change::Insert, Triple::new(iri("s"), iri("p"), Literal::new_simple_literal("o"))),
            DatasetChange::Create { graph: iri("e1"), silent: false },
            DatasetChange::Create { graph: iri("e2"), silent: false },
        ];
        let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
        let dir = std::env::temp_dir().join(format!("rdf-dataset-empty-graphs-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        write_disk_dataset(&dir, &source).unwrap();
        assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP5");
        let disk = std::sync::Arc::new(DiskSnapshot::open(&dir).unwrap());
        disk.verify().unwrap();
        let mut names: Vec<String> = disk.graph_names().into_iter().map(|g| disk.resolve(g).unwrap().to_string()).collect();
        names.sort();
        assert_eq!(names, ["<http://ex/e1>", "<http://ex/e2>"]);
        for g in disk.graph_names() {
            let view = disk.graph_view(g).unwrap();
            for p in Perm::ALL {
                assert_eq!(view.count(p, &[]).unwrap(), 0);
                assert!(view.scan(p, &[]).next().is_none());
                assert_eq!(view.seek(p, &[], TermId(0)).unwrap(), None);
            }
        }
        assert_eq!(disk.count(Perm::Spo, &[]).unwrap(), 1);
        assert!(!dir.join(".quads.raw").exists(), "no scratch is left behind");
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn generic_snapshot_writer_reopens_and_refuses_overwrite() {
        let source = MemorySnapshot::from_triples([Triple::new(
            NamedNode::new("urn:s").unwrap(),
            NamedNode::new("urn:p").unwrap(),
            Literal::new_language_tagged_literal("hello", "en").unwrap(),
        )]);
        let parent = std::env::temp_dir().join(format!("rdf-disk-generic-{}", std::process::id()));
        fs::create_dir(&parent).unwrap();
        let first = parent.join("first");
        let second = parent.join("second");
        write_disk_snapshot(&first, &source).unwrap();
        let disk = DiskSnapshot::open(&first).unwrap();
        write_disk_snapshot(&second, &disk).unwrap();
        assert!(write_disk_snapshot(&second, &disk).is_err());
        let copy = DiskSnapshot::open(&second).unwrap();
        copy.verify().unwrap();
        let q = "SELECT ?s ?p ?o WHERE { ?s ?p ?o }";
        assert_eq!(
            format!("{:?}", crate::exec::query(&source, q).unwrap()),
            format!("{:?}", crate::exec::query(&copy, q).unwrap())
        );
        drop(copy);
        drop(disk);
        fs::remove_dir_all(parent).unwrap();
    }
    #[test]
    fn lazy_dictionary_block_corruption_is_reported_as_query_error() {
        let triple = Triple::new(
            NamedNode::new("urn:s").unwrap(),
            NamedNode::new("urn:p").unwrap(),
            Literal::new_simple_literal("data"),
        );
        let source = MemorySnapshot::from_triples([triple]);
        let dir =
            std::env::temp_dir().join(format!("rdf-lazy-query-corrupt-{}", std::process::id()));
        DiskSnapshot::create(&dir, &source).unwrap();
        let path = dir.join("dictionary.term");
        let mut bytes = fs::read(&path).unwrap();
        bytes[8] ^= 1;
        fs::write(path, bytes).unwrap();
        let disk = DiskSnapshot::open(&dir).unwrap();
        let err = crate::exec::query(&disk, "SELECT ?o WHERE { <urn:s> <urn:p> ?o }").unwrap_err();
        assert_eq!(err.kind, crate::exec::QueryErrorKind::Storage);
        drop(disk);
        fs::remove_dir_all(dir).unwrap();
    }
    #[test]
    fn lazy_dictionary_corruption_aborts_id_serialization() {
        let triple = Triple::new(
            NamedNode::new("urn:s").unwrap(),
            NamedNode::new("urn:p").unwrap(),
            Literal::new_simple_literal("data"),
        );
        let source = MemorySnapshot::from_triples([triple]);
        let dir =
            std::env::temp_dir().join(format!("rdf-lazy-output-corrupt-{}", std::process::id()));
        DiskSnapshot::create(&dir, &source).unwrap();
        let path = dir.join("dictionary.id");
        let mut bytes = fs::read(&path).unwrap();
        bytes[8] ^= 1;
        fs::write(path, bytes).unwrap();
        let disk = DiskSnapshot::open(&dir).unwrap();
        let opts = crate::exec::Options {
            raw_ids: true,
            ..Default::default()
        };
        let crate::exec::QueryResult::Ids(result) =
            crate::exec::query_with(&disk, "SELECT ?s ?p ?o WHERE { ?s ?p ?o }", &opts).unwrap()
        else {
            panic!("expected IDs")
        };
        assert!(crate::exec::results::serialize_ids(&result, &disk).is_err());
        drop(disk);
        fs::remove_dir_all(dir).unwrap();
    }
    #[test]
    fn deep_verification_finds_consistent_checksum_with_wrong_permutation() {
        let p = NamedNode::new("urn:p").unwrap();
        let t = Triple::new(
            NamedNode::new("urn:s").unwrap(),
            p,
            Literal::new_simple_literal("x"),
        );
        let source = MemorySnapshot::from_triples([t]);
        let dir = std::env::temp_dir().join(format!("rdf-disk-perms-{}", std::process::id()));
        DiskSnapshot::create(&dir, &source).unwrap();
        let mut out = File::create(dir.join("sop")).unwrap();
        write_index(&mut out, source.index_rows(0)).unwrap();
        drop(out);
        let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
        let offset = 8 + 3 * 32;
        manifest[offset..offset + 32]
            .copy_from_slice(&DiskIndex::<3>::open(dir.join("sop")).unwrap().identity());
        fs::write(dir.join("MANIFEST"), manifest).unwrap();
        let disk = DiskSnapshot::open(&dir).unwrap();
        assert!(disk.verify_permutations().is_err());
        drop(disk);
        fs::remove_dir_all(dir).unwrap();
    }
    /// Three triples whose IDs are all in the dictionary, written as a fresh snapshot in `dir`.
    fn three_triple_snapshot(dir: &Path) -> MemorySnapshot {
        let p = NamedNode::new("urn:p").unwrap();
        let source = MemorySnapshot::from_triples((0..3).map(|i| {
            Triple::new(NamedNode::new(format!("urn:s{i}")).unwrap(), p.clone(), Literal::new_simple_literal(format!("value number {i}")))
        }));
        DiskSnapshot::create(dir, &source).unwrap();
        source
    }
    /// Replace one manifest slot's file: slot 0 term dictionary, 1 ID dictionary, 2.. the six orders of `Perm::ALL`.
    fn replace_manifest_identity(dir: &Path, slot: usize, identity: [u8; 32]) {
        let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
        manifest[8 + slot * 32..8 + (slot + 1) * 32].copy_from_slice(&identity);
        fs::write(dir.join("MANIFEST"), manifest).unwrap();
    }
    fn rewrite_order(dir: &Path, perm: Perm, mut rows: Vec<[TermId; 3]>) {
        rows.sort_unstable();
        let name = FILES[1 + Perm::ALL.iter().position(|x| *x == perm).unwrap()];
        fs::remove_file(dir.join(name)).unwrap();
        let mut out = File::create(dir.join(name)).unwrap();
        write_index(&mut out, rows.into_iter()).unwrap();
        drop(out);
        let slot = 2 + Perm::ALL.iter().position(|x| *x == perm).unwrap();
        replace_manifest_identity(dir, slot, DiskIndex::<3>::open(dir.join(name)).unwrap().identity());
    }
    fn verify_error(dir: &Path) -> String {
        let disk = DiskSnapshot::open(dir).unwrap();
        let err = disk.verify().expect_err("verify must fail").to_string();
        drop(disk);
        fs::remove_dir_all(dir).unwrap();
        err
    }
    #[test]
    fn verify_rejects_a_non_spo_order_with_one_triple_swapped_for_another_valid_triple() {
        // Same count, still sorted, every ID valid, but one row is a triple SPO does not contain (Kaiming 0b631830):
        // exactly the case the SPO-only reference check depends on the permutation phase to catch.
        let dir = std::env::temp_dir().join(format!("rdf-verify-swap-{}", std::process::id()));
        let source = three_triple_snapshot(&dir);
        let spo: Vec<[TermId; 3]> = source.index_rows(0).collect();
        let order = Perm::Osp.order();
        let mut osp: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
        let foreign = [spo[0][0], spo[0][1], spo[1][2]]; // s0 p o1: valid IDs, not a stored triple
        osp[2] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
        rewrite_order(&dir, Perm::Osp, osp);
        assert!(verify_error(&dir).contains("permutation contents disagree"));
    }
    #[test]
    fn verify_rejects_an_id_missing_from_the_dictionary_that_only_a_non_spo_order_contains() {
        let dir = std::env::temp_dir().join(format!("rdf-verify-unknown-{}", std::process::id()));
        let source = three_triple_snapshot(&dir);
        let spo: Vec<[TermId; 3]> = source.index_rows(0).collect();
        let order = Perm::Pos.order();
        let mut pos: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
        let unknown = TermId((1 << 60) | 0x0fff_ffff_ffff_fff0);
        let foreign = [unknown, spo[0][1], spo[0][2]];
        pos[1] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
        rewrite_order(&dir, Perm::Pos, pos);
        assert!(verify_error(&dir).contains("permutation contents disagree"));
    }
    #[test]
    fn verify_rejects_a_term_index_that_disagrees_with_the_id_index() {
        let dir = std::env::temp_dir().join(format!("rdf-verify-dict-swap-{}", std::process::id()));
        three_triple_snapshot(&dir);
        let by_term = super::super::lazy_dictionary::LazyIndex::open(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term).unwrap();
        let mut rows = Vec::new();
        by_term.for_each(&mut |id, term| { rows.push((id, term.clone())); Ok(()) }).unwrap();
        drop(by_term);
        // Swap the IDs of the first two terms: still a valid, sorted term index, but it disagrees with the ID index.
        let (a, b) = (rows[0].0, rows[1].0);
        rows[0].0 = b;
        rows[1].0 = a;
        rows.sort_by(|x, y| x.1.to_string().cmp(&y.1.to_string()).then(x.0.cmp(&y.0)));
        fs::remove_file(dir.join("dictionary.term")).unwrap();
        super::super::lazy_dictionary::write_index(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term, rows.into_iter().map(Ok)).unwrap();
        let identity = super::super::lazy_dictionary::LazyIndex::open(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term).unwrap().identity();
        replace_manifest_identity(&dir, 0, identity);
        assert!(verify_error(&dir).contains("dictionary index disagreement"));
    }
    #[test]
    fn a_term_index_cannot_repeat_a_term_under_two_ids() {
        // Term-order keys are the term text alone, and both the writer and every block decode require strictly
        // increasing keys, so a repeated term is unrepresentable; `verify` keeps an explicit guard as well.
        let dir = std::env::temp_dir().join(format!("rdf-verify-dict-dup-{}", std::process::id()));
        three_triple_snapshot(&dir);
        let by_term = super::super::lazy_dictionary::LazyIndex::open(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term).unwrap();
        let mut rows = Vec::new();
        by_term.for_each(&mut |id, term| { rows.push((id, term.clone())); Ok(()) }).unwrap();
        drop(by_term);
        rows[1].1 = rows[0].1.clone();
        rows.sort_by(|x, y| x.1.to_string().cmp(&y.1.to_string()).then(x.0.cmp(&y.0)));
        let path = dir.join("dictionary.term.dup");
        let err = super::super::lazy_dictionary::write_index(&path, super::super::lazy_dictionary::Order::Term, rows.into_iter().map(Ok)).unwrap_err();
        assert!(err.to_string().contains("not unique"), "{err}");
        fs::remove_dir_all(dir).unwrap();
    }
    // ---- RDFSNAP4 (external-build) stores: the verify corruption cases of the RDFSNAP3 tests above ----
    /// Builds a three-triple store through the external build (manifest RDFSNAP4) and returns its SPO rows.
    fn unified_snapshot(dir: &Path) -> Vec<[TermId; 3]> {
        let nt = dir.with_extension("nt");
        let text: String = (0..3).map(|i| format!("<urn:s{i}> <urn:p> \"value number {i}\" .\n")).collect();
        fs::write(&nt, text).unwrap();
        super::super::external_build::from_nt(dir, Some(&nt)).unwrap();
        fs::remove_file(&nt).unwrap();
        let disk = DiskSnapshot::open(dir).unwrap();
        assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP4");
        let spo = disk.index(Perm::Spo);
        (0..spo.len()).map(|i| spo.get(i).unwrap()).collect()
    }
    /// RDFSNAP4 manifest slots: 0 the unified dictionary, 1.. the six orders of `Perm::ALL`.
    fn replace_identity4(dir: &Path, slot: usize, identity: [u8; 32]) {
        let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
        manifest[8 + slot * 32..8 + (slot + 1) * 32].copy_from_slice(&identity);
        fs::write(dir.join("MANIFEST"), manifest).unwrap();
    }
    fn rewrite_order4(dir: &Path, perm: Perm, mut rows: Vec<[TermId; 3]>) {
        rows.sort_unstable();
        let pos = Perm::ALL.iter().position(|x| *x == perm).unwrap();
        let name = FILES[1 + pos];
        fs::remove_file(dir.join(name)).unwrap();
        let mut out = File::create(dir.join(name)).unwrap();
        write_index(&mut out, rows.into_iter()).unwrap();
        drop(out);
        replace_identity4(dir, 1 + pos, DiskIndex::<3>::open(dir.join(name)).unwrap().identity());
    }
    #[test]
    fn unified_verify_rejects_a_non_spo_order_with_one_triple_swapped() {
        crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
        let dir = std::env::temp_dir().join(format!("rdf-verify4-swap-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let spo = unified_snapshot(&dir);
        let order = Perm::Osp.order();
        let mut osp: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
        let foreign = [spo[0][0], spo[0][1], spo[1][2]];
        osp[2] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
        rewrite_order4(&dir, Perm::Osp, osp);
        assert!(verify_error(&dir).contains("permutation contents disagree"));
    }
    #[test]
    fn unified_verify_rejects_an_id_missing_from_the_dictionary() {
        crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
        let dir = std::env::temp_dir().join(format!("rdf-verify4-unknown-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let spo = unified_snapshot(&dir);
        let order = Perm::Pos.order();
        let mut pos: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
        let unknown = TermId((1 << 60) | 0x0fff_ffff_ffff_fff0);
        let foreign = [unknown, spo[0][1], spo[0][2]];
        pos[1] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
        rewrite_order4(&dir, Perm::Pos, pos);
        assert!(verify_error(&dir).contains("permutation contents disagree"));
    }
    mod corruption;
    #[test]
    fn roundtrip_prefix_seek_and_checksum() {
        let p = NamedNode::new("urn:p").unwrap();
        let triples: Vec<_> = (0..600)
            .map(|i| {
                Triple::new(
                    NamedNode::new(format!("urn:s{i}")).unwrap(),
                    p.clone(),
                    Literal::new_simple_literal(format!("v{}", i % 4)),
                )
            })
            .collect();
        let source = MemorySnapshot::from_triples(triples.clone());
        let dir = std::env::temp_dir().join(format!("rdf-disk-snapshot-{}", std::process::id()));
        DiskSnapshot::create(&dir, &source).unwrap();
        let disk = DiskSnapshot::open(&dir).unwrap();
        disk.verify_permutations().unwrap();
        for perm in Perm::ALL {
            let src: Vec<_> = source
                .scan(perm, &[])
                .map(|b| b.unwrap())
                .flat_map(|b| {
                    (0..b.len())
                        .map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])
                        .collect::<Vec<_>>()
                })
                .collect();
            let dst: Vec<_> = disk
                .scan(perm, &[])
                .map(|b| b.unwrap())
                .flat_map(|b| {
                    (0..b.len())
                        .map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])
                        .collect::<Vec<_>>()
                })
                .collect();
            assert_eq!(src, dst);
            for row in src.iter().step_by(17) {
                for n in 0..=3 {
                    let prefix = &row[..n];
                    assert_eq!(
                        source.count(perm, prefix).unwrap(),
                        disk.count(perm, prefix).unwrap()
                    );
                    if n < 3 {
                        assert_eq!(
                            source.seek(perm, prefix, row[n]).unwrap(),
                            disk.seek(perm, prefix, row[n]).unwrap()
                        );
                    }
                }
            }
        }
        for query in [
            "SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s LIMIT 25",
            "ASK { <urn:s5> <urn:p> \"v1\" }",
            "SELECT ?s WHERE { ?s <urn:p> \"v2\" } ORDER BY ?s LIMIT 10",
        ] {
            let memory = crate::exec::query(&source, query).unwrap();
            let persisted = crate::exec::query(&disk, query).unwrap();
            assert_eq!(
                crate::exec::results::serialize(&memory),
                crate::exec::results::serialize(&persisted)
            );
        }
        let t: Term = triples[7].object.clone();
        assert_eq!(disk.lookup(&t).unwrap(), source.lookup(&t).unwrap());
        assert_eq!(disk.resolve(disk.lookup(&t).unwrap().unwrap()).unwrap(), t);
        drop(disk);
        let path = dir.join("spo");
        let mut bytes = fs::read(&path).unwrap();
        *bytes.last_mut().unwrap() ^= 1;
        fs::write(path, bytes).unwrap();
        assert!(DiskSnapshot::open(&dir).is_err());
        fs::remove_dir_all(dir).unwrap();
    }

    /// A disk base keeps its wide tables beside it: the first `with_tables` builds and writes `tables.v1`, the next
    /// reads it, and a read-only one writes nothing.
    #[test]
    fn a_disk_base_keeps_its_wide_tables_beside_it() {
        use crate::wide_tables::{BuildOptions, Rebuild, TablesSource};
        let dir = std::env::temp_dir().join(format!("rdf-base-tables-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let ty = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>";
        let nt: String = (0..50).map(|i| format!("<urn:s{i}> {ty} <urn:T> .\n<urn:s{i}> <urn:p> <urn:o{}> .\n", i % 5)).collect();
        write_disk_snapshot(&dir, &MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap()).unwrap();
        let options = BuildOptions { min_fill: 0.5, min_share: 0.0 };
        let (_, source) = DiskSnapshot::open(&dir).unwrap().with_tables(options, false).unwrap();
        assert_eq!(source, TablesSource::BuiltUnsaved { reason: Rebuild::Missing });
        assert!(!dir.join(crate::wide_tables::TABLE_FILE).exists(), "read-only: nothing written");
        let (built, source) = DiskSnapshot::open(&dir).unwrap().with_tables(options, true).unwrap();
        assert_eq!(source, TablesSource::Built { reason: Rebuild::Missing });
        assert!(built.table_count() > 0);
        let (loaded, source) = DiskSnapshot::open(&dir).unwrap().with_tables(options, true).unwrap();
        assert_eq!(source, TablesSource::Loaded);
        assert_eq!((loaded.table_count(), loaded.table_triples()), (built.table_count(), built.table_triples()));
        fs::remove_dir_all(&dir).unwrap();
    }
}
#[cfg(test)]
mod read_ahead_tests;
