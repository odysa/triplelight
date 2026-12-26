//! External construction of compressed snapshots; bounded run buffers, with scratch on disk.
use super::{
    Snapshot,
    disk_index::DiskIndex,
    base_format::{CATALOG_FILE, FILES, QUAD_FILES},
    external_sort::ExternalSort,
    fixed_sort::{FixedSort, FixedStream},
};
use crate::model::{Perm, TermId};
use triplelight_rdf::Triple;
#[cfg(feature = "rdf-12")]
use triplelight_rdf::Term;
use std::{
    fs::{self, File, OpenOptions},
    io::{self, BufRead, BufReader, BufWriter, Read, Seek, SeekFrom, Write},
    path::Path,
};
const MEMORY: usize = 128 * 1024 * 1024;
use super::base_format::MAX_TERM;
/// Row ID and position of a term record that belongs to no row (an RDF 1.2 triple-term part, `Builder::push_parts`).
/// Real row IDs are far smaller (at most `8 << 56` in a sharded build), so these assignments sort after every row.
#[cfg_attr(not(feature = "rdf-12"), allow(dead_code))]
const FREE_ROW: u64 = u64::MAX;
#[cfg_attr(not(feature = "rdf-12"), allow(dead_code))]
const FREE_POS: u8 = 0xff;
const _: () = assert!(MAX_TERM == 16 * 1024 * 1024, "the base limit is oxttl's 16 MiB token limit");
/// Longest record of the term sort: the term text plus its flag and ID bytes.
const TERM_SORT_RECORD_MAX: usize = MAX_TERM + 10;
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicUsize, Ordering};
static BUILD_BUDGET_MB: AtomicUsize = AtomicUsize::new(0);
static FORCE_EXTERNAL: AtomicBool = AtomicBool::new(false);
static KEPT_ORDERS: AtomicU8 = AtomicU8::new(super::base_format::REQUIRED_ORDERS);
#[cfg(test)]
thread_local! { static TEST_ORDERS: std::cell::Cell<Option<u8>> = const { std::cell::Cell::new(None) }; }
/// Tests run in parallel, so a test that needs another order set than the default sets it for its own thread.
#[cfg(test)]
pub(crate) fn keep_orders_on_this_thread(orders: u8) { TEST_ORDERS.with(|c| c.set(Some(orders))) }
fn kept_orders_setting() -> u8 {
    #[cfg(test)]
    if let Some(orders) = TEST_ORDERS.with(|c| c.get()) { return orders }
    KEPT_ORDERS.load(Ordering::Relaxed)
}
/// Which orders this process's new bases (imports and `build-disk`) keep, as bits of `Perm::ALL` positions (task
/// #73). The default, `REQUIRED_ORDERS` (SPO, PSO, POS, OSP), writes an `RDFSNAP6` base; `ALL_ORDERS` writes the
/// six-order `RDFSNAP4`/`RDFSNAP5` layout byte for byte, which older binaries can open. Compaction keeps the order set
/// of the base it replaces instead. The set must contain `REQUIRED_ORDERS`.
pub fn set_kept_orders(orders: u8) -> io::Result<()> {
    use super::base_format::{ALL_ORDERS, REQUIRED_ORDERS};
    if orders & !ALL_ORDERS != 0 || orders & REQUIRED_ORDERS != REQUIRED_ORDERS {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "an order set must keep SPO, PSO, POS and OSP"));
    }
    KEPT_ORDERS.store(orders, Ordering::Relaxed);
    Ok(())
}
/// Sets an advisory strategy budget, not a hard process RSS limit.
pub fn set_build_budget_mb(mb: usize) -> io::Result<()> {
    if mb == 0 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "build budget must be nonzero",
        ));
    }
    BUILD_BUDGET_MB.store(mb, Ordering::Relaxed);
    Ok(())
}
pub fn force_external_build() {
    FORCE_EXTERNAL.store(true, Ordering::Relaxed);
}
fn budget_mb() -> usize {
    let n = BUILD_BUDGET_MB.load(Ordering::Relaxed);
    if n != 0 {
        return n;
    }
    super::disk_index::physical_memory_bytes().map_or(256, |n| usize::try_from(n / 2 / 1_048_576).unwrap_or(256).max(1))
}
/// Whether `adaptive` (in `disk_snapshot`) may build `path` in memory: six orders are kept, the external path is not
/// forced, and three times the input fits the build budget. The decision itself is the caller's; this crate's external
/// writer only reports whether its budget allows the in-memory route.
pub(super) fn in_memory_fits(path: &Path) -> io::Result<bool> {
    let metadata = fs::metadata(path)?;
    // A stream has no size estimate. It also cannot be replayed if an
    // RDF 1.2 term later forces the scratch-backed representation.
    if !metadata.is_file() { return Ok(false) }
    let bytes = metadata.len();
    let budget = (budget_mb() as u128) * 1_048_576;
    // The in-memory path writes all six orders (RDFSNAP3), so any smaller order set takes the external builder.
    let six = kept_orders_setting() == super::base_format::ALL_ORDERS;
    Ok(six && !crate::base_format::values::enabled() && !FORCE_EXTERNAL.load(Ordering::Relaxed) && (bytes as u128) * 3 <= budget)
}
mod coded;
pub use coded::from_dictionary;
mod intern;
mod permutation;
// Test-only failure injection: `checkpoint(n)` fails when the test selected phase `n`. Compiled out in normal builds.
#[cfg(test)]
thread_local! { static FAIL_AT: std::cell::Cell<usize> = const { std::cell::Cell::new(0) }; }
/// Tests: make the build fail at phase `n` on this thread (0: never).
#[cfg(test)]
pub(super) fn fail_at_on_this_thread(n: usize) { FAIL_AT.with(|f| f.set(n)) }
#[cfg(test)]
fn checkpoint(n: usize) -> io::Result<()> {
    if FAIL_AT.with(|f| f.get()) == n { Err(io::Error::other("injected failure")) } else { Ok(()) }
}
#[cfg(not(test))]
#[inline(always)]
fn checkpoint(_n: usize) -> io::Result<()> { Ok(()) }

fn bad(s: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, s)
}

