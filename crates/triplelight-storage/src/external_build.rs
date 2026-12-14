//! External construction of compressed snapshots; bounded run buffers, with scratch on disk.
use super::{
    Snapshot,
    disk_index::DiskIndex,
    base_format::{CATALOG_FILE, FILES, QUAD_FILES},
    external_sort::ExternalSort,
    fixed_sort::{FixedSort, read_fixed},
};
use crate::model::{Perm, TermId};
use triplelight_rdf::{Term, Triple};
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
/// Kind tag of a canonical term text (the bytes a shard wrote after parsing and re-serializing the term), and whether
/// it is an RDF 1.2 term (a triple term or a directional literal). One byte test per term instead of a full parse:
/// `<<` opens a triple term, `<` an IRI, `_:` a blank node and `"` a literal; a directional literal ends in
/// `"@language--direction`.
fn classify_term_bytes(text: &[u8]) -> io::Result<(u64, bool)> {
    use crate::model::id_tag;
    match text {
        [b'<', b'<', ..] => {
            #[cfg(feature = "rdf-12")]
            return Ok((id_tag::TRIPLE_TERM, true));
            #[cfg(not(feature = "rdf-12"))]
            return Err(bad("invalid RDF term"));
        }
        [b'<', ..] => Ok((id_tag::IRI, false)),
        [b'_', b':', ..] => Ok((id_tag::BLANK_NODE, false)),
        [b'"', ..] => {
            let directional = text.iter().rposition(|&b| b == b'"').is_some_and(|q| {
                let tail = &text[q + 1..];
                tail.first() == Some(&b'@') && tail.windows(2).any(|w| w == b"--")
            });
            Ok((id_tag::LITERAL, directional))
        }
        _ => Err(bad("invalid RDF term")),
    }
}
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
/// Memory the parallel parse uses outside its shards' sorters and maps, held back from the build budget.
const PARSE_OVERHEAD: usize = 96 * 1_048_576;
/// The least the parallel parse holds back from the build budget for memory the budget cannot see: kernel memory the
/// cgroup charges to the process (slab, page tables), file pages in writeback that reclaim cannot drop, and allocator
/// slack on top of what the shards report. The per-shard allowance below scales with the shard count, but none of
/// these does. Measured on BSBM-100 at a 1 GiB cap (#176 F1/F2, #237 run 1), 4 shards: the allowance was 48 MiB, the
/// parse's own anon beyond the shards' share about 29 MiB, and at the F2 kill the cgroup held anon 989 MiB, 19.8 MiB in
/// writeback and 15.6 MiB kernel memory (the cap), so about 35 MiB more than anon had to be covered. 128 MiB is that
/// 35 MiB plus the 29 MiB used, doubled. `TRIPLELIGHT_PARSE_RESERVE_MB=n` overrides it (0: only the per-shard
/// allowance); an unparsable value is an error, so a typo cannot quietly turn a measured arm into the stock build. The
/// held-back total is still at most a quarter of the budget (`parse_overhead`), so a budget under 512 MiB gets less than
/// the floor: at 256 MiB it is 64 MiB, less than the margin measured above.
const PARSE_RESERVE_FLOOR: usize = 128 * 1_048_576;
fn parse_reserve_floor() -> io::Result<usize> {
    parse_reserve_bytes(std::env::var("TRIPLELIGHT_PARSE_RESERVE_MB").ok().as_deref())
}
/// The reserve floor for a `TRIPLELIGHT_PARSE_RESERVE_MB` value (`None`: unset): a number of MiB, or an error for
/// anything else, including a count of MiB too large for a byte count.
pub(super) fn parse_reserve_bytes(value: Option<&str>) -> io::Result<usize> {
    let Some(v) = value else { return Ok(PARSE_RESERVE_FLOOR) };
    v.parse::<usize>()
        .ok()
        .and_then(|mb| mb.checked_mul(1_048_576))
        .ok_or_else(|| bad("TRIPLELIGHT_PARSE_RESERVE_MB is not a number of MiB"))
}
/// What the parallel parse holds back from `budget` for `shards` shards: the per-shard allowance or `floor`, whichever
/// is larger, and at most a quarter of the budget.
pub(super) fn parse_overhead(budget: usize, shards: usize, floor: usize) -> usize {
    (PARSE_OVERHEAD / PARSE_SHARDS_DEFAULT * shards).max(floor).min(budget / 4)
}
/// The term sorter budget of the sequential parse (`from_nt`, one shard): its usual `MEMORY`, less whatever of it would
/// eat into the reserve the parallel parse holds back for one shard (`parse_overhead`), and never under `minimum`, the
/// least a sorter can merge with. Only budgets under about 171 MiB lower it, since the reserve is at most a quarter.
pub(super) fn sequential_sort_budget(budget: usize, floor: usize, minimum: usize) -> usize {
    MEMORY.min(budget - parse_overhead(budget, 1, floor)).max(minimum)
}
/// The least a term sorter's merge can work with: two maximum-length records and their file buffers.
const PARSE_SORT_MINIMUM: usize = 2 * (TERM_SORT_RECORD_MAX + 8192 + 128);
/// The default most shards a parse uses. `TRIPLELIGHT_PARSE_SHARDS_MAX=n` raises or lowers it (at least 1).
const PARSE_SHARDS_DEFAULT: usize = 8;
fn parse_shards_max() -> usize {
    std::env::var("TRIPLELIGHT_PARSE_SHARDS_MAX").ok().and_then(|v| v.parse::<usize>().ok()).map_or(PARSE_SHARDS_DEFAULT, |n| n.max(1))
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
    let bytes = fs::metadata(path)?.len();
    let budget = (budget_mb() as u128) * 1_048_576;
    // The in-memory path writes all six orders (RDFSNAP3), so any smaller order set takes the external builder.
    let six = kept_orders_setting() == super::base_format::ALL_ORDERS;
    Ok(six && !FORCE_EXTERNAL.load(Ordering::Relaxed) && (bytes as u128) * 3 <= budget)
}
fn build_permutation(dir: &Path, raw: &Path, triples: u64, name: &str, perm: Perm, run_budget: usize) -> io::Result<[u8; 32]> {
    // Triple rows are (s, p, o); the key is the order's permutation of them.
    let order = perm.order();
    build_index::<3, 24, _>(dir, raw, triples, name, Some(perm), run_budget, &|row: &[u8], key: &mut [u8; 24]| {
        for (k, i) in order.into_iter().enumerate() { key[k * 8..k * 8 + 8].copy_from_slice(&row[i * 8..i * 8 + 8]) }
    })
}
/// One graph-first quad order (task #36): raw rows are (g, s, p, o) and the key is g followed by the triple order.
fn build_quad_permutation(dir: &Path, raw: &Path, quads: u64, name: &str, perm: Perm, run_budget: usize) -> io::Result<[u8; 32]> {
    let order = perm.order();
    build_index::<4, 32, _>(dir, raw, quads, name, None, run_budget, &|row: &[u8], key: &mut [u8; 32]| {
        key[..8].copy_from_slice(&row[..8]);
        for (k, i) in order.into_iter().enumerate() { key[8 + k * 8..16 + k * 8].copy_from_slice(&row[8 + i * 8..16 + i * 8]) }
    })
}
/// Sorts `count` raw rows of `N` big-endian IDs (`W` = `8 * N` bytes) by `key_of`, drops duplicates and writes them
/// as index `name` (of triple order `order`, which picks the generation-7 block layouts).
/// Generic over the key function (task #176), so the per-row key copy inlines instead of an indirect call per row.
fn build_index<const N: usize, const W: usize, K>(dir: &Path, raw: &Path, count: u64, name: &str, order: Option<Perm>, run_budget: usize, key_of: &K) -> io::Result<[u8; 32]>
where
    super::disk_index::Width<N>: super::disk_index::SupportedWidth<N>,
    K: Fn(&[u8], &mut [u8; W]) + Sync + ?Sized,
{
    const { assert!(W == 8 * N) };
    let mut sorter = FixedSort::<W>::new(dir, run_budget)?;
    let mut input = BufReader::new(File::open(raw)?);
    let mut row = [0u8; W];
    let mut key = [0u8; W];
    for _ in 0..count {
        input.read_exact(&mut row)?;
        key_of(&row, &mut key);
        sorter.push(key)?;
    }
    let sorted = sorter.finish()?;
    trace(&format!("index {name}: sorted"));
    let mut reader = UniqueRows::<N, W>::open(&sorted)?;
    let mut unique = 0u64;
    while reader.next().transpose()?.is_some() { unique += 1; }
    trace(&format!("index {name}: counted"));
    let rows = UniqueRows::<N, W>::open(&sorted)?;
    let path = dir.join(name);
    let mut output = BufWriter::new(OpenOptions::new().write(true).create_new(true).open(&path)?);
    super::disk_index::write_index_order(&mut output, unique, rows, order)?;
    output.flush()?; output.get_ref().sync_all()?; drop(output);
    trace(&format!("index {name}: written"));
    Ok(DiskIndex::<N>::open(path)?.identity())
}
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

