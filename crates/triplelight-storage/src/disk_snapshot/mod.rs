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
/// The orders the base in `dir` keeps (bits of `Perm::ALL` positions): the order set of an RDFSNAP6 or later base
/// (every one from RDFSNAP6 on records it in the same byte), or all six.
pub(super) fn kept_orders(dir: &Path) -> io::Result<u8> {
    let mut head = [0u8; 9];
    let mut manifest = File::open(dir.join("MANIFEST"))?;
    manifest.read_exact(&mut head[..8])?;
    if !matches!(&head[..8], b"RDFSNAP6" | b"RDFSNAP7" | b"RDFSNAP8" | b"RDFSNAP9") { return Ok(ALL_ORDERS) }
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
        self.open_joinable(dir).map(|base| (base.snapshot, base.named))
    }
    fn open_joinable(&self, dir: &Path) -> io::Result<crate::store::OpenedBase> {
        let snap = std::sync::Arc::new(DiskSnapshot::open(dir)?);
        let named = snap.graph_names().into_iter().map(|g| {
            let view = snap.graph_view(g).expect("a listed graph has a view");
            (g, std::sync::Arc::new(view) as std::sync::Arc<dyn Snapshot>)
        }).collect();
        let join = Some(snap.block_budget_join());
        Ok(crate::store::OpenedBase { snapshot: snap, named, join })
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
    /// Spill buffers reserved at open for a base that derives an order (`derived_order::SpillPool`).
    spill_pool: std::sync::Arc<super::derived_order::SpillPool>,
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
        Self::open_in(dir.as_ref(), "MANIFEST", crate::process_memory(), crate::disk_index::cache_budget_bytes())
    }
    /// `open` charging the given memory budget (L3) instead of a manager of its own, so a server can hand every
    /// store one shared manager. The base's resident directory bytes are held in it for the snapshot's whole life.
    pub fn open_with_memory(dir: impl AsRef<Path>, memory: std::sync::Arc<crate::memory_manager::MemoryManager>) -> io::Result<Self> {
        Self::open_in(dir.as_ref(), "MANIFEST", memory, crate::disk_index::cache_budget_bytes())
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
        Some(PersistedStats::new(payload, hold, cap))
    }
    /// `open` from the manifest file `name` (the build opens a staged base from `STAGED_MANIFEST` this way).
    fn open_manifest(dir: &Path, name: &str) -> io::Result<Self> {
        Self::open_in(dir, name, crate::process_memory(), crate::disk_index::cache_budget_bytes())
    }
    /// Opens with `cache_bytes` as this base's cache budget. One split of it: the dictionary takes three of `shares`
    /// shares and the index files take theirs, from the same bytes, so together they never exceed it. The budget is
    /// capped at `memory`'s limit: above it, the index files' floors alone could pass the limit while an old base is
    /// still held (#228).
    fn open_in(dir: &Path, name: &str, memory: std::sync::Arc<crate::memory_manager::MemoryManager>, cache_bytes: usize) -> io::Result<Self> {
        let cache_bytes = cache_bytes.min(memory.limit());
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
            // RDFSNAP9 (#177): RDFSNAP8 plus a mandatory seal trailer (`dictionary.seal`, base_format::seal_file).
            b"RDFSNAP9" => 9,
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
        let rdf12_base = version == 7 || (version >= 8 && {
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
        let core_sha: [u8; 32] = manifest.hash.clone().finalize().into();
        let stats = if version >= 8 {
            let core = core_sha;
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
        // RDFSNAP9: the seal trailer (the seal file's length and SHA-256), checked against the dictionary below.
        let seal_trailer = if version == 9 {
            let len = number(&mut manifest)?;
            let mut sha256 = [0u8; 32];
            manifest.read_exact(&mut sha256)?;
            Some(super::base_format::seal_file::Written { len, sha256 })
        } else {
            None
        };
        let mut extra = [0];
        if manifest.read(&mut extra)? != 0 {
            return Err(bad("manifest trailing bytes"));
        }
        let manifest_sha = manifest.hash.finalize().into();
        let mut lender: Option<std::sync::Arc<super::lazy_dictionary::DictionaryCache>> = None;
        let (dictionary, index_offset) = if version >= 4 {
            use super::lazy_dictionary::{DictionaryCache, LazyIndex, Order, UNIFIED_FILE};
            // The snapshot keeps the cache's handle to lend it to the index files' budget below.
            let cache = DictionaryCache::with_shares(cache_bytes, shares, std::sync::Arc::clone(&memory));
            let unified = LazyIndex::open_shared(&dir.join(UNIFIED_FILE), Order::Unified, std::sync::Arc::clone(&cache))?;
            if unified.identity() != expected[0] {
                return Err(bad("dictionary directory checksum mismatch"));
            }
            // RDFSNAP9: the seal must name exactly this verifier, scope, dictionary and base, or the base does not open
            // (fail closed, Jianlin 41978a49). Only then may reads skip the per-term parse of unrequested terms.
            if let Some(trailer) = seal_trailer {
                use super::lazy_dictionary::{SEAL_SCOPE, VERIFIER_VERSION};
                let seal = super::base_format::seal_file::read(dir, trailer)?;
                if seal.version != VERIFIER_VERSION || seal.scope != SEAL_SCOPE {
                    return Err(bad("dictionary seal: another verifier version or scope"));
                }
                if seal.blocks != unified.block_count() || seal.dictionary != unified.identity() || seal.core != core_sha {
                    return Err(bad("dictionary seal: not this base's dictionary"));
                }
                unified.set_sealed();
            }
            lender = Some(cache);
            (DictionaryBackend::Unified(unified), 1)
        } else if version == 3 {
            use super::lazy_dictionary::{DictionaryCache, LazyIndex, Order};
            let cache = DictionaryCache::with_shares(cache_bytes, crate::disk_index::DEFAULT_SHARES, std::sync::Arc::clone(&memory));
            lender = Some(std::sync::Arc::clone(&cache));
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
        let share = cache_bytes as u64 / shares.max(1) as u64;
        let budget = crate::disk_index::SharedBlockBudget::in_memory(share * index_files as u64, std::sync::Arc::clone(&memory));
        // Under a policy where the dictionary keeps its share (`Policy::dictionary_borrows`), nothing is lent.
        if let Some(cache) = lender.as_ref().filter(|_| memory.policy().dictionary_borrows()) {
            // Each side sees the other through a `Weak`, so neither keeps the other alive.
            let indexes = std::sync::Arc::downgrade(&budget);
            cache.count_base_indexes(Box::new(move || indexes.upgrade().map_or(0, |budget| budget.used() as usize)));
            let cache: std::sync::Arc<dyn crate::disk_index::Lender> = std::sync::Arc::clone(cache) as _;
            budget.lend_to(std::sync::Arc::downgrade(&cache));
        }
        let mut identities = expected[index_offset..].iter();
        for (i, name) in FILES[1..].iter().enumerate() {
            if !kept(i) { indexes.push(None); continue }
            let index = DiskIndex::<3>::open_in_budget(dir.join(name), shares, &budget, file_floor(share))?;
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
                let index = DiskIndex::<4>::open_in_budget(dir.join(name), shares, &budget, file_floor(share))?;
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
            spill_pool: super::derived_order::SpillPool::empty(),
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
        // First, before the directories and any cache: the I/O headroom a read the limit refuses otherwise falls back
        // to (one slot per thread that can read), shared with the other bases on this budget.
        // Per thread: an index slot (the widest index block read and decoded), a dictionary slot (twice the widest
        // dictionary block) and the decompression context; a compressed block that unpacks past its slot reads under
        // a reservation.
        let readers = crate::disk_index::reading_threads();
        let widest_dictionary = match &self.dictionary {
            DictionaryBackend::Unified(u) => u.widest_block(),
            DictionaryBackend::Lazy { by_term, by_id } => by_term.widest_block().max(by_id.widest_block()),
            DictionaryBackend::Legacy { .. } => 0,
        };
        // The dictionary slot covers a block, what it unpacks to (within twice the widest) and one decode's context.
        let context = super::term_block_codec::decompressor_bytes();
        let classes = [crate::disk_index::READ_SLOT_BYTES, (2 * widest_dictionary).max(3 * super::term_block_codec::PROBE_BYTES) + context];
        let (index, dictionary) = self.directory_bytes();
        let headroom = crate::disk_index::ReadHeadroom::reserve(&self.memory, readers, classes, 0).map_err(|_| io::Error::new(
            io::ErrorKind::OutOfMemory,
            format!("store directories need {} bytes (index {index}, dictionary {dictionary}) beside the I/O headroom ({readers} reading \
                     threads x (index {} + dictionary {}, which holds one zstd context of {context}) bytes), over the memory budget of {} bytes: \
                     open refused", index + dictionary, classes[0], classes[1], self.memory.limit()),
        ))?;
        {
            // The zstd context probe (once per process) runs within this thread's dictionary slot, like any read.
            let _lease = crate::disk_index::SlotLease::take(&headroom, crate::disk_index::SlotClass::Dictionary, super::term_block_codec::probe_hold())
                .map_err(io::Error::other)?;
            super::term_block_codec::check_decompressor()?;
        }
        self.block_budget.0.use_headroom(std::sync::Arc::clone(&headroom));
        match &self.dictionary {
            DictionaryBackend::Unified(u) => u.use_headroom(std::sync::Arc::clone(&headroom)),
            DictionaryBackend::Lazy { by_term, by_id } => { by_term.use_headroom(std::sync::Arc::clone(&headroom)); by_id.use_headroom(std::sync::Arc::clone(&headroom)) }
            DictionaryBackend::Legacy { .. } => {}
        }
        let held = index + dictionary;
        // Check and hold are not one atomic step: two opens racing can both pass. Opens are rare (start, compaction).
        let already = self.memory.used(crate::memory_manager::Pool::Resident);
        if already.saturating_add(held).saturating_add(headroom.bytes()) > self.memory.limit() {
            return Err(io::Error::new(io::ErrorKind::OutOfMemory, format!(
                "store directories need {held} bytes (index {index}, dictionary {dictionary}) beside {already} already \
                 resident and the {} byte I/O headroom, over the memory budget of {} bytes: open refused",
                headroom.bytes(),
                self.memory.limit()
            )));
        }
        self.resident = Some(self.memory.hold_resident(held));
        // After the directories: a base that derives an order reserves its spill buffers.
        let derives = self.indexes.iter().any(Option::is_none) || [Perm::Sop, Perm::Ops].into_iter().any(super::derived_order::derive_by_setting);
        if derives { self.spill_pool = super::derived_order::SpillPool::new(&self.memory)? }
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
    /// The spill minimum this base reserved at open (its derived-order spill pool, `Pool::Operator`), outside what
    /// `free()` offers: the guaranteed working space a spilling sort draws on first. 0 for a base that derives nothing.
    pub fn spill_min_reserved(&self) -> usize { self.spill_pool.bytes() }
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
    /// back every byte its cache was charged. The store's snapshots carry this (`Overlay::join_block_budget`); it
    /// holds only the budget, so it never keeps a dropped base alive, and a view opened through it stays in this
    /// base's budget until it is dropped, even after a compaction has swapped the base.
    /// Bytes the dictionary cache holds (tests).
    #[cfg(test)]
    fn dictionary_cache_bytes(&self) -> usize {
        match &self.dictionary {
            DictionaryBackend::Unified(index) => index.cached_bytes(),
            DictionaryBackend::Lazy { by_term, .. } => by_term.cached_bytes(),
            DictionaryBackend::Legacy { .. } => 0,
        }
    }
    pub(crate) fn block_budget_join(&self) -> crate::store::BlockBudgetJoin {
        let (budget, shares, share) = self.block_budget.clone();
        std::sync::Arc::new(move |path: &Path| DiskIndex::<3>::open_in_budget(path, shares, &budget, file_floor(share)))
    }
}
/// The floor of every file in a base's block budget, base files and views alike: half of one share.
fn file_floor(share: u64) -> u64 { share / 2 }
/// The L2 design's two-level directory threshold: resident directory bytes above limit/8 of the memory budget.
fn exceeds_two_level_threshold(bytes: usize, limit: usize) -> bool { bytes.saturating_mul(8) > limit }
/// The largest statistics file a base reads: limit/8 of its memory budget, and never above `stats_file::MAX_FILE`.
fn stats_cap(limit: usize) -> u64 { ((limit / 8) as u64).min(stats_file::MAX_FILE) }
pub use crate::memory_manager::PersistedStats;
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
    /// A kept order that is served directly: not one `TRIPLELIGHT_DERIVE_ORDERS` has derived.
    fn served(&self, perm: Perm) -> Option<&DiskIndex> { self.kept(perm).filter(|_| !super::derived_order::derive_by_setting(perm)) }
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
    /// The directories' hold, the index files' block budget, the dictionary cache, the derived-order memo, the RDF 1.2
    /// term index's cache and the spill pool: each charged to `memory` by this base alone and given back by its drop.
    /// Named-graph views carry memos of their own and are not counted.
    fn base_memory(&self) -> Option<(usize, usize, usize)> {
        let resident = self.resident.as_ref().map_or(0, crate::memory_manager::Reservation::bytes);
        let dictionary = match &self.dictionary {
            DictionaryBackend::Unified(index) => index.cache_held(),
            DictionaryBackend::Lazy { by_term, .. } => by_term.cache_held(),
            DictionaryBackend::Legacy { .. } => 0,
        };
        let terms = self.triple_terms.as_ref().map_or(0, DiskIndex::cache_used) as usize;
        let cache = self.block_budget.0.used() as usize + dictionary + self.seek_memo.held() + terms;
        Some((resident, cache, self.spill_pool.bytes()))
    }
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
    fn statistics_memory(&self) -> Option<std::sync::Arc<crate::memory_manager::MemoryManager>> { Some(std::sync::Arc::clone(&self.memory)) }
    fn persisted_stats(&self) -> Option<PersistedStats> { DiskSnapshot::persisted_stats(self) }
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
        let Some(index) = self.served(perm) else { return triplelight_core::storage::scan_from_by_scan(self, perm, prefix, from) };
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
        match self.served(perm) {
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
    fn memory(&self) -> &std::sync::Arc<crate::memory_manager::MemoryManager> { &self.memory }
    fn spill_pool(&self) -> &std::sync::Arc<super::derived_order::SpillPool> { &self.spill_pool }
    fn has(&self, perm: Perm) -> bool { self.served(perm).is_some() }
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
    /// A kept order that is served directly: not one `TRIPLELIGHT_DERIVE_ORDERS` has derived.
    fn served(&self, perm: Perm) -> Option<&DiskIndex<4>> { self.kept(perm).filter(|_| !super::derived_order::derive_by_setting(perm)) }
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
    fn memory(&self) -> &std::sync::Arc<crate::memory_manager::MemoryManager> { &self.snap.memory }
    fn spill_pool(&self) -> &std::sync::Arc<super::derived_order::SpillPool> { &self.snap.spill_pool }
    fn has(&self, perm: Perm) -> bool { self.served(perm).is_some() }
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
mod tests;