pub(super) struct Builder {
    values: bool,
    file_order: bool,
    terms: ExternalSort,
    triples: u64,
    /// Named-graph rows (task #36), added after every triple: quads (s, p, o, g), then the name of every graph in
    /// the catalog (so empty graphs get an ID too). Row IDs run triples, then quads, then graph names.
    quads: u64,
    graph_names: u64,
    /// The orders `finish` writes (bits of `Perm::ALL` positions), from `KEPT_ORDERS` at construction.
    orders: u8,
    scratch: Vec<u8>,
}
/// One shard of a deduplicating parse: its rows file (three big-endian u32 references per triple), the number of IDs it
/// handed out (dense from 0) and its number of triples.
struct DedupShard {
    rows: std::path::PathBuf,
    locals: u64,
    triples: u64,
    /// Maximum number of most recently assigned local IDs needed to replay any reuse in this shard.
    lookback: u64,
}
struct ParsedShard { terms: ExternalSort, triples: u64, rows: Option<DedupShard> }
/// How to recover triples after the global dictionary merge.
enum Rows<'a> {
    Occurrences,
    Rebuild(&'a dyn Snapshot),
    Shards(Vec<DedupShard>),
    Dictionary(coded::Input<'a>),
}

impl Builder {
    fn new(dir: &Path) -> io::Result<Self> { Self::with_budget(dir, MEMORY) }
    /// A builder that writes only `orders` (bits of `Perm::ALL` positions) instead of the process setting.
    fn keeping(dir: &Path, orders: u8, source: &dyn Snapshot) -> io::Result<Self> {
        let mut b = Self::new(dir)?;
        b.orders = orders;
        b.values |= source.inline_values();
        Ok(b)
    }
    /// An error once this shard holds as many triples as a row ID's low 56 bits can number.
    fn check_shard_room(&self) -> io::Result<()> {
        if self.triples >= (1u64 << 56) { return Err(bad("too many triples in shard")) }
        Ok(())
    }
    /// The ID of this shard's next triple (the shard in the top byte), or an error once the shard is full.
    fn next_shard_row(&self, shard: usize) -> io::Result<u64> {
        self.check_shard_room()?;
        Ok(((shard as u64) << 56) | self.triples)
    }
    /// Reserve the next row of a local-ID parse, returning the new row count.
    fn count_local_row(&mut self) -> io::Result<u64> {
        self.check_shard_room()?;
        self.triples += 1;
        Ok(self.triples)
    }
    fn finish_shard(mut self, workers: usize, rows: Option<DedupShard>) -> io::Result<ParsedShard> {
        self.terms.finish_shard(workers)?;
        Ok(ParsedShard { terms: self.terms, triples: self.triples, rows })
    }
    /// Nest all temporary files under the final sorter. If a worker cannot
    /// clean up under descriptor pressure, its parent retries after all joins.
    fn scratch_dir(&self) -> &Path { self.terms.scratch_dir() }
    /// Fold each finished worker's runs and row metadata into one dictionary merge.
    fn combine(&mut self, results: Vec<io::Result<ParsedShard>>, dedup: bool) -> io::Result<Option<Vec<DedupShard>>> {
        let mut dedup_rows = dedup.then(|| Vec::with_capacity(results.len()));
        for result in results {
            let ParsedShard { terms, triples, rows } = result?;
            self.terms.import_shard(terms)?;
            self.triples = self.triples.checked_add(triples).ok_or_else(|| bad("too many triples"))?;
            match (&mut dedup_rows, rows) {
                (Some(all), Some(rows)) => all.push(rows),
                (None, None) => {}
                _ => return Err(bad("inconsistent parse shards")),
            }
        }
        Ok(dedup_rows)
    }
    fn with_budget(dir: &Path, bytes: usize) -> io::Result<Self> {
        Ok(Self::with_terms(ExternalSort::new(dir, bytes, TERM_SORT_RECORD_MAX)?))
    }
    fn with_terms(terms: ExternalSort) -> Self {
        Self {
            terms,
            triples: 0,
            quads: 0,
            graph_names: 0,
            orders: kept_orders_setting(),
            values: crate::base_format::values::enabled(),
            file_order: false,
            scratch: Vec::new(),
        }
    }
    fn add(&mut self, terms: [String; 3]) -> io::Result<()> {
        self.add_with_id(terms, self.triples)
    }
    fn add_with_id(&mut self, terms: [String; 3], triple_id: u64) -> io::Result<()> {
        if self.quads + self.graph_names != 0 {
            return Err(bad("triples must be added before named-graph rows"));
        }
        self.push_terms(terms, triple_id)?;
        self.triples = self
            .triples
            .checked_add(1)
            .ok_or_else(|| bad("too many triples"))?;
        Ok(())
    }
    /// A triple of named graph `g`, as the terms `[s, p, o, g]`.
    fn add_quad(&mut self, terms: [String; 4]) -> io::Result<()> {
        if self.graph_names != 0 {
            return Err(bad("quads must be added before graph names"));
        }
        self.push_terms(terms, self.triples + self.quads)?;
        self.quads = self.quads.checked_add(1).ok_or_else(|| bad("too many quads"))?;
        Ok(())
    }
    /// A graph of the catalog (each once), whether or not it has triples.
    fn add_graph_name(&mut self, name: String) -> io::Result<()> {
        self.push_terms([name], self.triples + self.quads + self.graph_names)?;
        self.graph_names = self.graph_names.checked_add(1).ok_or_else(|| bad("too many graphs"))?;
        Ok(())
    }
    /// All assignment records share the same text, separator, row and position layout.
    fn push_assignment(&mut self, text: &[u8], row: u64, pos: u8) -> io::Result<u32> {
        self.scratch.clear();
        self.scratch.extend_from_slice(text);
        self.scratch.push(0);
        self.scratch.extend_from_slice(&row.to_be_bytes());
        self.scratch.push(pos);
        self.terms.push_with_hint(&self.scratch)
    }
    fn push_terms<const K: usize>(&mut self, terms: [String; K], row_id: u64) -> io::Result<()> {
        for (pos, term) in terms.into_iter().enumerate() {
            if term.len() > MAX_TERM || term.as_bytes().contains(&0) {
                return Err(bad("invalid or oversized encoded RDF term"));
            }
            #[cfg(feature = "rdf-12")]
            if term.starts_with("<<(") { self.push_parts(&term)? }
            self.push_assignment(term.as_bytes(), row_id, pos as u8)?;
        }
        Ok(())
    }
    /// RDF 1.2 (task #101): every part of triple term `text`, nested ones included, becomes a dictionary term even
    /// if it occurs nowhere else, so `Dictionary::triple_term_parts` resolves on a disk base. Parts are pushed as
    /// row-less records (`FREE_ROW`, `FREE_POS`), which get IDs like any term and are skipped when rows are built.
    #[cfg(feature = "rdf-12")]
    fn push_parts(&mut self, text: &str) -> io::Result<()> {
        let Term::Triple(t) = text.parse::<Term>().map_err(|_| bad("invalid RDF term"))? else { return Ok(()) };
        let t = *t;
        for part in [t.subject.to_string(), t.predicate.to_string(), t.object.to_string()] {
            if part.len() > MAX_TERM { return Err(bad("invalid or oversized encoded RDF term")) }
            if part.starts_with("<<(") { self.push_parts(&part)? }
            self.push_assignment(part.as_bytes(), FREE_ROW, FREE_POS)?;
        }
        Ok(())
    }
    fn finish(self, dir: &Path, rows: Rows<'_>) -> io::Result<()> {
        self.finish_rows(dir, budget_mb().saturating_mul(1_048_576), rows, 1)
    }

    fn finish_rows(mut self, dir: &Path, budget: usize, source: Rows<'_>, workers: usize) -> io::Result<()> {
        let scratch = self.scratch_dir().to_path_buf();
        drop(self.scratch);
        // The last merge is not written out: records stream straight from the runs into the dictionary pass.
        let mut stream = self.terms.finish_stream()?;
        let mapping_budget = MEMORY.min(budget);
        let mut direct = match &source {
            Rows::Occurrences | Rows::Rebuild(_) => None,
            Rows::Shards(shards) => DirectMap::new(shards, mapping_budget),
            Rows::Dictionary(input) => Some(input.translation(budget)?),
        };
        // FixedSort allocates its first run only when the direct table does not fit.
        let mut mapping = FixedSort::<17>::new(&scratch, mapping_budget)?;
        mapping.sort_parallel();
        // Only the unified dictionary is public. Stage its input in the
        // sorter's private directory so errors clean it up without touching
        // files that a caller may have placed in the destination.
        let dictionary = scratch.join(FILES[0]);
        let mut dict = BufWriter::with_capacity(
            256 * 1024,
            OpenOptions::new()
                .read(true)
                .write(true)
                .create_new(true)
                .open(&dictionary)?,
        );
        dict.write_all(b"RDFDIC01")?;
        dict.write_all(&0u64.to_le_bytes())?;
        let mut previous = Vec::new();
        let mut current = TermId(0);
        let mut unique = 0u64;
        // Only a named or RDF 1.2 dataset can contain inline literals outside
        // default-graph OSP. Spill its membership stream under a fixed budget.
        let mut extra = (self.values && (self.graph_names != 0 || cfg!(feature = "rdf-12")))
            .then(|| FixedSort::<8>::new(&scratch, mapping_budget.min(4 << 20))).transpose()?;
        // Only the raw N-Triples parser sees the import order. In particular,
        // a compaction's SPO scan must never masquerade as the original input.
        let inherited = match source {
            Rows::Rebuild(base) if base.iri_source_order(&mut [])?.is_some() => Some(base),
            _ => None,
        };
        let mut origins = (inherited.is_some() || self.file_order && self.values
            && std::env::var_os("TL_VALUE_IDS").is_some_and(|v| v == "source"))
            .then(|| crate::base_format::directory::source::Stage::new(&scratch, matches!(source, Rows::Shards(_))))
            .transpose()?;
        let mut ranks = permutation::ValueRanks::new(mapping_budget);
        let mut runs = super::lazy_dictionary::StagedRuns::new();
        let mut r = Vec::new();
        while stream.next_record_into(&mut r)? {
            if r.len() < 10 || r[r.len() - 10] != 0 {
                return Err(bad("malformed term run"));
            }
            let text = &r[..r.len() - 10];
            if current.0 == 0 || previous != text {
                // The canonical N-Triples prefix determines the tag. Conversion below parses and
                // checks every distinct text against its canonical rendering before publication.
                let kind = super::lazy_dictionary::text_kind(text).ok_or_else(|| bad("invalid RDF term"))?;
                if unique >= (1u64 << 60) {
                    return Err(bad("too many RDF terms"));
                }
                if self.values && kind == crate::model::id_tag::LITERAL
                    && let Some(id) = crate::term_block_codec::canonical_value(text)
                {
                    current = id;
                    ranks.push(id);
                    if let Some(sort) = &mut extra { sort.push(id.0.to_be_bytes())?; }
                } else {
                    current = TermId((kind << 60) | unique);
                    unique += 1;
                    if let Some(stage) = &mut origins {
                        if let Some(base) = inherited { stage.carry(current, text, base)?; }
                        else { stage.record(current, &r[r.len() - 9..])?; }
                    }
                    runs.write(&mut dict, current, text)?;
                }
                previous.clear();
                previous.extend_from_slice(text);
            }
            if let Some(table) = &mut direct {
                table.assign(&r[r.len() - 9..], current)?;
                continue;
            }
            // (row ID, position, term ID): sorted by row ID, then position.
            let mut entry = [0u8; 17];
            entry[..9].copy_from_slice(&r[r.len() - 9..]);
            entry[9..].copy_from_slice(&current.0.to_be_bytes());
            mapping.push(entry)?;
        }
        dict.flush()?;
        dict.seek(SeekFrom::Start(8))?;
        dict.write_all(&unique.to_le_bytes())?;
        dict.flush()?;
        dict.get_ref().sync_all()?;
        drop(dict);
        drop((r, previous));
        // The term runs have been fully consumed; free them before the mapping sort and index builds.
        stream.discard()?;
        checkpoint(1)?;
        let mut assignments = mapping.finish_stream()?;
        let mut layout = permutation::TripleLayout::with_ranks(unique, ranks.finish());
        let raw = scratch.join(".triples.raw");
        let quad_raw = scratch.join(".quads.raw");
        let mut triples = BufWriter::with_capacity(
            1 << 20,
            OpenOptions::new().write(true).create_new(true).open(&raw)?,
        );
        // Created whenever there are named graphs, also when all of them are empty (the quad orders are then built
        // from an empty file).
        let mut quads = if self.quads + self.graph_names > 0 {
            Some(BufWriter::with_capacity(
                256 * 1024,
                OpenOptions::new().write(true).create_new(true).open(&quad_raw)?,
            ))
        } else {
            None
        };
        let mut graph_ids: Vec<u64> = Vec::new();
        let mut previous_id = None;
        let rows = self.triples + self.quads + self.graph_names;
        if let Rows::Dictionary(input) = source {
            let table = direct.ok_or_else(|| bad("missing code translation"))?;
            self.triples = input.write(table, &mut triples, &mut layout)?;
        } else if let Rows::Shards(shards) = source {
            // The deduplicating parse reads N-Triples only; it has no quad or graph-name rows to remap.
            if self.quads + self.graph_names > 0 { return Err(bad("deduplicated build with named graphs")) }
            remap_dedup(&mut assignments, direct, &shards, &mut triples, self.triples, &mut layout)?;
        } else {
        for row in 0..rows {
            let arity = if row < self.triples { 3 } else if row < self.triples + self.quads { 4 } else { 1 };
            let mut current_id = None;
            let mut ids = [[0u8; 8]; 4];
            for pos in 0..arity as u8 {
                let r = match assignments.next() {
                    Some(r) => r?,
                    None => return Err(bad("missing term assignment")),
                };
                if r[8] != pos { return Err(bad("invalid term assignment")); }
                let id = u64::from_be_bytes(r[..8].try_into().unwrap());
                if pos == 0 {
                    if previous_id.is_some_and(|prev| id <= prev) { return Err(bad("unordered term assignment")); }
                    current_id = Some(id);
                } else if current_id != Some(id) { return Err(bad("invalid term assignment")); }
                ids[pos as usize].copy_from_slice(&r[9..17]);
            }
            previous_id = current_id;
            match arity {
                3 => layout.write(&mut triples, std::array::from_fn(|i| u64::from_be_bytes(ids[i])))?,
                // Quad rows are stored graph first: (g, s, p, o).
                4 => {
                    let out = quads.as_mut().expect("quad rows exist");
                    out.write_all(&ids[3])?;
                    for id in &ids[..3] { out.write_all(id)? }
                }
                _ => graph_ids.push(u64::from_be_bytes(ids[0])),
            }
        }
        if let Some(mut q) = quads.take() { q.flush()?; }
        // Only row-less part records (RDF 1.2 triple-term parts, `push_parts`) may follow the rows; they sort last.
        for extra in assignments.by_ref() {
            let extra = extra?;
            let free = cfg!(feature = "rdf-12") && extra[..8] == FREE_ROW.to_be_bytes() && extra[8] == FREE_POS;
            if !free { return Err(bad("extra term assignment")) }
        }
        }
        triples.flush()?;
        drop(triples);
        drop(assignments);
        checkpoint(2)?;
        let (dictionary_identity, rdf12) = runs.publish(&dictionary, dir)?;
        checkpoint(3)?;
        let mut identities = vec![dictionary_identity];
        let orders = self.orders;
        // Experimental opt-in for the default graph only. Order masks,
        // graph-first quad indexes and legacy formats retain their builder.
        let projection = match std::env::var("TL_SHARED_POS").as_deref() {
            Ok("transpose") => Some(false),
            Ok("share") => Some(true),
            _ => None,
        }.filter(|_| !super::disk_index::index_format_of_this_thread());
        let pos = Perm::Pos as usize;
        let kept = |&(slot, _): &(usize, _)| orders & (1 << slot) != 0;
        // POS scatter replaces only a triple sort. Named graph GPOS still
        // needs its own quad job, even when the default graph is empty.
        let jobs: Vec<_> = FILES[1..].iter().copied().zip(Perm::ALL).enumerate()
            .filter(kept)
            .filter(|(slot, _)| *slot != pos || projection.is_none())
            .map(|(_, j)| j)
            .collect();
        // The number of retained permutations bounds useful parallelism.
        // Split the global budget only among workers that can actually run.
        let workers = workers.clamp(1, jobs.len());
        let run_budget = (budget / workers).min(MEMORY);
        for batch in jobs.chunks(workers) {
            let results = std::thread::scope(|scope| {
                let handles: Vec<_> = batch.iter().map(|&(name, perm)| {
                    let raw = &raw; let triples = self.triples;
                    let format = super::disk_index::index_format_of_this_thread();
                    scope.spawn(move || { super::disk_index::set_index_format_of_this_thread(format); layout.build(dir, raw, triples, name, perm, run_budget) })
                }).collect();
                handles.into_iter().map(|h| h.join().unwrap_or_else(|_| Err(io::Error::other("permutation build worker panicked")))).collect::<Vec<_>>()
            });
            // Join all workers before returning any failure, so no background writer survives.
            for result in results { identities.push(result?); }
        }
        if let Some(share) = projection {
            let id = match super::disk_index::transpose_pos(dir, share, budget)? {
                Some(id) => id,
                None => layout.build(dir, &raw, self.triples, "pos", Perm::Pos, run_budget)?,
            };
            let before = (orders & ((1 << pos) - 1)).count_ones() as usize;
            identities.insert(before + 1, id);
        }
        fs::remove_file(raw)?;
        // Named graphs: six graph-first quad orders and the catalog, only when the dataset has named graphs, so a
        // default-only base stays byte-identical to an RDFSNAP4 base.
        let named = self.quads + self.graph_names > 0;
        if named {
            let quad_jobs: Vec<_> = QUAD_FILES.iter().copied().zip(Perm::ALL).enumerate().filter(kept).map(|(_, j)| j).collect();
            for batch in quad_jobs.chunks(workers) {
                let results = std::thread::scope(|scope| {
                    let handles: Vec<_> = batch.iter().map(|&(name, perm)| {
                        let raw = &quad_raw; let quads = self.quads;
                        let format = super::disk_index::index_format_of_this_thread();
                        scope.spawn(move || { super::disk_index::set_index_format_of_this_thread(format); permutation::build_quad(dir, raw, quads, name, perm, run_budget) })
                    }).collect();
                    handles.into_iter().map(|h| h.join().unwrap_or_else(|_| Err(io::Error::other("permutation build worker panicked")))).collect::<Vec<_>>()
                });
                for result in results { identities.push(result?); }
            }
            fs::remove_file(&quad_raw)?;
            identities.push(write_catalog(dir, graph_ids)?);
        }
        // RDFSNAP7: the triple-term parts table is the last identity.
        #[cfg(feature = "rdf-12")]
        if rdf12 { identities.push(write_triple_terms(dir, self.values)?) }
        if self.values {
            if !named && !rdf12 { extra = None; }
            // A rebuild inherits source tokens even when new named graphs
            // require supplemental literal membership. Only a raw load can
            // lack first-use information for terms in quoted triples.
            if (named || rdf12) && inherited.is_none() { origins = None; }
            identities.push(crate::base_format::directory::ValueDirectory::publish(dir, extra, origins)?);
        }
        // Finish and remove all scratch before publishing the manifest.
        drop(self.terms);
        let mut manifest = BufWriter::new(
            OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(dir.join("MANIFEST"))?,
        );
        // RDFSNAP5 (task #36) = RDFSNAP4 plus six quad orders and the graph catalog. RDFSNAP6 (task #73) = either,
        // with only the kept orders, after the order set and the named-graph flag.
        // RDFSNAP7 (task #101): the RDFSNAP6 layout for any order set, for a base holding RDF 1.2 terms. A base without
        // one is written exactly as before.
        if self.values {
            manifest.write_all(b"RDFSNAP8")?;
            manifest.write_all(&[orders, u8::from(named) | (u8::from(rdf12) << 1)])?;
        } else if rdf12 {
            manifest.write_all(b"RDFSNAP7")?;
            manifest.write_all(&[orders, u8::from(named)])?;
        } else if orders == super::base_format::ALL_ORDERS {
            manifest.write_all(if named { b"RDFSNAP5" } else { b"RDFSNAP4" })?;
        } else {
            manifest.write_all(b"RDFSNAP6")?;
            manifest.write_all(&[orders, u8::from(named)])?;
        }
        for identity in identities {
            manifest.write_all(&identity)?;
        }
        manifest.flush()?;
        manifest.get_ref().sync_all()?;
        drop(manifest);
        File::open(dir)?.sync_all()?;
        File::open(
            dir.parent()
                .filter(|p| !p.as_os_str().is_empty())
                .unwrap_or(Path::new(".")),
        )?
        .sync_all()?;
        Ok(())
    }
}
/// Writes the graph catalog: every named graph's ID (ascending, each once) with its triple count from the G+SPO
/// order, empty graphs included. Layout: magic `RDFGRA01`, count, then `(id, triples)` pairs (little-endian), then
/// the SHA-256 of everything before it, which is also the file's identity in the manifest.
fn write_catalog(dir: &Path, mut graph_ids: Vec<u64>) -> io::Result<[u8; 32]> {
    use sha2::{Digest, Sha256};
    let gspo = DiskIndex::<4>::open(dir.join(QUAD_FILES[0]))?;
    graph_ids.sort_unstable();
    let before = graph_ids.len();
    graph_ids.dedup();
    if graph_ids.len() != before || graph_ids.contains(&0) {
        return Err(bad("graph catalog names a graph twice"));
    }
    let mut body = Vec::with_capacity(16 + graph_ids.len() * 16);
    body.extend_from_slice(b"RDFGRA01");
    body.extend_from_slice(&(graph_ids.len() as u64).to_le_bytes());
    let mut total = 0u64;
    for &g in &graph_ids {
        let range = gspo.range(&[TermId(g)])?;
        let n = range.end - range.start;
        total += n;
        body.extend_from_slice(&g.to_le_bytes());
        body.extend_from_slice(&n.to_le_bytes());
    }
    if total != gspo.len() {
        return Err(bad("a quad names a graph outside the catalog"));
    }
    let identity: [u8; 32] = Sha256::digest(&body).into();
    let path = dir.join(CATALOG_FILE);
    let mut out = BufWriter::new(OpenOptions::new().write(true).create_new(true).open(&path)?);
    out.write_all(&body)?;
    out.write_all(&identity)?;
    out.flush()?;
    out.get_ref().sync_all()?;
    Ok(identity)
}
/// Find the next line boundary without buffering an arbitrarily long line.
fn next_line_boundary(path: &Path, offset: u64, size: u64) -> io::Result<u64> {
    if offset == 0 || offset >= size { return Ok(offset.min(size)); }
    let mut file = BufReader::new(File::open(path)?);
    file.seek(SeekFrom::Start(offset - 1))?;
    let mut prev = [0u8; 1]; file.read_exact(&mut prev)?;
    if prev[0] == b'\n' { return Ok(offset); }
    let mut at = offset;
    loop {
        let buf = file.fill_buf()?;
        if buf.is_empty() { return Ok(size); }
        let n = buf.iter().position(|&b| b == b'\n').map_or(buf.len(), |i| i + 1);
        let found = buf[n - 1] == b'\n';
        file.consume(n); at += n as u64;
        if found { return Ok(at); }
    }
}

/// Eight independent parsers create private sorted runs; worker IDs occupy disjoint ranges.
/// The split is only used for N-Triples (Turtle grammar is not line splittable).
pub(super) fn from_nt_parallel(dir: &Path, path: Option<&Path>, workers: usize) -> io::Result<()> {
    from_nt_parallel_with(dir, path, workers, dedup_setting())
}
fn dedup_setting() -> Dedup {
    if std::env::var("TRIPLELIGHT_DEDUP_TERMS").as_deref() == Ok("0") { return Dedup::Off }
    match std::env::var("TRIPLELIGHT_DEDUP_MAP_MB").ok().and_then(|v| v.parse::<usize>().ok()) {
        Some(mb) => Dedup::Map(mb.max(1).saturating_mul(1_048_576)),
        None => Dedup::Auto,
    }
}
/// The deduplicating parse (task #91, `docs/dedup-build-v1`): each shard replaces repeated term texts by shard-local
/// IDs before the term sort. On by default; `TRIPLELIGHT_DEDUP_TERMS=0` turns it off (an escape hatch kept for one
/// release), and `TRIPLELIGHT_DEDUP_MAP_MB=n` sets the map budget per shard, subject to the run-size cap.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum Dedup {
    /// The plain parse: one sort record per term occurrence.
    Off,
    /// Share each worker's budget between the term sorter and the shard-local map.
    Auto,
    /// A fixed map budget per shard, in bytes.
    Map(usize),
}
// A hint is four bytes. Even the shortest term needs its text, a ten-byte
// assignment and a sixteen-byte sort entry, roughly 32 bytes in total.
const DEDUP_MAP_MAX: usize = MEMORY / 8;
// Typical canonical records plus sort entries take about 64 bytes. In auto
// mode stop growing at one slot per such record in a full 128 MiB run.
const AUTO_HINTS: usize = (MEMORY / 64) * size_of::<u32>();
// Two maximum-length merge records, including buffers and the heap entries.
const MIN_SORT: usize = ExternalSort::minimum_merge_bytes(TERM_SORT_RECORD_MAX);