/// Phase trace for build profiling (task #176): with `TRIPLELIGHT_BUILD_TRACE` set, each call prints the seconds since
/// the first call and the phase name to stderr. Off by default; it changes no output file.
fn trace(phase: &str) {
    use std::{sync::OnceLock, time::Instant};
    static START: OnceLock<Option<Instant>> = OnceLock::new();
    if let Some(start) = START.get_or_init(|| std::env::var_os("TRIPLELIGHT_BUILD_TRACE").map(|_| Instant::now())) {
        eprintln!("[build-trace] {:>10.3}s {phase}", start.elapsed().as_secs_f64());
    }
}

fn bad(s: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, s)
}

pub(super) struct Builder {
    terms: ExternalSort,
    triples: u64,
    /// Named-graph rows (task #36), added after every triple: quads (s, p, o, g), then the name of every graph in
    /// the catalog (so empty graphs get an ID too). Row IDs run triples, then quads, then graph names.
    quads: u64,
    graph_names: u64,
    index_workers: usize,
    /// The orders `finish` writes (bits of `Perm::ALL` positions), from `KEPT_ORDERS` at construction.
    orders: u8,
    /// Deduplicating parse (task #91): per shard, the file of triples as local term IDs, its count of local IDs and its
    /// triple count. When set, the term sort holds each shard's distinct terms, not every occurrence, and `finish` maps
    /// the rows to global IDs by array lookup instead of sorting one record per occurrence.
    dedup_rows: Option<Vec<DedupShard>>,
    /// Starts false (fail closed); only the reader paths set it (`from_nt`, the parse shards). True while every term pushed so far came from the N-Triples/Turtle reader and was written as `Term::to_string` of
    /// the term it parsed (`add_parsed`, the dedup parse). Any other source (`add`, quads, graph names, a snapshot copy)
    /// clears it, and `finish` then re-parses every dictionary record in release builds, not every 4096th.
    validated_input: bool,
    /// Set only while `add_parsed_with_id` runs, so its terms keep `validated_input`.
    parsed_scope: bool,
}
/// One shard of a deduplicating parse: its rows file (three big-endian local IDs per triple), the number of local IDs it
/// handed out (dense from 0) and its number of triples.
struct DedupShard { rows: std::path::PathBuf, locals: u64, triples: u64 }
impl Builder {
    fn new(dir: &Path) -> io::Result<Self> { Self::with_budget(dir, MEMORY) }
    /// A builder that writes only `orders` (bits of `Perm::ALL` positions) instead of the process setting.
    fn keeping(dir: &Path, orders: u8) -> io::Result<Self> {
        let mut b = Self::new(dir)?;
        b.orders = orders;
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
    /// Counts one triple whose terms the deduplicating parse recorded itself (`dedup_shard`).
    fn count_triple(&mut self) { self.triples += 1 }
    fn push_term_record(&mut self, record: Vec<u8>) -> io::Result<()> { self.terms.push(record) }
    /// Ends this shard's term sort: its sorted run file, the largest record it saw, and its triple count.
    fn finish_shard(&mut self) -> io::Result<(std::path::PathBuf, usize, u64)> {
        let path = self.terms.finish()?;
        Ok((path, self.terms.observed_max(), self.triples))
    }
    /// The builder that merges the shards' sorted term runs and writes the base.
    fn merging(dir: &Path, runs: &[std::path::PathBuf], observed: usize, triples: u64, dedup_rows: Option<Vec<DedupShard>>, index_workers: usize, validated_input: bool) -> io::Result<Self> {
        let mut b = Self::new(dir)?;
        b.validated_input = validated_input;
        b.terms.import_sorted(runs, observed)?;
        b.triples = triples;
        b.dedup_rows = dedup_rows;
        b.index_workers = index_workers;
        Ok(b)
    }
    fn with_budget(dir: &Path, bytes: usize) -> io::Result<Self> {
        Ok(Self {
            terms: ExternalSort::new(dir, bytes, TERM_SORT_RECORD_MAX)?,
            triples: 0,
            quads: 0,
            graph_names: 0,
            index_workers: 1,
            orders: kept_orders_setting(),
            dedup_rows: None,
            validated_input: false,
            parsed_scope: false,
        })
    }
    fn add(&mut self, terms: [String; 3]) -> io::Result<()> {
        self.add_with_id(terms, self.triples)
    }
    /// A triple the reader parsed: its text is `Term::to_string` of the parsed term, so the term stays validated.
    fn add_parsed_with_id(&mut self, t: &Triple, triple_id: u64) -> io::Result<()> {
        self.parsed_scope = true;
        let r = self.add_with_id([t.subject.to_string(), t.predicate.to_string(), t.object.to_string()], triple_id);
        self.parsed_scope = false;
        r
    }
    /// The reader paths call this on a fresh builder that only `add_parsed*` and the dedup parse will feed.
    fn mark_reader_fed(&mut self) { self.validated_input = true }
    /// Whether every term so far came from the reader (see `validated_input`).
    fn is_reader_fed(&self) -> bool { self.validated_input }
    fn add_parsed(&mut self, t: &Triple) -> io::Result<()> { self.add_parsed_with_id(t, self.triples) }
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
    fn push_terms<const K: usize>(&mut self, terms: [String; K], row_id: u64) -> io::Result<()> {
        let triple_id = row_id;
        if !self.parsed_scope { self.validated_input = false }
        for (pos, term) in terms.into_iter().enumerate() {
            if term.len() > MAX_TERM || term.as_bytes().contains(&0) {
                return Err(bad("invalid or oversized encoded RDF term"));
            }
            #[cfg(feature = "rdf-12")]
            if term.starts_with("<<(") { self.push_parts(&term)? }
            let mut r = term.into_bytes();
            r.push(0);
            r.extend_from_slice(&triple_id.to_be_bytes());
            r.push(pos as u8);
            self.terms.push(r)?;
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
            let mut r = part.into_bytes();
            r.push(0);
            r.extend_from_slice(&FREE_ROW.to_be_bytes());
            r.push(FREE_POS);
            self.terms.push(r)?;
        }
        Ok(())
    }
    fn finish(mut self, dir: &Path) -> io::Result<()> {
        // The last merge is not written out: records stream straight from the runs into the dictionary pass.
        trace("finish: start");
        let mut stream = self.terms.finish_stream()?;
        trace("finish: term runs merged to stream");
        let mut mapping = FixedSort::<17>::new(dir, MEMORY)?;
        let mut dict = BufWriter::new(
            OpenOptions::new()
                .read(true)
                .write(true)
                .create_new(true)
                .open(dir.join(FILES[0]))?,
        );
        dict.write_all(b"RDFDIC01")?;
        dict.write_all(&0u64.to_le_bytes())?;
        let mut previous = Vec::new();
        let mut current = TermId(0);
        let mut unique = 0u64;
        // Whether any RDF 1.2 term (triple term or directional literal) is in the dictionary: the base is then
        // written as RDFSNAP7, which carries `has_rdf12_terms` and which builds without RDF 1.2 support refuse.
        #[cfg_attr(not(feature = "rdf-12"), allow(unused_mut))]
        let mut rdf12 = false;
        while let Some(r) = stream.next_record()? {
            if r.len() < 10 || r[r.len() - 10] != 0 {
                return Err(bad("malformed term run"));
            }
            let text = &r[..r.len() - 10];
            if current.0 == 0 || previous != text {
                if unique >= (1u64 << 60) {
                    return Err(bad("too many RDF terms"));
                }
                // The kind comes from the first bytes: every term in a run was parsed and re-serialized when its
                // shard was written, so the text is canonical and a full `Term` parse here only recovered the kind.
                let (kind, is_rdf12) = classify_term_bytes(text)?;
                #[cfg(feature = "rdf-12")]
                if is_rdf12 { rdf12 = true }
                #[cfg(not(feature = "rdf-12"))]
                let _ = is_rdf12;
                #[cfg(debug_assertions)]
                {
                    let term: Term = std::str::from_utf8(text).map_err(|_| bad("invalid UTF-8 term"))?.parse().map_err(|_| bad("invalid RDF term"))?;
                    let expected = match term {
                        Term::NamedNode(_) => crate::model::id_tag::IRI,
                        Term::BlankNode(_) => crate::model::id_tag::BLANK_NODE,
                        Term::Literal(_) => crate::model::id_tag::LITERAL,
                        #[cfg(feature = "rdf-12")]
                        Term::Triple(_) => crate::model::id_tag::TRIPLE_TERM,
                    };
                    debug_assert_eq!(kind, expected, "byte classifier disagrees with the parser on {:?}", String::from_utf8_lossy(text));
                    // The RDF 1.2 flag is the less obvious byte rule: a triple term, or a literal with a base direction.
                    #[cfg(feature = "rdf-12")]
                    debug_assert_eq!(
                        is_rdf12,
                        match &term { Term::Triple(_) => true, Term::Literal(l) => l.direction().is_some(), _ => false },
                        "RDF 1.2 byte rule disagrees with the parser on {:?}", String::from_utf8_lossy(text)
                    );
                }
                current = TermId((kind << 60) | unique);
                unique += 1;
                dict.write_all(&current.0.to_le_bytes())?;
                dict.write_all(&(text.len() as u64).to_le_bytes())?;
                dict.write_all(text)?;
                previous.clear();
                previous.extend_from_slice(text);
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
        // The term runs have been fully consumed; free them before the mapping sort and index builds.
        stream.discard()?;
        trace("finish: dictionary pass");
        checkpoint(1)?;
        let assignments = mapping.finish()?;
        trace("finish: mapping sorted");
        let mut input = BufReader::new(File::open(&assignments)?);
        let raw = dir.join(".triples.raw");
        let quad_raw = dir.join(".quads.raw");
        let mut triples =
            BufWriter::new(OpenOptions::new().write(true).create_new(true).open(&raw)?);
        // Created whenever there are named graphs, also when all of them are empty (the quad orders are then built
        // from an empty file).
        let mut quads = if self.quads + self.graph_names > 0 {
            Some(BufWriter::new(OpenOptions::new().write(true).create_new(true).open(&quad_raw)?))
        } else {
            None
        };
        let mut graph_ids: Vec<u64> = Vec::new();
        let mut previous_id = None;
        let rows = self.triples + self.quads + self.graph_names;
        if let Some(shards) = self.dedup_rows.take() {
            // The deduplicating parse reads N-Triples only; it has no quad or graph-name rows to remap.
            if self.quads + self.graph_names > 0 { return Err(bad("deduplicated build with named graphs")) }
            remap_dedup(&mut input, &shards, &mut triples, self.triples)?;
        } else {
        for row in 0..rows {
            let arity = if row < self.triples { 3 } else if row < self.triples + self.quads { 4 } else { 1 };
            let mut current_id = None;
            let mut ids = [[0u8; 8]; 4];
            for pos in 0..arity as u8 {
                let mut r = [0u8; 17];
                if !read_fixed(&mut input, &mut r)? { return Err(bad("missing term assignment")) }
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
                3 => for id in &ids[..3] { triples.write_all(id)? },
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
        let mut extra = [0u8; 17];
        while read_fixed(&mut input, &mut extra)? {
            let free = cfg!(feature = "rdf-12") && extra[..8] == FREE_ROW.to_be_bytes() && extra[8] == FREE_POS;
            if !free { return Err(bad("extra term assignment")) }
        }
        }
        triples.flush()?;
        drop(triples);
        drop(input);
        fs::remove_file(&assignments)?;
        trace("finish: rows remapped");
        checkpoint(2)?;
        let dictionary_identity = super::lazy_dictionary::convert_unified(dir, self.validated_input)?;
        trace("finish: dictionary converted");
        checkpoint(3)?;
        let mut identities = vec![dictionary_identity];
        let orders = self.orders;
        let kept = |&(slot, _): &(usize, _)| orders & (1 << slot) != 0;
        let jobs: Vec<_> = FILES[1..].iter().copied().zip(Perm::ALL).enumerate().filter(kept).map(|(_, j)| j).collect();
        let workers = self.index_workers;
        let run_budget = (budget_mb().saturating_mul(1_048_576) / workers).min(MEMORY);
        for batch in jobs.chunks(workers) {
            let results = std::thread::scope(|scope| {
                let handles: Vec<_> = batch.iter().map(|&(name, perm)| {
                    let raw = &raw; let triples = self.triples;
                    let format = super::disk_index::index_format_of_this_thread();
                    scope.spawn(move || { super::disk_index::set_index_format_of_this_thread(format); build_permutation(dir, raw, triples, name, perm, run_budget) })
                }).collect();
                handles.into_iter().map(|h| h.join().unwrap_or_else(|_| Err(io::Error::other("permutation build worker panicked")))).collect::<Vec<_>>()
            });
            // Join all workers before returning any failure, so no background writer survives.
            for result in results { identities.push(result?); }
        }
        fs::remove_file(raw)?;
        trace("finish: orders built");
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
                        scope.spawn(move || { super::disk_index::set_index_format_of_this_thread(format); build_quad_permutation(dir, raw, quads, name, perm, run_budget) })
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
        if rdf12 { identities.push(write_triple_terms(dir)?) }
        // Finish and remove all scratch before publishing the manifest.
        drop(mapping);
        drop(self.terms);
        // RDFSNAP5 (task #36) = RDFSNAP4 plus six quad orders and the graph catalog. RDFSNAP6 (task #73) = either,
        // with only the kept orders, after the order set and the named-graph flag.
        // RDFSNAP7 (task #101): the RDFSNAP6 layout for any order set, for a base holding RDF 1.2 terms. A base without
        // one is written exactly as before.
        // RDFSNAP8 (#192, generation 7), only when a statistics producer is registered: the RDFSNAP6 layout plus an
        // RDF 1.2 flag byte (the "core prefix"), then the statistics trailer.
        // RDFSNAP9 (#177, `TRIPLELIGHT_DICT_SEAL=1`): RDFSNAP8 plus a seal trailer naming `dictionary.seal`, written
        // after every dictionary block passed the full per-term check (`LazyIndex::seal_verify`).
        let sealed = super::base_format::seal_file::enabled();
        let bytes = super::base_format::with_stats_producer(|producer| -> io::Result<Vec<u8>> {
        let mut core: Vec<u8> = Vec::new();
        if sealed {
            core.extend_from_slice(b"RDFSNAP9");
            core.extend_from_slice(&[orders, u8::from(named), u8::from(rdf12)]);
        } else if producer.is_some() {
            core.extend_from_slice(b"RDFSNAP8");
            core.extend_from_slice(&[orders, u8::from(named), u8::from(rdf12)]);
        } else if rdf12 {
            core.extend_from_slice(b"RDFSNAP7");
            core.extend_from_slice(&[orders, u8::from(named)]);
        } else if orders == super::base_format::ALL_ORDERS {
            core.extend_from_slice(if named { b"RDFSNAP5" } else { b"RDFSNAP4" });
        } else {
            core.extend_from_slice(b"RDFSNAP6");
            core.extend_from_slice(&[orders, u8::from(named)]);
        }
        for identity in &identities { core.extend_from_slice(identity) }
        let mut bytes = core.clone();
        if let Some(produce) = producer {
            // Open the finished base from a staged manifest (trailer "absent"), compute the statistics, remove the
            // staged manifest, write and sync `stats`, and only then write the real manifest naming it. A producer that
            // fails publishes the base without statistics (servers then scan at start, as before).
            use super::base_format::{STAGED_MANIFEST, stats_file};
            use sha2::{Digest, Sha256};
            let staged = dir.join(STAGED_MANIFEST);
            let mut f = OpenOptions::new().write(true).create_new(true).open(&staged)?;
            // A sealed core is RDFSNAP8's plus a mandatory seal trailer, and the seal does not exist yet: stage the
            // same core as RDFSNAP8 so the producer can open it (staging it as RDFSNAP9 failed to read the missing
            // seal trailer, and sealed bases were published without statistics). The statistics stay bound to the
            // final core below.
            if sealed { f.write_all(b"RDFSNAP8")?; f.write_all(&core[8..])?; } else { f.write_all(&core)?; }
            f.write_all(&[0])?;
            f.sync_all()?;
            drop(f);
            let payload = produce(dir, STAGED_MANIFEST);
            fs::remove_file(&staged)?;
            let written = match payload {
                Ok(payload) => stats_file::write(dir, Sha256::digest(&core).into(), &payload)?,
                Err(e) => { eprintln!("warning: planner statistics were not persisted with the new base: {e}"); None }
            };
            // One line either way, so the trace can attribute this phase's time (a failure must not read as written).
            trace(if written.is_some() { "finish: statistics written" } else { "finish: statistics not written" });
            match written {
                None => bytes.push(0),
                Some(w) => { bytes.push(1); bytes.extend_from_slice(&w.len.to_le_bytes()); bytes.extend_from_slice(&w.sha256) }
            }
        } else if sealed {
            bytes.push(0);
        }
        if sealed {
            // The seal: reopen the written dictionary, run the full check over every block, and only then write the
            // seal and name it in the manifest. A failed check fails the build, so no sealed base exists without it.
            use super::base_format::seal_file;
            use super::lazy_dictionary::{LazyIndex, Order, SEAL_SCOPE, UNIFIED_FILE, VERIFIER_VERSION};
            use sha2::{Digest, Sha256};
            let dictionary = LazyIndex::open(&dir.join(UNIFIED_FILE), Order::Unified)?;
            let blocks = dictionary.seal_verify()?;
            let seal = seal_file::Seal { version: VERIFIER_VERSION, scope: SEAL_SCOPE, blocks, dictionary: dictionary.identity(), core: Sha256::digest(&core).into() };
            drop(dictionary);
            let w = seal_file::write(dir, &seal)?;
            bytes.extend_from_slice(&w.len.to_le_bytes());
            bytes.extend_from_slice(&w.sha256);
            trace("finish: dictionary sealed");
        }
        Ok(bytes)
        })?;
        let mut manifest = BufWriter::new(
            OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(dir.join("MANIFEST"))?,
        );
        manifest.write_all(&bytes)?;
        manifest.flush()?;
        manifest.get_ref().sync_all()?;
        drop(manifest);
        File::open(dir)?.sync_all()?;
        trace("finish: manifest published");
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
/// The distinct rows of a sorted `FixedSort` output of `W` = `8 * N`-byte records, read without a per-row allocation.
struct UniqueRows<const N: usize, const W: usize> {
    input: BufReader<File>,
    previous: Option<[u8; W]>,
    done: bool,
}
impl<const N: usize, const W: usize> UniqueRows<N, W> {
    fn open(path: &Path) -> io::Result<Self> {
        Ok(Self {
            input: BufReader::with_capacity(64 * 1024, File::open(path)?),
            previous: None,
            done: false,
        })
    }
}
impl<const N: usize, const W: usize> Iterator for UniqueRows<N, W> {
    type Item = io::Result<[TermId; N]>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.done {
            return None;
        }
        let mut bytes = [0u8; W];
        loop {
            match read_fixed(&mut self.input, &mut bytes) {
                Ok(true) => {
                    if self.previous == Some(bytes) {
                        continue;
                    }
                    let row = std::array::from_fn(|i| {
                        TermId(u64::from_be_bytes(
                            bytes[i * 8..i * 8 + 8].try_into().unwrap(),
                        ))
                    });
                    self.previous = Some(bytes);
                    return Some(Ok(row));
                }
                Ok(false) => {
                    self.done = true;
                    return None;
                }
                Err(e) => {
                    self.done = true;
                    return Some(Err(e));
                }
            }
        }
    }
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
        None if std::env::var_os("TRIPLELIGHT_DEDUP_SPLIT").is_some_and(|v| v == "1") => Dedup::Split,
        None => Dedup::Auto,
    }
}
/// The deduplicating parse (task #91, `docs/dedup-build-v1`): each shard replaces repeated term texts by shard-local
/// IDs before the term sort. On by default; `TRIPLELIGHT_DEDUP_TERMS=0` turns it off (an escape hatch kept for one
/// release), `TRIPLELIGHT_DEDUP_MAP_MB=n` fixes the map budget per shard, and `TRIPLELIGHT_DEDUP_SPLIT=1` funds the map
/// inside a starved shard's share (#206, off by default).
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum Dedup {
    /// The plain parse: one sort record per term occurrence.
    Off,
    /// Each shard's term map gets what its share of the build budget leaves over the sorter's `MEMORY`, capped at
    /// `DEDUP_MAP_MAX`, so map and sort buffers together stay within `--build-memory-mb` (cgroup-aware since #148). A
    /// smaller map only flushes more often. Below `DEDUP_MAP_MIN`, as at a starved share, the shard parses plainly and
    /// the sorter keeps the whole share.
    Auto,
    /// Auto, except that a share at or below `MEMORY` is split in half between sorter and map instead of parsing
    /// plainly. Opt-in: at a 1 GiB cap its footprint is above the plain parse's (#206, pair207).
    Split,
    /// A fixed map budget per shard, in bytes, on top of the sorter's share (an override for measurements: it can
    /// exceed the build budget).
    Map(usize),
}
const DEDUP_MAP_MAX: usize = 256 * 1024 * 1024;
const DEDUP_MAP_MIN: usize = 1024 * 1024;
/// One parse shard's share of the build budget as (term sorter bytes, term map bytes). `minimum` is the least a
/// sorter can merge with; Auto never takes the map out of that.
pub(super) fn split_share(share: usize, minimum: usize, dedup: Dedup) -> (usize, Option<usize>) {
    match dedup {
        Dedup::Off => (share.min(MEMORY), None),
        Dedup::Map(bytes) => (share.min(MEMORY), Some(bytes)),
        Dedup::Auto | Dedup::Split => {
            // Above the sorter's MEMORY the map takes the remainder; Split also halves a starved share.
            let map = if share > MEMORY { share - MEMORY } else if dedup == Dedup::Split { share / 2 } else { 0 };
            let map = map.min(DEDUP_MAP_MAX).min(share.saturating_sub(minimum));
            if map < DEDUP_MAP_MIN { return (share.min(MEMORY), None) }
            ((share - map).min(MEMORY), Some(map))
        }
    }
}
pub(super) fn from_nt_parallel_with(dir: &Path, path: Option<&Path>, workers: usize, dedup: Dedup) -> io::Result<()> {
    let Some(path) = path else { return from_nt(dir, None); };
    trace("parallel parse: start");
    // A worker's merge must hold at least two maximum-length records and file buffers.
    // The global limit is an advisory allocation target, not an RSS guarantee.
    let budget = budget_mb().saturating_mul(1_048_576);
    let minimum = PARSE_SORT_MINIMUM;
    let shards = workers.clamp(1, parse_shards_max()).min((budget / minimum).max(1));
    if shards == 1 { return from_nt(dir, Some(path)); }
    // One shard's share of the budget: its term sorter first (as before), then its term map.
    // The shards' sorters and maps take the whole share, and the parse's other memory (read and write buffers, thread stacks, the
    // binary) comes on top: about 96 MiB over a 1 GiB cap with 8 shards. Take that allowance out of the cap first, so the footprint
    // stays near the cap rather than over it. At most a quarter of a small cap is held back.
    // The allowance grows with the shard count: 12 MiB a shard, which is the 96 MiB measured at 8.
    let overhead = parse_overhead(budget, shards, parse_reserve_floor()?);
    let share = (budget - overhead) / shards;
    let (worker_budget, dedup) = split_share(share, minimum, dedup);
    let size = fs::metadata(path)?.len();
    let mut boundaries = vec![0u64];
    for i in 1..shards {
        boundaries.push(next_line_boundary(path, (size as u128 * i as u128 / shards as u128) as u64, size)?);
    }
    boundaries.push(size);
    fs::create_dir(dir)?;
    let results = std::thread::scope(|scope| {
        let mut handles = Vec::new();
        for (shard, limits) in boundaries.windows(2).enumerate() {
            let (start, end) = (limits[0], limits[1]);
            handles.push(scope.spawn(move || -> io::Result<(Builder, (std::path::PathBuf, usize, u64), Option<DedupShard>)> {
                let mut b = Builder::with_budget(dir, worker_budget)?;
                b.mark_reader_fed(); // this shard is fed only by the reader (`add_parsed_with_id`, `dedup_shard`)
                let mut file = File::open(path)?; file.seek(SeekFrom::Start(start))?;
                let input = BufReader::new(file.take(end - start));
                if let Some(map_bytes) = dedup {
                    let shard_rows = dedup_shard(dir, shard, &mut b, input, map_bytes)?;
                    let sorted = b.finish_shard()?;
                    return Ok((b, sorted, Some(shard_rows)));
                }
                for t in triplelight_core::ntriples::read_ntriples(input) {
                    let t: Triple = t?;
                    let id = b.next_shard_row(shard)?;
                    b.add_parsed_with_id(&t, id)?;
                }
                let sorted = b.finish_shard()?;
                Ok((b, sorted, None))
            }));
        }
        handles.into_iter().map(|h| h.join().unwrap_or_else(|_| Err(io::Error::other("N-Triples worker panicked")))).collect::<Vec<_>>()
    });
    trace(&format!("parallel parse: {shards} shards done"));
    let mut builders = Vec::new();
    let mut dedup_rows = Vec::new();
    for r in results {
        let (b, path, rows) = r?;
        builders.push((b, path));
        dedup_rows.extend(rows);
    }
    let mut paths = Vec::with_capacity(builders.len());
    let mut observed = 0usize;
    let mut count = 0u64;
    for (_, (path, max, triples)) in &builders {
        count = count.checked_add(*triples).ok_or_else(|| bad("too many triples"))?;
        paths.push(path.clone());
        observed = observed.max(*max);
    }
    let validated = builders.iter().all(|(b, _)| b.is_reader_fed());
    let combined = Builder::merging(dir, &paths, observed, count, dedup.map(|_| dedup_rows), shards.min(3), validated)?;
    trace("parallel parse: runs imported");
    drop(builders);
    combined.finish(dir)
}

/// RDF 1.2 (task #101): the `triple_terms` table of a just-written dictionary, one row `(term, s, p, o)` per triple
/// term in ID order, so `Dictionary::triple_term_parts` is one block read. Every part is a dictionary term
/// (`Builder::push_parts`). Kind-4 IDs ascend with the dictionary's ID order, so rows come out sorted.
#[cfg(feature = "rdf-12")]
fn write_triple_terms(dir: &Path) -> io::Result<[u8; 32]> {
    use super::lazy_dictionary::{LazyIndex, Order, UNIFIED_FILE};
    let dictionary = LazyIndex::open(&dir.join(UNIFIED_FILE), Order::Unified)?;
    let id_of = |term: Term| -> io::Result<TermId> {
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
/// One dedup sort record: `(text, 0, shard << 56 | local ID, 0)`, allocated at its exact size.
fn term_record(text: &[u8], shard: usize, local: u64) -> Vec<u8> {
    let mut r = Vec::with_capacity(text.len() + 10);
    r.extend_from_slice(text);
    r.push(0);
    r.extend_from_slice(&(((shard as u64) << 56) | local).to_be_bytes());
    r.push(0);
    r
}
/// A deduplicating parse shard's term map held in two fixed allocations (#206): one byte arena for the term texts
/// and one hash table of `(hash, local ID, start, len)` into it. Both are sized once from the map budget and never
/// grow (the window flushes instead), so the map holds exactly its charge, with no per-term allocations to fragment
/// the heap between flushes and no resize transient.
struct TermWindow {
    text: Vec<u8>,
    table: hashbrown::HashTable<(u64, u64, u32, u32)>,
    slots: usize,
    table_bytes: usize,
    hasher: std::hash::RandomState,
}
impl TermWindow {
    /// Table bytes per slot: the 24-byte entry plus one control byte.
    const SLOT: usize = 25;
    fn new(map_bytes: usize) -> Self {
        // A third of the budget to the table, as a power-of-two bucket count that the table fills to 7/8.
        let buckets = ((map_bytes / 3 / Self::SLOT).max(16) + 1).next_power_of_two() / 2;
        let slots = buckets / 8 * 7;
        let text = Vec::with_capacity(map_bytes.saturating_sub(buckets * Self::SLOT).max(1));
        let table = hashbrown::HashTable::with_capacity(slots);
        Self { text, table, slots, table_bytes: buckets * Self::SLOT, hasher: std::hash::RandomState::new() }
    }
    /// Bytes the window holds: the arena's capacity and the table's buckets.
    fn charge(&self) -> usize { self.text.capacity() + self.table_bytes }
    fn hash(&self, term: &[u8]) -> u64 { use std::hash::BuildHasher; self.hasher.hash_one(term) }
    fn get(&self, term: &[u8], hash: u64) -> Option<u64> {
        let text = &self.text;
        self.table.find(hash, |&(h, _, start, len)| h == hash && &text[start as usize..][..len as usize] == term).map(|e| e.1)
    }
    /// Whether `term` fits without growing either allocation.
    fn has_room(&self, term: &[u8]) -> bool { self.table.len() < self.slots && self.text.len() + term.len() <= self.text.capacity() }
    /// Whether `term` would fit in the empty window.
    fn fits_empty(&self, term: &[u8]) -> bool { term.len() <= self.text.capacity() }
    fn insert(&mut self, term: &[u8], hash: u64, local: u64) {
        let start = self.text.len() as u32;
        self.text.extend_from_slice(term);
        self.table.insert_unique(hash, (hash, local, start, term.len() as u32), |e| e.0);
    }
    /// Pushes every term as a sort record `(text, 0, shard << 56 | local, 0)` and empties the window, keeping both
    /// allocations.
    fn flush(&mut self, shard: usize, b: &mut Builder, sorted_bytes: &mut u64) -> io::Result<()> {
        for &(_, local, start, len) in self.table.iter() {
            let r = term_record(&self.text[start as usize..][..len as usize], shard, local);
            *sorted_bytes += r.len() as u64;
            b.push_term_record(r)?;
        }
        self.table.clear();
        self.text.clear();
        Ok(())
    }
}
/// One shard of a deduplicating parse (task #91). Each distinct term gets a local ID, dense from 0 in order of first
/// appearance, and each triple is written as three big-endian local IDs. When the term window (`TermWindow`, sized
/// from `map_bytes`) is full it is pushed into the shard's sorter as records `(text, 0, shard << 56 | local ID, 0)` and
/// cleared, so a term seen again gets a new local ID and the global dictionary pass still sees each text with every ID
/// it was given. A term longer than the whole arena never enters the window: it goes to the sorter as its own record,
/// which the sorter charges.
fn dedup_shard(dir: &Path, shard: usize, b: &mut Builder, input: impl BufRead, map_bytes: usize) -> io::Result<DedupShard> {
    let rows_path = dir.join(format!(".rows-{shard}"));
    let mut rows = BufWriter::with_capacity(1 << 20, OpenOptions::new().write(true).create_new(true).open(&rows_path)?);
    let mut window = TermWindow::new(map_bytes);
    let (mut next, mut flushes, mut sorted_bytes, mut oversized) = (0u64, 0u64, 0u64, 0u64);
    for t in triplelight_core::ntriples::read_ntriples(input) {
        let t: Triple = t?;
        b.check_shard_room()?;
        for term in [t.subject.to_string(), t.predicate.to_string(), t.object.to_string()] {
            if term.len() > MAX_TERM || term.as_bytes().contains(&0) {
                return Err(bad("invalid or oversized encoded RDF term"));
            }
            let bytes = term.as_bytes();
            let hash = window.hash(bytes);
            #[cfg(feature = "rdf-12")]
            if term.starts_with("<<(") && window.get(bytes, hash).is_none() { b.push_parts(&term)? }
            let local = match window.get(bytes, hash) {
                Some(local) => local,
                None => {
                    let local = next;
                    next += 1;
                    if !window.fits_empty(bytes) {
                        let r = term_record(bytes, shard, local);
                        sorted_bytes += r.len() as u64;
                        b.push_term_record(r)?;
                        oversized += 1;
                    } else {
                        if !window.has_room(bytes) {
                            window.flush(shard, b, &mut sorted_bytes)?;
                            flushes += 1;
                        }
                        window.insert(bytes, hash, local);
                    }
                    local
                }
            };
            rows.write_all(&local.to_be_bytes())?;
        }
        b.count_triple();
    }
    window.flush(shard, b, &mut sorted_bytes)?;
    rows.flush()?;
    if std::env::var_os("TRIPLELIGHT_DEDUP_TRACE").is_some() {
        eprintln!(
            "[dedup shard {shard}] triples={} local_ids={next} flushes={flushes} record_bytes_to_sort={sorted_bytes} \
             window_bytes={} oversized_terms={oversized}",
            b.triples, window.charge(),
        );
    }
    Ok(DedupShard { rows: rows_path, locals: next, triples: b.triples })
}
/// The remap's buffers: the rows reader (1 MiB), the assignment reader and the row writer.
const REMAP_BUFFERS: usize = (1 << 20) + 2 * 8192;
/// A chunked remap's extra buffers: the partial output's reader and writer.
const CHUNK_BUFFERS: usize = 2 << 20;
/// The fewest local IDs a chunk may hold: below this the passes over the rows would dominate the build.
const MIN_CHUNK_LOCALS: u64 = 1 << 16;
/// The remap's local-to-global table size in local IDs, charged to the build budget (#206): allocated once and
/// reused, 8 bytes per local ID with no growth slack. Nothing else of the build is held then but the remap's buffers
/// (the mapping sort returned its run buffer in `FixedSort::finish`), so the table gets the budget less those. It
/// holds the largest shard's IDs when they fit; otherwise a chunk of as many as the room leaves (#176 lever 4),
/// each chunk costing one more pass over its shard's rows. Less room than `MIN_CHUNK_LOCALS` is an error rather
/// than an allocation past the budget.
fn remap_table(shards: &[DedupShard], budget: usize) -> io::Result<usize> {
    let largest = shards.iter().map(|s| s.locals).max().unwrap_or(0);
    let bytes = largest.saturating_mul(8);
    let room = budget.saturating_sub(REMAP_BUFFERS) as u64;
    if bytes <= room { return Ok(largest as usize) }
    let chunk = (budget.saturating_sub(REMAP_BUFFERS + CHUNK_BUFFERS) / 8) as u64;
    if chunk < MIN_CHUNK_LOCALS {
        return Err(io::Error::other(format!(
            "the dedup remap needs a {bytes}-byte table for {largest} local IDs, over the {room} bytes the build \
             budget leaves it; build with TRIPLELIGHT_DEDUP_TERMS=0 or a larger --build-memory-mb"
        )));
    }
    Ok(chunk as usize)
}
/// Writes `.triples.raw` rows from the dedup rows files: `assignments` holds one 17-byte record per local ID
/// `(shard << 56 | local, 0, global ID)`, sorted by local ID, so each shard's IDs arrive dense and in order and are
/// read into the local-to-global table a chunk at a time.
fn remap_dedup(assignments: &mut impl Read, shards: &[DedupShard], out: &mut impl Write, triples: u64) -> io::Result<()> {
    let mut chunk = remap_table(shards, budget_mb().saturating_mul(1_048_576))?;
    // A diagnostic that only lowers the chunk, so a store-identity check can force several passes on an input whose
    // table fits (the output bytes are the same for any chunk).
    if let Some(cap) = std::env::var("TRIPLELIGHT_DEDUP_REMAP_CHUNK").ok().and_then(|v| v.parse::<usize>().ok()).filter(|&n| n > 0) {
        chunk = chunk.min(cap);
        eprintln!("dedup remap chunk {chunk} local IDs: lowered by TRIPLELIGHT_DEDUP_REMAP_CHUNK={cap} (diagnostic; not for timed runs)");
    }
    remap_chunked(assignments, shards, out, triples, chunk)
}
/// `remap_dedup` with a table of `chunk` local IDs. A shard with no more local IDs than that takes one pass over its
/// rows, straight to `out`. A larger one takes a pass per chunk: each pass fills the row slots whose local ID is in
/// the chunk into a partial copy of the rows (unfilled slots hold `u64::MAX`), and the last pass writes the finished
/// rows to `out`. The output is the same bytes for any chunk; the partial copies are removed on success and on error.
fn remap_chunked(assignments: &mut impl Read, shards: &[DedupShard], out: &mut impl Write, triples: u64, chunk: usize) -> io::Result<()> {
    const LOCAL: u64 = (1 << 56) - 1;
    let chunk = chunk.max(1);
    // Never more than the largest shard's IDs, whatever chunk is asked for.
    let largest = shards.iter().map(|s| s.locals).max().unwrap_or(0) as usize;
    let mut table: Vec<u64> = Vec::with_capacity(chunk.min(largest));
    let mut temps = Scratch(Vec::new());
    // The shard being read: the first local ID of the chunk in `table`, the partial rows so far, the passes made.
    let (mut lo, mut partial, mut passes) = (0u64, None::<std::path::PathBuf>, 0u32);
    let mut done = 0usize;
    let mut total = 0u64;
    let finish_shard = |s: usize, table: &[u64], lo: u64, partial: Option<std::path::PathBuf>, passes: u32, out: &mut dyn Write, temps: &mut Scratch| -> io::Result<u64> {
        let sh = &shards[s];
        if lo + table.len() as u64 != sh.locals { return Err(bad("dedup assignments do not cover every local ID")); }
        remap_pass(sh, table, lo, partial.as_deref(), &mut RemapOut::Done(out))?;
        if let Some(p) = partial { fs::remove_file(&p)?; temps.0.retain(|t| t != &p) }
        fs::remove_file(&sh.rows)?;
        if std::env::var_os("TRIPLELIGHT_DEDUP_TRACE").is_some() {
            let row_bytes = sh.triples * 24;
            eprintln!("[dedup remap shard {s}] chunk_locals={chunk} locals={} passes={} rows_bytes_read={} partial_bytes_read={} partial_bytes_written={} bytes_written={row_bytes}",
                sh.locals, passes + 1, row_bytes * (passes as u64 + 1), row_bytes * passes as u64, row_bytes * passes as u64);
        }
        Ok(sh.triples)
    };
    // The mapping is a `FixedSort<17>` output since #90: raw 17-byte records, no length prefix.
    let mut r = [0u8; 17];
    while read_fixed(assignments, &mut r)? {
        let id = u64::from_be_bytes(r[..8].try_into().unwrap());
        // Row-less RDF 1.2 part records (`push_parts`) sort after every row; they map to no row.
        if cfg!(feature = "rdf-12") && id == FREE_ROW && r[8] == FREE_POS { continue }
        if r[8] != 0 { return Err(bad("invalid term assignment")); }
        let (shard, local) = ((id >> 56) as usize, id & LOCAL);
        if shard >= shards.len() || shard < done { return Err(bad("unordered term assignment")); }
        while done < shard {
            total += finish_shard(done, &table, lo, partial.take(), passes, out, &mut temps)?;
            (lo, passes) = (0, 0); table.clear(); done += 1;
        }
        if local != lo + table.len() as u64 { return Err(bad("unordered term assignment")); }
        if table.len() == chunk {
            // A full chunk with more of the shard to come: fill its slots into the next partial copy.
            let sh = &shards[shard];
            let next = sh.rows.with_extension(format!("out{}", passes % 2));
            temps.0.push(next.clone());
            remap_pass(sh, &table, lo, partial.as_deref(), &mut RemapOut::Partial(&next))?;
            if let Some(p) = partial.replace(next) { fs::remove_file(&p)?; temps.0.retain(|t| t != &p) }
            lo += chunk as u64; passes += 1; table.clear();
        }
        table.push(u64::from_be_bytes(r[9..17].try_into().unwrap()));
    }
    while done < shards.len() {
        total += finish_shard(done, &table, lo, partial.take(), passes, out, &mut temps)?;
        (lo, passes) = (0, 0); table.clear(); done += 1;
    }
    if total != triples { return Err(bad("dedup triple count mismatch")); }
    Ok(())
}
/// Where a remap pass writes: the next partial copy of the rows, or the finished rows.
enum RemapOut<'a> { Partial(&'a Path), Done(&'a mut dyn Write) }
/// One pass over a shard's rows: each slot whose local ID is in `lo..lo + table.len()` gets its global ID, every
/// other slot keeps what `partial` holds for it (`u64::MAX` without one). The finished rows must have no slot left.
fn remap_pass(sh: &DedupShard, table: &[u64], lo: u64, partial: Option<&Path>, out: &mut RemapOut<'_>) -> io::Result<()> {
    let hi = lo + table.len() as u64;
    let mut rows = BufReader::with_capacity(1 << 20, File::open(&sh.rows)?);
    let mut prev = partial.map(|p| File::open(p).map(|f| BufReader::with_capacity(1 << 20, f))).transpose()?;
    let mut next = match out {
        RemapOut::Partial(p) => Some(BufWriter::with_capacity(1 << 20, OpenOptions::new().write(true).create_new(true).open(p)?)),
        RemapOut::Done(_) => None,
    };
    let (mut row, mut slots) = ([0u8; 24], [0u8; 24]);
    for _ in 0..sh.triples {
        rows.read_exact(&mut row)?;
        match prev.as_mut() { Some(p) => p.read_exact(&mut slots)?, None => slots = [0xff; 24] }
        for k in 0..3 {
            let local = u64::from_be_bytes(row[k * 8..k * 8 + 8].try_into().unwrap());
            if local >= sh.locals { return Err(bad("dedup row references an unknown local ID")) }
            if (lo..hi).contains(&local) { slots[k * 8..k * 8 + 8].copy_from_slice(&table[(local - lo) as usize].to_be_bytes()) }
        }
        match (&mut next, &mut *out) {
            (Some(w), _) => w.write_all(&slots)?,
            (None, RemapOut::Done(w)) => {
                if slots.chunks(8).any(|s| s == [0xff; 8]) { return Err(bad("dedup row references an unknown local ID")) }
                w.write_all(&slots)?
            }
            (None, RemapOut::Partial(_)) => unreachable!(),
        }
    }
    if let Some(w) = next { w.into_inner().map_err(|e| e.into_error())?; }
    Ok(())
}
/// Scratch files removed when dropped (on success they are already gone; on an error this cleans up).
struct Scratch(Vec<std::path::PathBuf>);
impl Drop for Scratch {
    fn drop(&mut self) { for p in &self.0 { let _ = fs::remove_file(p); } }
}

pub(super) fn from_nt(dir: &Path, path: Option<&Path>) -> io::Result<()> {
    // With input, the sorter gets the same reserve floor as the parallel parse (#237 follow-up): no other memory is
    // held back here, so without it a small budget would hand the sorter the reserve as well.
    let sort_budget = match path {
        Some(_) => sequential_sort_budget(budget_mb().saturating_mul(1_048_576), parse_reserve_floor()?, PARSE_SORT_MINIMUM),
        None => MEMORY,
    };
    fs::create_dir(dir)?;
    let mut builder = Builder::with_budget(dir, sort_budget)?;
    builder.mark_reader_fed(); // only `add_parsed` below feeds it
    if let Some(path) = path {
        let input = BufReader::new(File::open(path)?);
        for t in triplelight_core::ntriples::read_ntriples(input) {
            let t: Triple = t?;
            builder.add_parsed(&t)?;
        }
    }
    builder.finish(dir)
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
    let mut builder = Builder::keeping(dir, orders)?;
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
    builder.finish(dir)
}
pub(super) fn from_snapshot(dir: &Path, source: &dyn Snapshot) -> io::Result<()> {
    from_snapshot_keeping(dir, source, kept_orders_setting())
}
pub(super) fn from_snapshot_keeping(dir: &Path, source: &dyn Snapshot, orders: u8) -> io::Result<()> {
    fs::create_dir(dir)?;
    let mut builder = Builder::keeping(dir, orders)?;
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
    builder.finish(dir)
}


/// Unit tests of the builder's internals; tests that read a built base back are in `external_build_tests`.
#[cfg(test)]
mod tests {
    use super::*;
    /// The remap table is charged to the build budget (#206): the largest shard's IDs when they fit; otherwise a
    /// chunk of what the budget leaves after the chunked remap's buffers (lever 4); refused under the least chunk.
    #[test]
    fn the_remap_table_is_the_largest_shard_or_a_chunk_and_refused_under_the_least_chunk() {
        let shard = |locals| DedupShard { rows: std::path::PathBuf::new(), locals, triples: 0 };
        let shards = [shard(10), shard(1000), shard(7)];
        assert_eq!(remap_table(&shards, 64 << 20).unwrap(), 1000);
        let room = REMAP_BUFFERS + 8000;
        assert_eq!(remap_table(&shards, room).unwrap(), 1000);
        assert_eq!(remap_table(&[], 0).unwrap(), 0);
        // A shard over the room gets a chunk of what is left after the partial copy's buffers.
        let big = [shard(10_000_000)];
        let budget = REMAP_BUFFERS + CHUNK_BUFFERS + 8 * (1 << 20);
        assert_eq!(remap_table(&big, budget).unwrap(), 1 << 20);
        assert_eq!(remap_table(&big, REMAP_BUFFERS + CHUNK_BUFFERS + 8 * MIN_CHUNK_LOCALS as usize).unwrap(), MIN_CHUNK_LOCALS as usize);
        let err = remap_table(&big, REMAP_BUFFERS + CHUNK_BUFFERS + 8 * MIN_CHUNK_LOCALS as usize - 1).unwrap_err();
        assert!(err.to_string().contains("TRIPLELIGHT_DEDUP_TERMS=0"), "{err}");
        let err = remap_table(&shards, room - 1).unwrap_err();
        assert!(err.to_string().contains("TRIPLELIGHT_DEDUP_TERMS=0"), "{err}");
    }
    /// Shards for the remap tests: each shard's rows file (three local IDs per row), its assignments (local ID ->
    /// global ID, 17-byte records in order), and the rows the remap must write.
    struct RemapCase { dir: std::path::PathBuf, locals: Vec<u64>, rows: Vec<Vec<[u64; 3]>> }
    impl RemapCase {
        fn new(name: &str, locals: Vec<u64>, rows: Vec<Vec<[u64; 3]>>) -> Self {
            let dir = std::env::temp_dir().join(format!("rdf-remap-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir(&dir).unwrap();
            RemapCase { dir, locals, rows }
        }
        fn global(s: usize, local: u64) -> u64 { (s as u64 + 1) * 1_000_003 + local * 7 }
        /// Writes the rows files afresh (the remap removes them) and returns the shards and the assignments.
        fn inputs(&self) -> (Vec<DedupShard>, Vec<u8>) {
            let mut shards = Vec::new();
            let mut assignments = Vec::new();
            for (s, (&locals, rows)) in self.locals.iter().zip(&self.rows).enumerate() {
                let path = self.dir.join(format!(".rows-{s}"));
                let bytes: Vec<u8> = rows.iter().flat_map(|r| r.iter().flat_map(|id| id.to_be_bytes())).collect();
                fs::write(&path, bytes).unwrap();
                shards.push(DedupShard { rows: path, locals, triples: rows.len() as u64 });
                for local in 0..locals {
                    assignments.extend_from_slice(&((s as u64) << 56 | local).to_be_bytes());
                    assignments.push(0);
                    assignments.extend_from_slice(&Self::global(s, local).to_be_bytes());
                }
            }
            (shards, assignments)
        }
        fn expected(&self) -> Vec<u8> {
            self.rows.iter().enumerate().flat_map(|(s, rows)| rows.iter().flat_map(move |r| r.iter().flat_map(move |&l| Self::global(s, l).to_be_bytes()))).collect()
        }
        fn run(&self, chunk: usize) -> io::Result<Vec<u8>> {
            let (shards, assignments) = self.inputs();
            let triples = shards.iter().map(|s| s.triples).sum();
            let mut out = Vec::new();
            remap_chunked(&mut io::Cursor::new(assignments), &shards, &mut out, triples, chunk).map(|()| out)
        }
        /// Nothing is left in the scratch directory but the rows files a failed remap did not reach.
        fn scratch_left(&self) -> Vec<String> {
            fs::read_dir(&self.dir).unwrap().map(|e| e.unwrap().file_name().to_string_lossy().into_owned()).filter(|n| n.contains(".out")).collect()
        }
    }
    impl Drop for RemapCase { fn drop(&mut self) { let _ = fs::remove_dir_all(&self.dir); } }
    /// The chunked remap writes the same bytes as the whole-table remap for any chunk (#176 lever 4, spec 1-3, 7).
    #[test]
    fn a_chunked_remap_writes_the_whole_table_rows_for_any_chunk() {
        let mut seed = 0x9e37_79b9_7f4a_7c15u64;
        let mut next = |n: u64| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; if n == 0 { 0 } else { seed % n } };
        for case in 0..40 {
            let shards = 1 + next(5) as usize;
            let locals: Vec<u64> = (0..shards).map(|_| next(201)).collect();
            let rows: Vec<Vec<[u64; 3]>> = locals.iter().map(|&l| {
                let n = if l == 0 { 0 } else { next(501) };
                (0..n).map(|_| { let a = next(l); [a, next(l), if next(4) == 0 { a } else { next(l) }] }).collect()
            }).collect();
            let c = RemapCase::new(&format!("eq{case}"), locals, rows);
            let whole = c.run(usize::MAX >> 8).unwrap();
            assert_eq!(whole, c.expected(), "case {case}: the whole-table remap");
            for chunk in [1, 3, 7, 64, 1000] {
                assert_eq!(c.run(chunk).unwrap(), whole, "case {case}, chunk {chunk}");
                assert!(c.scratch_left().is_empty(), "case {case}, chunk {chunk}: partial copies left");
            }
        }
        // Boundaries: one row's three IDs in three chunks, IDs at a chunk's first and last local, locals a multiple
        // of the chunk, a final partial chunk; empty shards and no shards.
        let c = RemapCase::new("edges", vec![6, 7, 0, 4], vec![vec![[0, 3, 5], [2, 3, 4], [5, 5, 0]], vec![[6, 0, 3]], vec![], vec![]]);
        for chunk in [1, 2, 3, 6, 7] { assert_eq!(c.run(chunk).unwrap(), c.expected(), "chunk {chunk}") }
        let none = RemapCase::new("none", vec![], vec![]);
        assert_eq!(none.run(3).unwrap(), Vec::<u8>::new());
    }
    /// The errors keep their text under chunking, and no partial copy is left behind (spec 4, 7).
    #[test]
    fn a_chunked_remap_keeps_its_errors_and_leaves_no_partial_copy() {
        let message = |r: io::Result<Vec<u8>>| r.unwrap_err().to_string();
        let unknown = RemapCase::new("unknown", vec![5], vec![vec![[0, 1, 2], [4, 5, 0]]]);
        for chunk in [1, 2, 5] {
            assert!(message(unknown.run(chunk)).contains("unknown local ID"), "chunk {chunk}");
            assert!(unknown.scratch_left().is_empty(), "chunk {chunk}");
        }
        // Assignments short of the shard's locals.
        let c = RemapCase::new("cover", vec![6], vec![vec![[0, 1, 2]]]);
        for chunk in [2, 6] {
            let (mut shards, assignments) = c.inputs();
            shards[0].locals = 7;
            let mut out = Vec::new();
            let err = remap_chunked(&mut io::Cursor::new(assignments), &shards, &mut out, 1, chunk).unwrap_err();
            assert!(err.to_string().contains("do not cover every local ID"), "chunk {chunk}: {err}");
            assert!(c.scratch_left().is_empty(), "chunk {chunk}");
        }
        // Assignments out of order.
        let (shards, mut assignments) = c.inputs();
        assignments.swap(7, 7 + 17);
        let err = remap_chunked(&mut io::Cursor::new(assignments), &shards, &mut Vec::new(), 1, 2).unwrap_err();
        assert!(err.to_string().contains("unordered term assignment"), "{err}");
        // A triple count that does not match.
        let (shards, assignments) = c.inputs();
        let err = remap_chunked(&mut io::Cursor::new(assignments), &shards, &mut Vec::new(), 2, 2).unwrap_err();
        assert!(err.to_string().contains("triple count mismatch"), "{err}");
        assert!(c.scratch_left().is_empty());
    }
    #[test]
    fn parallel_index_failure_does_not_publish_manifest() {
        let root = std::env::temp_dir().join(format!("rdf-index-failure-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root); fs::create_dir(&root).unwrap();
        let mut builder = Builder::new(&root).unwrap();
        builder.index_workers = 3;
        builder.add(["<urn:s>".into(), "<urn:p>".into(), "<urn:o>".into()]).unwrap();
        fs::write(root.join("spo"), b"collision").unwrap();
        assert!(builder.finish(&root).is_err());
        assert!(!root.join("MANIFEST").exists());
        assert!(!fs::read_dir(&root).unwrap().any(|entry| entry.unwrap().file_name().to_string_lossy().starts_with(".rdf-sort-")));
        fs::remove_dir_all(root).unwrap();
    }
    /// #206: a deduplicating parse shard holds no more heap than its term sorter and term map are charged, plus its
    /// fixed buffers. One shard's share at a 1 GiB cap with 8 shards (116 MiB, Auto split) parses BSBM-shaped
    /// N-Triples with enough distinct terms to flush the map more than once; the peak heap this thread requested
    /// during the parse is compared with the charge.
    #[test]
    fn a_dedup_shard_holds_no_more_heap_than_it_charges() {
        use crate::test_heap;
        const MIB: usize = 1 << 20;
        let root = std::env::temp_dir().join(format!("rdf-dedup-heap-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root); fs::create_dir(&root).unwrap();
        let bsbm = "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01";
        let mut text = String::new();
        for i in 0..800_000u64 {
            let product = format!("<{bsbm}/instances/dataFromProducer{}/Product{i}>", i / 50);
            match i % 4 {
                0 => text.push_str(&format!("{product} <http://www.w3.org/2000/01/rdf-schema#label> \"product {i} label\"@en .\n")),
                1 => text.push_str(&format!("{product} <{bsbm}/vocabulary/productPropertyNumeric1> \"{}\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n", i * 7)),
                2 => text.push_str(&format!("{product} <{bsbm}/vocabulary/reviewText> \"{}\"@en .\n", format!("review {i} ").repeat(4 + (i as usize % 12)))),
                _ => text.push_str(&format!("{product} <http://purl.org/dc/elements/1.1/date> \"2008-0{}-1{}\"^^<http://www.w3.org/2001/XMLSchema#date> .\n", 1 + i % 9, i % 10)),
            }
        }
        let share = 116 * MIB;
        let (sorter, map) = split_share(share, 2 * (TERM_SORT_RECORD_MAX + 8192 + 128), Dedup::Split);
        let map = map.expect("a 116 MiB share funds the map");
        // The shard's rows writer (1 MiB), the input reader and the sorter's run writer: outside the two charges, inside
        // the parse's fixed allowance.
        let buffers = MIB + 4 * 8192;
        let mut b = Builder::with_budget(&root, sorter).unwrap();
        b.mark_reader_fed();
        let input = std::io::BufReader::new(text.as_bytes());
        let base = test_heap::reset_peak();
        let rows = dedup_shard(&root, 0, &mut b, input, map).unwrap();
        let held = (test_heap::peak() - base) as usize;
        eprintln!("dedup shard: peak heap {held} B; charge sorter {sorter} + map {map} + buffers {buffers} = {} B; {} local ids",
            sorter + map + buffers, rows.locals);
        assert!(held <= sorter + map + buffers, "peak heap {held} B over the charge {} B", sorter + map + buffers);
        drop(b);
        fs::remove_dir_all(root).unwrap();
    }
}
