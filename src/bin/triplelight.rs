//! `triplelight query <data> <query>` — run one query and print JSON results.
//! With the `server` feature: `triplelight serve` / `serve-store` speak the SPARQL 1.1 protocol (see `server.rs`).
use triplelight::exec::{Entailment, Options, query_with, results::serialize};
use triplelight::storage::{MemorySnapshot, DiskSnapshot, Dictionary, Snapshot, StorageError};
use triplelight::storage::wide_tables::{BuildOptions as WideBuildOptions, WithTables};
use triplelight::model::{Perm, TermId, TripleBatch};
use triplelight_rdf::{Term, TermRef};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

pub(crate) enum Backend { Memory(MemorySnapshot), Disk(DiskSnapshot), DiskWide(WithTables<DiskSnapshot>) }
/// Forwards a call to whichever snapshot the CLI opened.
macro_rules! each { ($self:ident, $s:ident => $e:expr) => { match $self { Backend::Memory($s) => $e, Backend::Disk($s) => $e, Backend::DiskWide($s) => $e } } }
impl Dictionary for Backend {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> { each!(self, s => s.lookup(term)) }
    fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> { each!(self, s => s.literal_text_bound(text, strict)) }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> { each!(self, s => s.resolve(id)) }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { each!(self, s => s.with_term(id, f)) }
    fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, TermRef<'_>)) -> Result<(), StorageError> { each!(self, s => s.with_terms(ids, f)) }
    #[cfg(feature = "rdf-12")]
    fn triple_term_parts(&self, id: TermId) -> Result<Option<[TermId; 3]>, StorageError> { each!(self, s => s.triple_term_parts(id)) }
}
/// Forwards every `Snapshot` method, defaulted ones included: a default here would silently turn off what the opened
/// snapshot provides (the 1.2 results header, the text index, base memory). `backend_forwards_every_trait_method` checks.
impl Snapshot for Backend {
    fn is_immutable_default_base(&self) -> bool { each!(self, s => s.is_immutable_default_base()) }
    fn statistics_memory(&self) -> Option<std::sync::Arc<triplelight::storage::memory_manager::MemoryManager>> { each!(self, s => s.statistics_memory()) }
    fn persisted_stats(&self) -> Option<triplelight::storage::PersistedStats> { each!(self, s => s.persisted_stats()) }
    fn scan<'a>(&'a self, p: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item=Result<TripleBatch, StorageError>> + 'a> { each!(self, s => s.scan(p, prefix)) }
    fn scan_for_stats(&self) -> Box<dyn Iterator<Item=Result<TripleBatch, StorageError>> + '_> { each!(self, s => s.scan_for_stats()) }
    fn scan_from<'a>(&'a self, p: Perm, prefix: &[TermId], from: TermId) -> Box<dyn Iterator<Item=Result<TripleBatch, StorageError>> + 'a> { each!(self, s => s.scan_from(p, prefix, from)) }
    fn first_keys(&self, p: Perm) -> Result<Vec<TermId>, StorageError> { each!(self, s => s.first_keys(p)) }
    fn prefetch(&self, probes: &[(Perm, &[TermId])], depth: usize) -> usize { each!(self, s => s.prefetch(probes, depth)) }
    fn count(&self, p: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { each!(self, s => s.count(p, prefix)) }
    fn seek(&self, p: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { each!(self, s => s.seek(p, prefix, target)) }
    fn probe(&self, p: Perm) -> Box<dyn triplelight::storage::Probe + '_> { each!(self, s => s.probe(p)) }
    fn matching_rows(&self, p: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> { each!(self, s => s.matching_rows(p, prefix)) }
    fn matching_tail(&self, p: Perm, prefix: &[TermId]) -> Option<&[[TermId; 2]]> { each!(self, s => s.matching_tail(p, prefix)) }
    fn object_memo(&self) -> Option<&triplelight::storage::ObjectMemo> { each!(self, s => s.object_memo()) }
    fn has_rdf12_terms(&self) -> bool { each!(self, s => s.has_rdf12_terms()) }
    fn text_candidates(&self, tokens: &[&str], limit: usize) -> Option<triplelight::storage::TextCandidates> { each!(self, s => s.text_candidates(tokens, limit)) }
    fn wide_tables(&self) -> Option<&dyn triplelight_core::wide::TableCatalog> { each!(self, s => s.wide_tables()) }
    fn base_memory(&self) -> Option<(usize, usize, usize)> { each!(self, s => s.base_memory()) }
}
use std::time::Instant;

#[cfg(feature = "server")]
mod server;
#[cfg(unix)]
#[path = "shell/mod.rs"]
mod shell;

/// Exit codes when a store cannot be opened: the memory budget refused it, or any other failure.
pub(crate) const EXIT_BUDGET_REFUSED: i32 = 3;
const EXIT_OPEN_FAILED: i32 = 1;
/// A store that cannot be opened stops the process with one line and an exit code, never a panic: a refusal by the
/// memory budget (`OutOfMemory`, naming the bytes) exits `EXIT_BUDGET_REFUSED`, so a harness tells "refused" from
/// "crashed".
pub(crate) fn open_failed(what: &str, e: &std::io::Error) -> ! {
    eprintln!("cannot open {what}: {e}");
    std::process::exit(if e.kind() == std::io::ErrorKind::OutOfMemory { EXIT_BUDGET_REFUSED } else { EXIT_OPEN_FAILED })
}

pub(crate) fn load(path: &str, args: &[String]) -> Backend {
    let t = Instant::now();
    if args.iter().any(|a| a == "--disk") {
        let snap = DiskSnapshot::open(path).unwrap_or_else(|e| open_failed(&format!("disk snapshot {path}"), &e));
        if args.iter().any(|a| a == "--auto-wide-tables") {
            if args.get(1).is_none_or(|cmd| cmd != "serve") {
                eprintln!("--auto-wide-tables requires serve --disk"); std::process::exit(2);
            }
            let wide_started = Instant::now();
            match snap.with_tables_or_base(WideBuildOptions::default())
                .unwrap_or_else(|e| open_failed(&format!("wide tables for {path}"), &e)) {
                Ok((wide, source)) => {
                    eprintln!("wide tables: {source:?} build_or_load_seconds={:.2} catalog_bytes={} resident_charge_bytes={}",
                        wide_started.elapsed().as_secs_f64(), wide.table_bytes(), wide.resident_charge_bytes());
                    eprintln!("opened disk snapshot {path} in {:.2}s", t.elapsed().as_secs_f64());
                    return Backend::DiskWide(wide);
                }
                Err(fallback) => {
                    let (base, reason, charge, available) = *fallback;
                    eprintln!("selector=off reason={reason} charge={charge} available={available} build_or_load_seconds={:.2}",
                        wide_started.elapsed().as_secs_f64());
                    eprintln!("opened disk snapshot {path} in {:.2}s", t.elapsed().as_secs_f64());
                    return Backend::Disk(base);
                }
            }
        }
        eprintln!("opened disk snapshot {path} in {:.2}s", t.elapsed().as_secs_f64());
        return Backend::Disk(snap);
    }
    if args.iter().any(|a| a == "--auto-wide-tables") {
        eprintln!("--auto-wide-tables requires serve --disk"); std::process::exit(2);
    }
    let configured = args.iter().find_map(|arg| arg.strip_prefix("--parallel-load="));
    let workers = configured.map(|v| v.parse::<usize>().expect("parallel-load requires a nonzero integer"))
        .unwrap_or_else(|| std::thread::available_parallelism().map_or(1, |n| n.get()));
    if workers == 0 { eprintln!("parallel-load requires a nonzero integer"); std::process::exit(2); }
    if path.ends_with(".ttl") && configured.is_some() && workers > 1 {
        eprintln!("parallel loader supports N-Triples only"); std::process::exit(2);
    }
    let s = if !path.ends_with(".ttl") && workers > 1 {
        MemorySnapshot::from_ntriples_parallel_file(path, workers).expect("parallel parse")
    } else {
        let f = std::io::BufReader::new(std::fs::File::open(path).expect("open data file"));
        if path.ends_with(".ttl") { MemorySnapshot::from_turtle(f) } else { MemorySnapshot::from_ntriples(f) }.expect("parse")
    };
    eprintln!("loaded {path} in {:.2}s", t.elapsed().as_secs_f64());
    Backend::Memory(s)
}

/// `--entailment=simple|rdfs` (default simple): the regime `query` matches graph patterns under (#108).
pub(crate) fn entailment_arg(args: &[String]) -> Entailment {
    match args.iter().find_map(|a| a.strip_prefix("--entailment=")) {
        None | Some("simple") => Entailment::Simple,
        Some("rdfs") => Entailment::Rdfs,
        Some(other) => { eprintln!("--entailment must be simple or rdfs, not {other}"); std::process::exit(2) }
    }
}

fn print_query<E: std::fmt::Display>(query: impl FnOnce() -> Result<triplelight::exec::QueryResult, E>) {
    let t = Instant::now();
    match query() {
        Ok(result) => { println!("{}", serialize(&result).1); eprintln!("query {:.3} ms", t.elapsed().as_secs_f64() * 1e3) }
        Err(e) => { eprintln!("error: {e}"); std::process::exit(1) }
    }
}

fn build_wide_sidecar(directory: &str) {
    let started = Instant::now();
    let build_memory = triplelight::storage::memory_manager::MemoryManager::new(8 * 1024 * 1024 * 1024);
    let snap = DiskSnapshot::open_with_memory(directory, build_memory)
        .unwrap_or_else(|e| open_failed("disk snapshot for table index", &e));
    let (wide, source) = snap.materialize_tables(WideBuildOptions::default())
        .unwrap_or_else(|e| open_failed("table index", &e));
    if matches!(source, triplelight::storage::wide_tables::TablesSource::BuiltUnsaved { .. }) {
        eprintln!("cannot persist table index beside {directory}");
        std::process::exit(1);
    }
    let path = std::path::Path::new(directory).join(triplelight::storage::wide_tables::TABLE_FILE);
    let size = std::fs::metadata(path).expect("table index size").len();
    eprintln!("wide tables: source={source:?} build_or_load_seconds={:.2} sidecar_bytes={size} resident_charge_bytes={}",
        started.elapsed().as_secs_f64(), wide.resident_charge_bytes());
}

fn main() {
    triplelight::register_stats_producer();
    let args: Vec<String> = std::env::args().collect();
    for (i, arg) in args.iter().enumerate() {
        if arg == "--build-external" { triplelight::storage::external_build::force_external_build(); }
        // Task #73: `--orders=4` (the default) keeps SPO, PSO, POS and OSP (an RDFSNAP6 base, external builder only);
        // SOP and OPS are then served from them. `--orders=6` keeps all six (RDFSNAP4/5, readable by older binaries).
        if let Some(value) = arg.strip_prefix("--orders=") {
            use triplelight::storage::{ALL_ORDERS, REQUIRED_ORDERS, external_build};
            let orders = match value { "4" => REQUIRED_ORDERS, "6" => ALL_ORDERS, _ => { eprintln!("--orders must be 4 or 6"); std::process::exit(2) } };
            external_build::set_kept_orders(orders).expect("order set");
            if orders != ALL_ORDERS { external_build::force_external_build() }
        }
        let value=arg.strip_prefix("--build-memory-mb=").or_else(|| (arg == "--build-memory-mb").then(|| args.get(i+1).map(String::as_str)).flatten());
        if arg == "--build-memory-mb" && value.is_none() { eprintln!("--build-memory-mb requires a positive integer"); std::process::exit(2); }
        if let Some(value)=value { let n=value.parse::<usize>().ok().filter(|n|*n>0).unwrap_or_else(|| { eprintln!("--build-memory-mb requires a positive integer"); std::process::exit(2) }); triplelight::storage::external_build::set_build_budget_mb(n).expect("build budget"); }
    }
    for (i, arg) in args.iter().enumerate() {
        let value = arg.strip_prefix("--memory-mb=").or_else(|| (arg == "--memory-mb").then(|| args.get(i + 1).map(String::as_str)).flatten());
        if arg == "--memory-mb" && value.is_none() { eprintln!("--memory-mb requires a positive integer"); std::process::exit(2); }
        if let Some(value) = value {
            let parsed = value.parse::<usize>().ok().filter(|n| *n > 0).unwrap_or_else(|| { eprintln!("--memory-mb requires a positive integer"); std::process::exit(2) });
            triplelight::storage::process_limit::set_memory_limit_mb(parsed).expect("memory limit");
        }
    }
    for (i, arg) in args.iter().enumerate() {
        let value = arg.strip_prefix("--cache-mb=").or_else(|| (arg == "--cache-mb").then(|| args.get(i + 1).map(String::as_str)).flatten());
        if arg == "--cache-mb" && value.is_none() { eprintln!("--cache-mb requires a positive integer"); std::process::exit(2); }
        if let Some(value) = value {
            let parsed = value.parse::<usize>().ok().filter(|n| *n > 0).unwrap_or_else(|| { eprintln!("--cache-mb requires a positive integer"); std::process::exit(2) });
            triplelight::storage::disk_index::set_cache_budget_mb(parsed).expect("cache budget");
        }
    }
    // A bad serving switch stops the process here, before any store opens, in every subcommand.
    #[cfg(unix)]
    if let Err(why) = triplelight::storage::derived_by_setting() { eprintln!("{why}"); std::process::exit(2) }
    #[cfg(unix)]
    if let Err(why) = triplelight::storage::derived_paths::setting() { eprintln!("{why}"); std::process::exit(2) }

    match args.get(1).map(String::as_str) {
        Some("verify") => {
            if args.len() != 3 { eprintln!("usage: triplelight verify <directory>"); std::process::exit(2); }
            let result=DiskSnapshot::open(&args[2]).and_then(|s|s.verify());
            if let Err(e)=result { eprintln!("verification failed: {e}"); std::process::exit(1); }
            println!("snapshot verified");
            // File sizes, so a receipt shows what each order and the dictionary cost (task #73).
            let mut files: Vec<_> = std::fs::read_dir(&args[2]).expect("read snapshot directory").filter_map(Result::ok)
                .filter_map(|e| Some((e.file_name().into_string().ok()?, e.metadata().ok()?.len()))).collect();
            files.sort();
            for (name, bytes) in files { println!("{name} {bytes} bytes") }
        }
        Some("build-disk") => {
            if args.iter().skip(2).any(|arg| arg == "--help" || arg == "-h") {
                println!("usage: triplelight build-disk <source.nt|source.ttl> <new-directory> [--parallel-load=N] [--build-memory-mb=N] [--build-external] [--orders=4|6] [--wide-tables]\n\
                    --parallel-load=N  Ingestion workers; defaults to available cores, 1 forces serial.\n\
                    External N-Triples parsing uses at most 8 workers and 3 index builders.\n\
                    --build-memory-mb=N  Advisory strategy/run-buffer target, not a process RSS limit.\n\
                    Temporary files, caches, allocator overhead and concurrent work add memory.\n\
                    --build-external  Force the scratch-backed N-Triples builder.\n\
                    --orders=4|6  Index orders to build. 4 (default, N-Triples only) keeps SPO, PSO, POS and OSP and serves\n\
                    SOP and OPS from them; 6 keeps all six, a layout older versions can open. Turtle always builds six.\n\
                    --wide-tables  Materialize the optional tables.v1 sidecar after building the store.");
                return;
            }
            if args.len() < 4 || args.iter().any(|a| a == "--disk") {
                eprintln!("usage: triplelight build-disk <source.nt|source.ttl> <new-directory> [--parallel-load=N]");
                std::process::exit(2);
            }
            if args[2].ends_with(".ttl") {
                // Turtle takes the in-memory path, which writes all six orders, so a smaller order set can't be honoured.
                if args.iter().any(|a| a.starts_with("--orders=") && a != "--orders=6") {
                    eprintln!("--orders=4 needs N-Triples input; Turtle builds keep all six orders");
                    std::process::exit(2);
                }
                let Backend::Memory(source) = load(&args[2], &args) else { unreachable!() };
                DiskSnapshot::create(&args[3], &source).expect("create disk snapshot");
            } else {
                let workers = args.iter().find_map(|arg| arg.strip_prefix("--parallel-load="))
                    .map(|v| v.parse::<usize>().expect("parallel-load requires a nonzero integer"))
                    .unwrap_or_else(|| std::thread::available_parallelism().map_or(1, |n| n.get()));
                triplelight::storage::build_disk_snapshot_with_workers(&args[3], Some(std::path::Path::new(&args[2])), workers).expect("create disk snapshot");
            }
            if args.iter().any(|a| a == "--wide-tables") { build_wide_sidecar(&args[3]); }
        }
        Some("table-index") => {
            if args.len() != 3 { eprintln!("usage: triplelight table-index <existing-store-directory>"); std::process::exit(2); }
            build_wide_sidecar(&args[2]);
        }
        Some("query") => {
            let path = &args[2];
            let opts = Options { entailment: entailment_arg(&args), ..Default::default() };
            #[cfg(unix)]
            if !args.iter().any(|a| a == "--disk") && (path.ends_with(".trig") || path.ends_with(".nq")) {
                let db = triplelight::embedded::Database::in_memory();
                if let Err(e) = db.load(path) {
                    eprintln!("error: {e}");
                    std::process::exit(1);
                }
                print_query(|| db.query_with_entailment(&args[3], opts.entailment));
                return;
            }
            let snap = load(path, &args);
            print_query(|| query_with(&snap, &args[3], &opts));
        }
        Some("text-index") => {
            let usage = || -> ! {
                eprintln!("usage: triplelight text-index <store-directory> [--build-memory-mb=N]");
                std::process::exit(2)
            };
            let [_, _, directory, rest @ ..] = args.as_slice() else { usage(); };
            let value = match rest {
                [] => "128",
                [arg] => arg.strip_prefix("--build-memory-mb=").unwrap_or_else(|| usage()),
                [flag, value] if flag == "--build-memory-mb" => value,
                _ => usage(),
            };
            let memory_mb = value.parse::<usize>().unwrap_or_else(|_| usage());
            let directory = std::path::Path::new(directory);
            if !directory.join("CURRENT").is_file() {
                eprintln!("text-index requires an existing disk store");
                std::process::exit(2);
            }
            let result = triplelight::store::Store::open_with(
                directory, None, Box::new(triplelight::storage::DiskBase { workers: 1 }),
            ).and_then(|store| DiskSnapshot::build_text_index(&store, memory_mb));
            match result {
                Ok(tokens) => println!("indexed {tokens} distinct tokens"),
                Err(e) => { eprintln!("text index build failed: {e}"); std::process::exit(1); }
            }
        }
        Some("explain") => {
            let [_, _, data, query, ..] = args.as_slice() else {
                eprintln!("usage: triplelight explain <data> <sparql> [--entailment=simple|rdfs]");
                std::process::exit(2);
            };
            let snap = load(data, &args);
            let opts = Options { entailment: entailment_arg(&args), ..Default::default() };
            match triplelight::exec::plan_trace::explain(&snap, query, &opts) {
                Ok(report) => print!("{report}"),
                Err(e) => { eprintln!("error: {e}"); std::process::exit(1) }
            }
        }
        #[cfg(feature = "shacl")]
        Some("validate") => {
            // SHACL Core (#108). Exit status: 0 the data conforms, 1 it does not (the report says why), 2 usage or I/O,
            // 3 a syntax error in either document, 4 shapes SHACL rejects or this build does not support.
            let [data, shapes] = [args.get(2), args.get(3)].map(|p| p.cloned().unwrap_or_else(|| {
                eprintln!("usage: triplelight validate <data.nt|.ttl> <shapes.ttl|.nt>"); std::process::exit(2)
            }));
            let read = |path: &str| std::fs::read(path).unwrap_or_else(|e| { eprintln!("{path}: {e}"); std::process::exit(2) });
            let format = |path: &str| if path.ends_with(".nt") { triplelight::rdf::Format::NTriples } else { triplelight::rdf::Format::Turtle };
            match triplelight::shacl::validate_documents(&read(&data), format(&data), &read(&shapes), format(&shapes)) {
                Ok(report) => {
                    for t in report.to_triples() { println!("{t} .") }
                    std::process::exit(if report.conforms { 0 } else { 1 })
                }
                Err(e @ triplelight::shacl::DocumentError::Syntax { .. }) => { eprintln!("error: {e}"); std::process::exit(3) }
                Err(e) => { eprintln!("error: {e}"); std::process::exit(4) }
            }
        }
        #[cfg(not(feature = "shacl"))]
        Some("validate") => {
            eprintln!("error: SHACL validation requires the shacl Cargo feature");
            std::process::exit(4);
        }
        Some("stress-commit") => {
            // Test helper: commit one triple per transaction and report each acknowledgement.
            let store = triplelight::store::Store::open(&args[2], None, 1).expect("open store");
            let n: u64 = args[3].parse().unwrap();
            for i in 0..n {
                let t = triplelight_rdf::Triple::new(triplelight_rdf::NamedNode::new_unchecked(format!("http://ex/{i}")),
                    triplelight_rdf::NamedNode::new_unchecked("http://ex/100"), triplelight_rdf::NamedNode::new_unchecked(format!("http://ex/{}", i + 1)));
                store.commit(&[(triplelight::store::Change::Insert, t)]).expect("commit");
                println!("acked {i}");
            }
        }
        Some(cmd @ ("serve" | "serve-store")) => {
            #[cfg(feature = "server")]
            server::run(cmd, &args);
            #[cfg(not(feature = "server"))]
            {
                eprintln!("`{cmd}` needs the HTTP server, which this build does not include. Rebuild with `cargo build --release --features server`.");
                std::process::exit(2);
            }
        }
        #[cfg(unix)]
        Some("shell") => shell::run(&args[2..]),
        #[cfg(unix)]
        _ => shell::run(&args[1..]),
        #[cfg(not(unix))]
        _ => eprintln!("usage: triplelight query <data> <sparql> [--entailment=simple|rdfs] | triplelight explain <data> <sparql> | triplelight validate <data> <shapes> | triplelight build-disk <source> <dir> | triplelight verify <dir> | triplelight text-index <store-directory>\n\
            with --features server: triplelight serve <data.nt|.ttl> [port] | triplelight serve-store <dir> [port] [--init data.nt] [--read-only]\n\
            --read-only serves an existing store without writing to it (several servers can share one store; a path that is not a store is an error)\n\
            --cache-mb=N bounds one serving base's caches (dictionary and index files together); while a compaction swaps bases the old and new base may hold up to twice that for a moment\n\
            --memory-mb=N is the hard bound on the whole process (default: the cgroup's limit, else half of physical memory); every cache and query charges it"),
    }
}

#[cfg(test)]
mod tests {
    /// The names of the methods declared in `block` (a trait or impl body).
    fn methods(block: &str) -> Vec<&str> {
        block.split("fn ").skip(1).filter_map(|rest| rest.split(['(', '<']).next()).collect()
    }

    /// The body of the first `{ ... }` block after `header` in `source`.
    fn block<'a>(source: &'a str, header: &str) -> &'a str {
        let start = source.find(header).unwrap_or_else(|| panic!("{header} not found"));
        let body = &source[start..];
        let mut depth = 0;
        for (i, c) in body.char_indices() {
            match c {
                '{' => depth += 1,
                '}' => { depth -= 1; if depth == 0 { return &body[..i] } }
                _ => {}
            }
        }
        panic!("{header} is not closed")
    }

    /// A method `Backend` does not forward falls back to the trait default and silently disables what the opened
    /// snapshot provides under `serve --disk` (#210), so every method of both traits must appear in its impls.
    #[test]
    fn backend_forwards_every_trait_method() {
        let traits = include_str!("../../crates/triplelight-core/src/storage.rs");
        let backend = include_str!("triplelight.rs");
        for (name, imp) in [("Dictionary", "impl Dictionary for Backend"), ("Snapshot", "impl Snapshot for Backend")] {
            let declared = methods(block(traits, &format!("pub trait {name}")));
            let forwarded = methods(block(backend, imp));
            assert!(declared.len() > 4, "{name}: parsed only {declared:?}");
            let missing: Vec<_> = declared.iter().filter(|m| !forwarded.contains(m)).collect();
            assert!(missing.is_empty(), "Backend does not forward {name} methods {missing:?}");
        }
    }
}