fn parse_budget(share: usize, mode: Dedup) -> (usize, Option<usize>) {
    match mode {
        Dedup::Off => (share.min(MEMORY), None),
        Dedup::Map(bytes) => (share.min(MEMORY), Some(bytes)),
        Dedup::Auto => {
            // Guarantee space for a two-way merge before reserving hints. The
            // sorter can reclaim any excess beyond the largest useful table.
            let sort = share.saturating_sub(DEDUP_MAP_MAX).clamp(MIN_SORT, MEMORY).min(share);
            let hints = (share - sort).min(sort / 8).min(AUTO_HINTS);
            (sort, (hints >= size_of::<u32>()).then_some(hints))
        }
    }
}

/// Parse one shard. The row file belongs to the final
/// sorter's scratch tree even when a worker owns the term runs.
fn read_shard(builder: &mut Builder, scratch: &Path, shard: usize, input: impl BufRead, hints: Option<usize>, bytes: u64) -> io::Result<Option<DedupShard>> {
    if let Some(map_bytes) = hints {
        return intern::parse(scratch, shard, builder, input, map_bytes, bytes).map(Some);
    }
    for t in triplelight_core::ntriples::read_ntriples(input) {
        let t: Triple = t?;
        let id = builder.next_shard_row(shard)?;
        builder.add_with_id([t.subject.to_string(), t.predicate.to_string(), t.object.to_string()], id)?;
    }
    Ok(None)
}
/// Reuse the parser as final sorter, avoiding an extra worker and merge.
fn single_shard(dir: &Path, path: Option<&Path>, dedup: Dedup, budget: usize, workers: usize) -> io::Result<()> {
    fs::create_dir(dir)?;
    // A single parser can spend one hint per 32 bytes of run, even when
    // reserving two maximum-size merge heads up front would exhaust its share.
    let (run, hints) = match dedup {
        Dedup::Auto => {
            let hints = (budget / 9).min(AUTO_HINTS);
            ((budget - hints).min(MEMORY), Some(hints))
        }
        mode => parse_budget(budget, mode),
    };
    let terms = ExternalSort::with_target(dir, run, TERM_SORT_RECORD_MAX)?;
    let mut builder = Builder::with_terms(terms);
    builder.file_order = true;
    let rows = if let Some(path) = path {
        let input = BufReader::with_capacity(256 * 1024, File::open(path)?);
        // Only regular files can reduce the hint table to the source
        // length. A pipe usually reports zero even with data waiting.
        let metadata = input.get_ref().metadata()?;
        let size = if metadata.is_file() { metadata.len() } else { u64::MAX };
        let scratch = builder.scratch_dir().to_path_buf();
        read_shard(&mut builder, &scratch, 0, input, hints, size)?.map(|shard| vec![shard])
    } else { None };
    builder.finish_rows(dir, budget, rows.map_or(Rows::Occurrences, Rows::Shards), workers)
}

pub(super) fn from_nt_parallel_with(dir: &Path, path: Option<&Path>, workers: usize, dedup: Dedup) -> io::Result<()> {
    let Some(path) = path else { return from_nt(dir, None); };
    // A worker's merge must hold at least two maximum-length records and file buffers.
    // The global limit is an advisory allocation target, not an RSS guarantee.
    let budget = budget_mb().saturating_mul(1_048_576);
    let shards = workers.clamp(1, 8).min((budget / MIN_SORT).max(1));
    let metadata = fs::metadata(path)?;
    // A pipe has one cursor. Keep the worker allowance for constructing
    // independent permutations once parsing has finished.
    if shards == 1 || !metadata.is_file() {
        return single_shard(dir, Some(path), dedup, budget, shards);
    }
    let (worker_budget, dedup) = parse_budget(budget / shards, dedup);
    let size = metadata.len();
    let mut boundaries = vec![0u64];
    for i in 1..shards {
        boundaries.push(next_line_boundary(path, (size as u128 * i as u128 / shards as u128) as u64, size)?);
    }
    boundaries.push(size);
    fs::create_dir(dir)?;
    let mut combined = Builder::new(dir)?;
    combined.file_order = true;
    let scratch = combined.scratch_dir();
    let results = std::thread::scope(|scope| {
        let mut handles = Vec::new();
        for (shard, limits) in boundaries.windows(2).enumerate() {
            let (start, end) = (limits[0], limits[1]);
            handles.push(scope.spawn(move || {
                let mut b = Builder::with_budget(scratch, worker_budget)?;
                let mut file = File::open(path)?; file.seek(SeekFrom::Start(start))?;
                let input = BufReader::with_capacity(256 * 1024, file.take(end - start));
                let rows = read_shard(&mut b, scratch, shard, input, dedup, end - start)?;
                b.finish_shard(shards, rows)
            }));
        }
        handles.into_iter().map(|h| h.join().unwrap_or_else(|_| Err(io::Error::other("N-Triples worker panicked")))).collect::<Vec<_>>()
    });
    let rows = combined.combine(results, dedup.is_some())?;
    combined.finish_rows(dir, budget, rows.map_or(Rows::Occurrences, Rows::Shards), workers)
}

/// RDF 1.2 (task #101): the `triple_terms` table of a just-written dictionary, one row `(term, s, p, o)` per triple
/// term in ID order, so `Dictionary::triple_term_parts` is one block read. Every part is a dictionary term
/// (`Builder::push_parts`). Kind-4 IDs ascend with the dictionary's ID order, so rows come out sorted.
#[cfg(feature = "rdf-12")]
fn write_triple_terms(dir: &Path, values: bool) -> io::Result<[u8; 32]> {
    use super::lazy_dictionary::{LazyIndex, Order, UNIFIED_FILE};
    let dictionary = LazyIndex::open(&dir.join(UNIFIED_FILE), Order::Unified)?;
    let id_of = |term: Term| -> io::Result<TermId> {
        if values && let Some(id) = triplelight_core::value_id::try_encode_canonical(&term) {
            return Ok(id);
        }
        dictionary.find_term(term.to_string().as_bytes())?.map(|v| v.0).ok_or_else(|| bad("triple-term part missing from the dictionary"))
    };
    let mut rows: Vec<[TermId; 4]> = Vec::new();
    dictionary.for_each_of_kind(crate::model::id_tag::TRIPLE_TERM, &mut |id, term| {
        let Term::Triple(t) = term else { return Err(bad("kind 4 entry is not a triple term")) };
        let t = (**t).clone();
        rows.push([id, id_of(t.subject.into())?, id_of(t.predicate.into())?, id_of(t.object)?]);
        Ok(())
    })?;
    let path = dir.join(super::base_format::TRIPLE_TERMS_FILE);
    let mut out = BufWriter::new(OpenOptions::new().write(true).create_new(true).open(&path)?);
    super::disk_index::write_index::<4>(&mut out, rows.into_iter())?;
    out.flush()?;
    out.get_ref().sync_all()?;
    drop(out);
    let index = super::disk_index::DiskIndex::<4>::open(&path)?;
    index.validate()?;
    Ok(index.identity())
}
/// Shard-local IDs are dense by construction. When all ID translations fit within the
/// mapping sort's existing budget, scatter directly by local ID instead of sorting.
/// Zero cannot be a dictionary ID, so it identifies missing and duplicate assignments.
struct DirectMap(Vec<Vec<u64>>);
impl DirectMap {
    fn new(shards: &[DedupShard], budget: usize) -> Option<Self> {
        let total = shards.iter().try_fold(0u64, |n, s| n.checked_add(s.locals))?;
        if total > (budget / size_of::<u64>()) as u64 { return None }
        let mut tables = Vec::with_capacity(shards.len());
        for shard in shards {
            let len = usize::try_from(shard.locals).ok()?;
            let mut table = Vec::new();
            table.try_reserve_exact(len).ok()?;
            table.resize(len, 0);
            tables.push(table);
        }
        Some(Self(tables))
    }
    fn assign(&mut self, suffix: &[u8], term: TermId) -> io::Result<()> {
        let id = u64::from_be_bytes(suffix[..8].try_into().unwrap());
        if cfg!(feature = "rdf-12") && id == FREE_ROW && suffix[8] == FREE_POS { return Ok(()) }
        if suffix[8] != 0 { return Err(bad("invalid term assignment")) }
        let local = usize::try_from(id & ((1 << 56) - 1)).map_err(|_| bad("dedup local ID overflow"))?;
        let slot = self.0.get_mut((id >> 56) as usize).and_then(|table| table.get_mut(local))
            .ok_or_else(|| bad("invalid term assignment"))?;
        if *slot != 0 { return Err(bad("duplicate term assignment")) }
        *slot = term.0;
        Ok(())
    }
}
/// A zero reference introduces the next dense ID. Nonzero distances refer
/// only to an earlier ID in the same run, regardless of the absolute ID width.
fn decode_local(next: &mut u64, distance: u32) -> io::Result<u64> {
    let local = next.checked_sub(u64::from(distance)).ok_or_else(|| bad("dedup reference precedes first ID"))?;
    *next = next.checked_add(u64::from(distance == 0)).ok_or_else(|| bad("dedup local ID overflow"))?;
    Ok(local)
}

/// Read a shard in original row order, translating each field before the next.
fn remap_rows(
    sh: &DedupShard,
    out: &mut impl Write,
    layout: &mut permutation::TripleLayout,
    mut translate: impl FnMut(u64, usize) -> io::Result<u64>,
) -> io::Result<()> {
    let mut input = BufReader::with_capacity(1 << 20, File::open(&sh.rows)?);
    let mut row = [[0u8; 4]; 3];
    let mut next = 0;
    for _ in 0..sh.triples {
        input.read_exact(row.as_flattened_mut())?;
        let mut ids = [0; 3];
        for (field, id) in row.into_iter().zip(&mut ids) {
            let distance = u32::from_be_bytes(field);
            let local = decode_local(&mut next, distance)?;
            if local >= sh.locals || u64::from(distance) > sh.lookback {
                return Err(bad("dedup row references an unknown local ID"));
            }
            *id = translate(local, distance as usize)?;
        }
        layout.write(out, ids)?;
    }
    if next != sh.locals { return Err(bad("dedup assignments do not cover every local ID")) }
    if !input.fill_buf()?.is_empty() { return Err(bad("extra dedup row data")) }
    drop(input);
    fs::remove_file(&sh.rows)
}

/// The parse assigns dense IDs at first use. Consume their sorted translations
/// in that same order, retaining only the longest observed backwards reference.
/// The window is bounded by one pending sort run even if the shard has billions of IDs.
fn remap_sorted(
    shard: usize,
    sh: &DedupShard,
    assignments: &mut FixedStream<17>,
    out: &mut impl Write,
    layout: &mut permutation::TripleLayout,
) -> io::Result<()> {
    if sh.lookback > sh.locals { return Err(bad("invalid dedup lookback")) }
    let window = usize::try_from(sh.lookback).map_err(|_| bad("dedup lookback overflow"))?;
    let mut recent = std::collections::VecDeque::new();
    recent.try_reserve_exact(window).map_err(io::Error::other)?;
    remap_rows(sh, out, layout, |local, distance| {
        if distance != 0 {
            let index = recent.len().checked_sub(distance).ok_or_else(|| bad("dedup row outside translation window"))?;
            return Ok(recent[index]);
        }
        let record = assignments.next().ok_or_else(|| bad("missing term assignment"))??;
        let id = u64::from_be_bytes(record[..8].try_into().unwrap());
        if id != (((shard as u64) << 56) | local) || record[8] != 0 {
            return Err(bad("unordered term assignment"));
        }
        let term = u64::from_be_bytes(record[9..].try_into().unwrap());
        if term == 0 { return Err(bad("missing term assignment")) }
        if window != 0 {
            if recent.len() == window { recent.pop_front(); }
            recent.push_back(term);
        }
        Ok(term)
    })
}

/// Write `.triples.raw` one shard at a time. Use the direct translations if they fit,
/// otherwise consume the external mapping sort as a bounded stream.
fn remap_dedup(assignments: &mut FixedStream<17>, direct: Option<DirectMap>, shards: &[DedupShard], out: &mut impl Write, triples: u64, layout: &mut permutation::TripleLayout) -> io::Result<()> {
    let mut total = 0u64;
    for (shard, sh) in shards.iter().enumerate() {
        if let Some(DirectMap(tables)) = &direct {
            let ids = tables.get(shard).ok_or_else(|| bad("missing dedup shard"))?;
            if ids.len() as u64 != sh.locals || ids.contains(&0) { return Err(bad("dedup assignments do not cover every local ID")) }
            remap_rows(sh, out, layout, |local, _| {
                let local = usize::try_from(local).map_err(|_| bad("dedup local ID overflow"))?;
                ids.get(local).copied().ok_or_else(|| bad("dedup row references an unknown local ID"))
            })?;
        } else {
            remap_sorted(shard, sh, assignments, out, layout)?;
        }
        total += sh.triples;
    }
    if direct.is_none() {
        // Only row-less RDF 1.2 parts may follow the assigned local IDs.
        for extra in assignments {
            let r = extra?;
            if !(cfg!(feature = "rdf-12") && r[..8] == FREE_ROW.to_be_bytes() && r[8] == FREE_POS) {
                return Err(bad("extra term assignment"));
            }
        }
    }
    if total != triples { return Err(bad("dedup triple count mismatch")); }
    Ok(())
}

pub(super) fn from_nt(dir: &Path, path: Option<&Path>) -> io::Result<()> {
    single_shard(dir, path, Dedup::Off, budget_mb().saturating_mul(1_048_576), 1)
}

/// A base of the default graph and every named graph of `source` (task #36): `RDFSNAP5` if it has named graphs,
/// otherwise exactly `from_snapshot` of its default graph.
pub(super) fn from_dataset(dir: &Path, source: &dyn triplelight_core::storage::DatasetView) -> io::Result<()> {
    from_dataset_keeping(dir, source, kept_orders_setting())
}
/// `from_dataset` writing the orders `orders` (bits of `Perm::ALL` positions) instead of the process setting.
pub(super) fn from_dataset_keeping(dir: &Path, source: &dyn triplelight_core::storage::DatasetView, orders: u8) -> io::Result<()> {
    let names = source.graph_names()?;
    if names.is_empty() { return from_snapshot_keeping(dir, source.default_graph(), orders) }
    fs::create_dir(dir)?;
    let mut builder = Builder::keeping(dir, orders, source.default_graph())?;
    let text = |view: &dyn Snapshot, id: TermId| -> io::Result<String> {
        let mut out = String::new();
        view.with_term(id, &mut |v| out = v.to_string())?;
        Ok(out)
    };
    let default = source.default_graph();
    for batch in default.scan(Perm::Spo, &[]) {
        let batch = batch?;
        for i in 0..batch.len() {
            builder.add([text(default, batch.cols[0][i])?, text(default, batch.cols[1][i])?, text(default, batch.cols[2][i])?])?;
        }
    }
    for &g in &names {
        let view = source.graph(g)?.ok_or_else(|| bad("graph listed but absent"))?;
        let name = text(default, g)?;
        for batch in view.scan(Perm::Spo, &[]) {
            let batch = batch?;
            for i in 0..batch.len() {
                builder.add_quad([text(view, batch.cols[0][i])?, text(view, batch.cols[1][i])?, text(view, batch.cols[2][i])?, name.clone()])?;
            }
        }
    }
    for &g in &names { builder.add_graph_name(text(default, g)?)?; }
    builder.finish(dir, Rows::Rebuild(default))
}
pub(super) fn from_snapshot(dir: &Path, source: &dyn Snapshot) -> io::Result<()> {
    from_snapshot_keeping(dir, source, kept_orders_setting())
}
pub(super) fn from_snapshot_keeping(dir: &Path, source: &dyn Snapshot, orders: u8) -> io::Result<()> {
    fs::create_dir(dir)?;
    let mut builder = Builder::keeping(dir, orders, source)?;
    for batch in source.scan(Perm::Spo, &[]) {
        let batch = batch?;
        if batch.cols.iter().any(|c| c.len() != batch.len()) {
            return Err(bad("inconsistent source batch"));
        }
        #[allow(clippy::needless_range_loop)] // columnar batch: index all three columns by row
        for i in 0..batch.len() {
            let mut terms = [String::new(), String::new(), String::new()];
            for (c, term) in terms.iter_mut().enumerate() {
                source.with_term(batch.cols[c][i], &mut |v| *term = v.to_string())?;
            }
            builder.add(terms)?;
        }
    }
    builder.finish(dir, Rows::Rebuild(source))
}


/// Unit tests of the builder's internals; tests that read a built base back are in `external_build_tests`.
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn builder_preserves_unowned_files_on_success_and_failure() {
        let root = std::env::temp_dir().join(format!("rdf-build-owner-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let marker = b"unrelated data";
        for name in ["success", "dictionary.unified", "spo", "MANIFEST"] {
            let dir = root.join(name);
            fs::create_dir(&dir).unwrap();
            let mut builder = Builder::new(&dir).unwrap();
            builder.add(["<urn:s>".into(), "<urn:p>".into(), "<urn:o>".into()]).unwrap();
            // Simulate another writer creating files once the builder has
            // acquired its private scratch directory.
            fs::write(dir.join(FILES[0]), marker).unwrap();
            if name != "success" { fs::write(dir.join(name), marker).unwrap() }
            let result = builder.finish(&dir, Rows::Occurrences);
            if name == "success" {
                result.unwrap();
                assert!(dir.join("MANIFEST").exists());
            } else {
                assert_eq!(result.unwrap_err().kind(), io::ErrorKind::AlreadyExists);
                assert_eq!(fs::read(dir.join(name)).unwrap(), marker);
                if name != "MANIFEST" { assert!(!dir.join("MANIFEST").exists()) }
            }
            assert_eq!(fs::read(dir.join(FILES[0])).unwrap(), marker);
            assert!(fs::read_dir(&dir).unwrap().all(|e| !e.unwrap().file_name().to_string_lossy().starts_with('.')));
            assert_eq!(from_nt(&dir, None).unwrap_err().kind(), io::ErrorKind::AlreadyExists);
            assert_eq!(fs::read(dir.join(FILES[0])).unwrap(), marker);
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn one_mib_shard_spills_assignments_and_oversized_runs_without_changing_the_store() {
        let root = std::env::temp_dir().join(format!("rdf-one-shard-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let path = root.join("data.nt");
        let mut data = String::new();
        // 140,001 distinct terms exceed a 1 MiB direct translation table.
        for i in 0..70_000 {
            data.push_str(&format!("<urn:s{i}> <urn:p> <urn:o{i}> .\n"));
        }
        data.push_str(&format!("<urn:s0> <urn:p> \"{}\" .\n", "x".repeat(1 << 20)));
        data.push_str("<urn:s0> <urn:p> <urn:o0> .\n");
        #[cfg(feature = "rdf-12")]
        data.push_str("<urn:s0> <urn:p> <<( _:x <urn:inside> \"hi\"@en--ltr )>> .\n");
        fs::write(&path, &data).unwrap();
        let reference = root.join("reference");
        single_shard(&reference, Some(&path), Dedup::Off, MEMORY, 1).unwrap();
        for (name, mode) in [("plain", Dedup::Off), ("auto", Dedup::Auto), ("tiny", Dedup::Map(4))] {
            let dir = root.join(name);
            single_shard(&dir, Some(&path), mode, 1 << 20, 1).unwrap();
            for entry in fs::read_dir(&reference).unwrap() {
                let file = entry.unwrap().file_name();
                let expected = fs::read(reference.join(&file)).unwrap();
                assert!(fs::read(dir.join(&file)).unwrap() == expected, "{name}: {file:?}");
            }
            crate::storage::DiskSnapshot::open(&dir).unwrap().verify().unwrap();
        }
        data.push_str("bad triple\n");
        fs::write(&path, data).unwrap();
        let out = root.join("broken");
        assert!(single_shard(&out, Some(&path), Dedup::Auto, 1 << 20, 1).is_err());
        assert_eq!(fs::read_dir(out).unwrap().count(), 0);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn shard_budgets_preserve_the_merge_minimum_and_bound_hint_space() {
        assert_eq!(parse_budget(MIN_SORT, Dedup::Auto), (MIN_SORT, None));
        assert_eq!(parse_budget(MIN_SORT + 3, Dedup::Auto), (MIN_SORT, None));
        assert_eq!(parse_budget(MIN_SORT + 4, Dedup::Auto), (MIN_SORT, Some(4)));
        assert_eq!(parse_budget(MEMORY, Dedup::Off), (MEMORY, None));
        assert_eq!(parse_budget(MEMORY, Dedup::Map(1)), (MEMORY, Some(1)));
        assert_eq!(parse_budget(usize::MAX, Dedup::Auto), (MEMORY, Some(AUTO_HINTS)));
        for share in [MEMORY / 3, MEMORY / 2, MEMORY, usize::MAX] {
            let (run, hints) = parse_budget(share, Dedup::Auto);
            let hints = hints.unwrap();
            assert!((MIN_SORT..=MEMORY).contains(&run));
            assert!((4..=DEDUP_MAP_MAX).contains(&hints));
            assert!(run + hints <= share);
        }
        let dir = std::env::temp_dir();
        let err = Builder::with_budget(&dir, MIN_SORT - 1).err().unwrap();
        assert!(err.to_string().contains("sort budget too small"));
        Builder::with_budget(&dir, MIN_SORT).unwrap();
    }

    #[test]
    fn direct_translations_match_the_mapping_sort_and_check_coverage() {
        let root = std::env::temp_dir().join(format!("rdf-direct-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let shards = [
            DedupShard { rows: root.join("empty"), locals: 0, triples: 0, lookback: 0 },
            DedupShard { rows: root.join("rows"), locals: 2, triples: 1, lookback: 2 },
        ];
        let mut layout = permutation::TripleLayout::for_terms(2);
        let mut direct = DirectMap::new(&shards, 16).unwrap();
        assert!(DirectMap::new(&shards, 15).is_none());
        let mut sorted = FixedSort::new(&root, 1 << 20).unwrap();
        for local in [1u64, 0] {
            let mut record = [0; 17];
            record[..8].copy_from_slice(&((1 << 56) | local).to_be_bytes());
            let term = TermId((1 << 60) | (1 - local));
            record[9..].copy_from_slice(&term.0.to_be_bytes());
            direct.assign(&record[..9], term).unwrap();
            assert!(direct.assign(&record[..9], term).is_err());
            sorted.push(record).unwrap();
        }
        #[cfg(feature = "rdf-12")]
        {
            let mut free = [0; 17];
            free[..8].copy_from_slice(&FREE_ROW.to_be_bytes());
            free[8] = FREE_POS;
            sorted.push(free).unwrap();
        }
        let mut sorted = sorted.finish_stream().unwrap();
        let mut build = |direct| {
            fs::write(&shards[0].rows, []).unwrap();
            fs::write(&shards[1].rows, [0u32, 0, 2].map(u32::to_be_bytes).as_flattened()).unwrap();
            let mut raw = Vec::new();
            remap_dedup(&mut sorted, direct, &shards, &mut raw, 1, &mut layout).map(|_| raw)
        };
        assert!(build(DirectMap::new(&shards, 16)).is_err());
        assert_eq!(build(Some(direct)).unwrap(), build(None).unwrap());
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn three_translation_slots_replay_multiple_spilled_assignment_runs() {
        let root = std::env::temp_dir().join(format!("rdf-rolling-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let triples = 15_000;
        let locals = 2 * triples + 1;
        let sh = DedupShard { rows: root.join("rows"), locals, triples, lookback: 3 };
        let mut layout = permutation::TripleLayout::for_terms(locals);
        let global = |local| (1u64 << 60) | (locals - local - 1);
        let mut sorted = FixedSort::<17>::new(&root, 192 << 10).unwrap();
        for local in (0..locals).rev() {
            let mut record = [0; 17];
            record[..8].copy_from_slice(&local.to_be_bytes());
            record[9..].copy_from_slice(&global(local).to_be_bytes());
            sorted.push(record).unwrap();
        }
        let mut rows = Vec::new();
        let mut expected = Vec::new();
        for i in 0..triples {
            // A new ID first, then the oldest retained ID, then another new ID.
            let ids = if i == 0 { [0, 1, 2] } else { [2*i + 1, 2*i - 1, 2*i + 2] };
            let distances = if i == 0 { [0, 0, 0] } else { [0, 3, 0] };
            rows.extend_from_slice(distances.map(u32::to_be_bytes).as_flattened());
            layout.write(&mut expected, ids.map(global)).unwrap();
        }
        fs::write(&sh.rows, rows).unwrap();
        let mut actual = Vec::new();
        remap_dedup(&mut sorted.finish_stream().unwrap(), None, &[sh], &mut actual, triples, &mut layout).unwrap();
        assert_eq!(actual, expected);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        fs::remove_dir(root).unwrap();
    }

    #[test]
    fn local_references_cross_the_u32_boundary_without_wrapping() {
        let mut next = u64::from(u32::MAX);
        assert_eq!(decode_local(&mut next, 0).unwrap(), u64::from(u32::MAX));
        assert_eq!(decode_local(&mut next, 0).unwrap(), 1 << 32);
        assert_eq!(decode_local(&mut next, 2).unwrap(), u64::from(u32::MAX));
        assert_eq!(decode_local(&mut next, 1).unwrap(), 1 << 32);
        let mut empty = 0;
        assert!(decode_local(&mut empty, 1).is_err());
        let mut exhausted = u64::MAX;
        assert!(decode_local(&mut exhausted, 0).is_err());
    }

    #[test]
    fn row_count_must_match_scratch_length() {
        let root = std::env::temp_dir().join(format!("rdf-rows-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let sh = DedupShard {
            rows: root.join("rows"),
            locals: 3,
            triples: 1,
            lookback: 0,
        };
        for n in [11, 13] {
            fs::write(&sh.rows, vec![0; n]).unwrap();
            let result = remap_rows(&sh, &mut Vec::new(), &mut permutation::TripleLayout::for_terms(3), |local, _| Ok((1 << 60) | local));
            assert!(result.is_err());
        }
        fs::remove_file(sh.rows).unwrap();
        fs::remove_dir(root).unwrap();
    }

    #[test]
    fn a_zero_translation_window_accepts_only_first_uses() {
        let root = std::env::temp_dir().join(format!("rdf-first-use-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let replay = |row: [u32; 3], records: &[u64], lookback| {
            let sh = DedupShard { rows: root.join("rows"), locals: 3, triples: 1, lookback };
            fs::write(&sh.rows, row.map(u32::to_be_bytes).as_flattened()).unwrap();
            let mut sorted = FixedSort::<17>::new(&root, 192 << 10).unwrap();
            for &id in records {
                let mut record = [0; 17];
                record[..8].copy_from_slice(&id.to_be_bytes());
                record[9..].copy_from_slice(&((1 << 60) | id).to_be_bytes());
                sorted.push(record).unwrap();
            }
            let mut layout = permutation::TripleLayout::for_terms(3);
            remap_dedup(&mut sorted.finish_stream().unwrap(), None, &[sh], &mut Vec::new(), 1, &mut layout)
        };
        let row = [0, 0, 0];
        let records = [0, 1, 2];
        replay(row, &records, 0).unwrap();
        for invalid in [[0, 1, 0], [0, 2, 1], [0, 0, u32::MAX]] {
            assert!(replay(invalid, &records, 0).is_err());
        }
        assert!(replay([0, 0, 2], &records, 1).is_err());
        assert!(replay(row, &records, u64::MAX).is_err());
        assert!(replay(row, &[0, 1], 0).is_err());
        assert!(replay(row, &[0, 0, 2], 0).is_err());
        assert!(replay(row, &[0, 1, 2, 3], 0).is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn recognized_tag_does_not_admit_malformed_term_text() {
        let root = std::env::temp_dir().join(format!("rdf-invalid-term-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        for (n, text) in ["<broken", "\"unterminated", "_:", "\"noncanonical\"@EN"].into_iter().enumerate() {
            let dir = root.join(n.to_string());
            fs::create_dir(&dir).unwrap();
            let mut builder = Builder::new(&dir).unwrap();
            builder.add(["<urn:s>".into(), "<urn:p>".into(), text.into()]).unwrap();
            assert_eq!(builder.finish(&dir, Rows::Occurrences).unwrap_err().kind(), io::ErrorKind::InvalidData, "{text}");
            assert!(!dir.join("MANIFEST").exists());
        }
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn parallel_index_failure_does_not_publish_manifest() {
        let root = std::env::temp_dir().join(format!("rdf-index-failure-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root); fs::create_dir(&root).unwrap();
        let mut builder = Builder::new(&root).unwrap();
        builder.add(["<urn:s>".into(), "<urn:p>".into(), "<urn:o>".into()]).unwrap();
        fs::write(root.join("spo"), b"collision").unwrap();
        assert!(builder.finish_rows(&root, MEMORY, Rows::Occurrences, 3).is_err());
        assert!(!root.join("MANIFEST").exists());
        assert_eq!(fs::read(root.join("spo")).unwrap(), b"collision");
        assert!(!fs::read_dir(&root).unwrap().any(|entry| entry.unwrap().file_name().to_string_lossy().starts_with('.')));
        fs::remove_dir_all(root).unwrap();
    }
}
