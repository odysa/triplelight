//! The optional SPARQL 1.1 HTTP server (`--features server`). TripleLight is an embedded library first; this module
//! is an adapter over the same query API, compiled only when the feature is enabled.
use crate::load;
use std::io::Read;
use std::time::Instant;
use triplelight::count_view_query::{CountViewRoute, RangeCountServing, route as count_view_route, route_parsed as count_view_route_parsed};
use triplelight::exec::{query_with, Entailment, Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, RangeCountProvider, results::{serialize, serialize_ids_v, serialize_csv, serialize_tsv, IdsJsonStream}};
use triplelight::opt::stats::Stats;
use triplelight::storage::Snapshot;
use triplelight::store::StoreUpdate;

/// A request's memory budget from `--query-memory-mb` (`limit`). Default: its own limit, spilling past it, apart from
/// the process budget that holds the caches, so the two can together exceed a hard cap; no flag, no budget.
/// `TRIPLELIGHT_QUERY_BUDGET=pool` also charges every byte to the process budget's operator pool (taking cache bytes
/// back first), so caches and queries share the one limit; a charge neither can give spills or fails instead of
/// running the process out of memory. In that mode every request gets a budget, the flag only narrowing it: with no
/// flag the process budget is the one limit.
fn query_budget(limit: Option<u64>) -> Option<MemoryBudget> {
    static POOL: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    budget_for(limit, *POOL.get_or_init(|| std::env::var("TRIPLELIGHT_QUERY_BUDGET").as_deref() == Ok("pool")))
}
fn budget_for(limit: Option<u64>, pool: bool) -> Option<MemoryBudget> {
    if pool {
        Some(MemoryBudget::in_process(limit.unwrap_or(u64::MAX), &triplelight::storage::process_memory()).with_scratch_dir(MemoryBudget::default_scratch_dir()))
    } else {
        limit.map(MemoryBudget::spilling)
    }
}
#[cfg(test)]
mod query_budget_tests {
    /// Pooled, a request without `--query-memory-mb` still gets a budget, bounded by the process budget alone; the
    /// default keeps today's behaviour (no flag, no budget; a flag, its own spilling limit).
    #[test]
    fn a_pooled_request_always_has_a_budget() {
        let pooled = super::budget_for(None, true).expect("pooled requests are always budgeted");
        assert_eq!(pooled.limit(), u64::MAX);
        assert!(pooled.scratch_dir().is_some(), "and may spill");
        assert_eq!(super::budget_for(Some(1 << 20), true).map(|b| b.limit()), Some(1 << 20));
        assert!(super::budget_for(None, false).is_none());
        assert_eq!(super::budget_for(Some(1 << 20), false).map(|b| b.limit()), Some(1 << 20));
    }
}
fn decode(s: &str) -> String {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        match b[i] {
            b'+' => out.push(b' '),
            b'%' if i + 2 < b.len() => {
                if let Some(v) = s.get(i + 1..i + 3).and_then(|hex| u8::from_str_radix(hex, 16).ok()) { out.push(v); i += 2 } else { out.push(b'%') }
            }
            c => out.push(c),
        }
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn form_param(body: &str, key: &str) -> Option<String> {
    body.split('&').find_map(|kv| { let (k, v) = kv.split_once('=')?; (k == key).then(|| decode(v)) })
}
/// A request's entailment regime (#108): `entailment=simple|rdfs` in the URL or the form body, else the server's
/// `--entailment=` default. A SPARQL query body has no form fields, so only the URL counts then.
fn request_entailment(url: &str, form: Option<&str>, default: Entailment) -> Result<Entailment, String> {
    let named = url.split_once('?').and_then(|(_, qs)| form_param(qs, "entailment")).or_else(|| form.and_then(|b| form_param(b, "entailment")));
    match named.as_deref() {
        None => Ok(default),
        Some("simple") => Ok(Entailment::Simple),
        Some("rdfs") => Ok(Entailment::Rdfs),
        Some(other) => Err(format!("entailment must be simple or rdfs, not {other:?}")),
    }
}

/// `--query-timeout=<seconds>`: each query request stops with HTTP 503 once it has run that long (#110). None: no limit.
fn query_timeout(args: &[String]) -> Option<std::time::Duration> {
    let v = args.iter().find_map(|a| a.strip_prefix("--query-timeout="))?;
    match v.parse::<f64>() {
        Ok(s) if s > 0.0 && s.is_finite() => Some(std::time::Duration::from_secs_f64(s)),
        _ => { eprintln!("--query-timeout must be a positive number of seconds, not {v:?}"); std::process::exit(2) }
    }
}

/// `--query-memory-mb=<n>`: each query request gets a working-memory budget of that size and fails with HTTP 503 instead
/// of growing past it (#110). None: unbounded. Under a budget, a GROUP BY whose input does not fit spills it to
/// `TRIPLELIGHT_SCRATCH_DIR` (else the system temporary directory) instead of failing (#111); `spill_bytes=` on the
/// `TRIPLELIGHT_TRACE_PHASES` line shows how much it wrote. Point the variable at a local disk with room for the largest
/// intermediate result: a tmpfs is charged to memory.
/// Removes spill directories a killed server left in the scratch directory (#111): nobody holds their locks any more.
/// Run once at startup by a server with a query memory budget, the only kind that spills.
fn sweep_stale_spills() {
    let (scratch, removed) = triplelight::exec::sweep_default_spills();
    match removed {
        Ok(0) => {}
        Ok(n) => eprintln!("removed {n} stale spill directories from {}", scratch.display()),
        Err(e) => eprintln!("could not sweep stale spill directories in {}: {e}", scratch.display()),
    }
}

/// `--count-view=<id>=<file.rq>` (repeatable): a declared count view (#192), registered from the query in the file.
/// None without any. A declaration that does not parse or register stops the server, naming it.
fn declared_views(args: &[String]) -> Option<std::sync::Arc<triplelight::count_views::DeclaredViews>> {
    let mut registry = triplelight::sparql::count_view::CountViewRegistry::default();
    let mut any = false;
    for spec in args.iter().filter_map(|a| a.strip_prefix("--count-view=")) {
        let fail = |why: String| -> ! { eprintln!("--count-view={spec}: {why}"); std::process::exit(2) };
        let (id, file) = spec.split_once('=').unwrap_or_else(|| fail("expected <id>=<file.rq>".into()));
        let query = std::fs::read_to_string(file).unwrap_or_else(|e| fail(format!("cannot read {file}: {e}")));
        registry.register(id, &query).unwrap_or_else(|e| fail(e));
        any = true;
    }
    // V2 is a distinct declaration contract: first GROUP BY key R, second X,
    // one bag COUNT(*). Keeping the flag separate prevents a v1 declaration
    // from silently changing format or matcher scope.
    for spec in args.iter().filter_map(|a| a.strip_prefix("--range-count-view=")) {
        let fail = |why: String| -> ! { eprintln!("--range-count-view={spec}: {why}"); std::process::exit(2) };
        let (id, file) = spec.split_once('=').unwrap_or_else(|| fail("expected <id>=<file.rq>".into()));
        let query = std::fs::read_to_string(file).unwrap_or_else(|e| fail(format!("cannot read {file}: {e}")));
        registry.register_range(id, &query).unwrap_or_else(|e| fail(e));
        any = true;
    }
    // The server's default graph is the store's own default graph, never the union of its named graphs.
    any.then(|| triplelight::count_views::DeclaredViews::new(registry, false))
}

/// A paired plain arm keeps declarations and persisted files but skips their query path.
fn views_enabled() -> bool {
    match std::env::var("TRIPLELIGHT_VIEWS") {
        Ok(value) if value == "off" => false,
        Ok(value) if value == "on" => true,
        Err(std::env::VarError::NotPresent) => true,
        Ok(other) => { eprintln!("TRIPLELIGHT_VIEWS must be on or off, not {other:?}"); std::process::exit(2) }
        Err(e) => { eprintln!("TRIPLELIGHT_VIEWS is invalid: {e}"); std::process::exit(2) }
    }
}

/// The memory policy (`TRIPLELIGHT_MEMORY_POLICY`, the lifecycle ablation's arm), checked and logged before a store
/// opens, with the limit and the caches' share in bytes, so a run's log names its arm and split and a bad setting
/// exits before any work. `--memory-mb` and `--cache-mb` are applied before this.
fn log_memory_policy() {
    let policy = triplelight::storage::memory_manager::Policy::try_from_env().unwrap_or_else(|why| { eprintln!("{why}"); std::process::exit(2) });
    // A serving switch (W9's diagnostic arm), so it goes in the run's log beside the policy.
    let derived = triplelight::storage::derived_by_setting().unwrap_or_else(|why| { eprintln!("{why}"); std::process::exit(2) });
    eprintln!("derived orders by setting: {}", if derived.is_empty() { "none".to_string() } else { format!("{derived:?}").to_lowercase() });
    let classes = triplelight::storage::derived_paths::setting().unwrap_or_else(|why| { eprintln!("{why}"); std::process::exit(2) });
    eprintln!("derived path classes: {}", if classes { "on" } else { "off" });
    let memory = triplelight::storage::process_memory();
    let cache = memory.fixed_cache().unwrap_or_else(triplelight::storage::disk_index::cache_budget_bytes);
    eprintln!("memory policy: {} limit={} cache={cache}", policy.name(), memory.limit());
}

/// `GET /io-stats`: cumulative storage reads (`pread` calls and bytes, index and dictionary blocks) and blocks evicted
/// from the block and dictionary caches since the server started. Always on and trace-free, so a client can diff it
/// around a streamed request to get the bytes that request read and the cache it displaced.
fn io_stats() -> tiny_http::Response<std::io::Cursor<Vec<u8>>> {
    let [preads, pread_bytes, evictions] = triplelight::storage::disk_index::io_totals();
    tiny_http::Response::from_string(format!("{{\"pread_calls\":{preads},\"pread_bytes\":{pread_bytes},\"evicted_blocks\":{evictions}}}"))
        .with_header(tiny_http::Header::from_bytes("Content-Type", "application/json").unwrap())
}

/// Logs resident bytes held past the limit (or the fixed split) whenever that count has grown, so a receipt shows it.
fn report_forced_resident() {
    static REPORTED: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
    let now = triplelight::storage::process_memory().forced_resident();
    if now > REPORTED.fetch_max(now, std::sync::atomic::Ordering::AcqRel) { eprintln!("memory forced_resident_bytes={now}") }
}

fn query_memory(args: &[String]) -> Option<u64> {
    let v = args.iter().find_map(|a| a.strip_prefix("--query-memory-mb="))?;
    match v.parse::<u64>() {
        Ok(n) if n > 0 => Some(n << 20),
        _ => { eprintln!("--query-memory-mb must be a positive integer, not {v:?}"); std::process::exit(2) }
    }
}

/// Result format chosen from the `Accept` header: the first of SPARQL JSON, TSV and CSV that it names (JSON when none).
/// Boolean and graph results have no CSV or TSV form and are always answered in their own format.
#[derive(Clone, Copy, PartialEq)]
enum Format { Json, Tsv, Csv }

fn format_from_accept(accept: &str) -> Format {
    // RFC 9110 content negotiation over the three formats we write: whole media types only (parameters other than `q` are
    // ignored), the highest `q` wins, `q=0` means "not acceptable", ties go to the earlier entry, and anything else
    // (no header, `*/*`, a type we don't write) falls back to SPARQL JSON.
    let mut best: Option<(f32, Format)> = None;
    for item in accept.split(',') {
        let mut parts = item.split(';');
        let media = parts.next().unwrap_or("").trim().to_ascii_lowercase();
        let fmt = match media.as_str() {
            "application/sparql-results+json" | "application/json" => Format::Json,
            "text/tab-separated-values" => Format::Tsv,
            "text/csv" => Format::Csv,
            _ => continue,
        };
        let q = parts.find_map(|p| p.trim().strip_prefix("q=").or_else(|| p.trim().strip_prefix("Q=")).and_then(|v| v.trim().parse::<f32>().ok())).unwrap_or(1.0);
        if q > 0.0 && best.is_none_or(|(bq, _)| q > bq) { best = Some((q, fmt)); }
    }
    best.map_or(Format::Json, |(_, f)| f)
}

fn accept_of(req: &tiny_http::Request) -> Format {
    format_from_accept(&req.headers().iter().find(|h| h.field.equiv("Accept")).map(|h| h.value.as_str().to_string()).unwrap_or_default())
}

type Resp = tiny_http::Response<std::io::Cursor<Vec<u8>>>;

/// An answer to one query: a whole response, or (for SPARQL JSON over id rows) a body that is serialized window by window
/// while it is read, so the first bytes leave before the rest of the rows are decoded and the body is never held whole.
enum Reply<'a> { Whole(Resp, usize), Stream(tiny_http::Response<Box<dyn Read + 'a>>, usize) }

/// Bounded completion record, written only after `respond` has consumed the
/// body. A response header is too early to prove that a streamed request hit.
fn range_completion_line(request_id: &str, routes: &str, rows: usize, sent: bool) -> String {
    let routes = if routes.len() <= 512 { routes } else { "overflow" };
    let rows_sent = if sent { rows.to_string() } else { "unknown".into() };
    format!("range_view_completion request_id={request_id} routes={routes} rows_sent={rows_sent} status={}",
        if sent { "complete" } else { "send_error" })
}

#[cfg(test)]
mod range_completion_tests {
    use super::*;
    use std::cell::RefCell;

    /// The first body byte has already left when the route changes. The
    /// completion line must read the final state after the body is drained.
    #[test]
    fn late_fallback_after_stream_start_is_in_the_completion_receipt() {
        struct LateBody<'a> { route: &'a RefCell<String>, calls: usize }
        impl Read for LateBody<'_> {
            fn read(&mut self, out: &mut [u8]) -> std::io::Result<usize> {
                if out.is_empty() { return Ok(0) }
                if self.calls == 2 { self.route.replace("reviews:refused:view_read_failed".into()); }
                self.calls += 1;
                if self.calls > 3 { return Ok(0) }
                out[0] = b'x';
                Ok(1)
            }
        }
        let route = RefCell::new("reviews:hit".to_string());
        let early_header = route.borrow().clone();
        let mut body = LateBody { route: &route, calls: 0 };
        let mut drained = Vec::new();
        body.read_to_end(&mut drained).unwrap();
        assert_eq!(drained.len(), 3);
        assert_eq!(early_header, "reviews:hit");
        let line = range_completion_line("q3_r1_on_1", &route.borrow(), 1, true);
        assert!(line.contains("routes=reviews:refused:view_read_failed"), "{line}");
        assert!(line.contains("rows_sent=1 status=complete"), "{line}");
    }

    #[test]
    fn query_with_no_eligible_subtree_has_one_empty_route_completion() {
        let dir = std::env::temp_dir().join(format!("tl-empty-range-receipt-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = triplelight::store::Store::open_with(&dir, None,
            Box::new(triplelight::storage::DiskBase { workers: 1 })).unwrap();
        let snapshot = store.snapshot();
        let mut registry = triplelight::sparql::count_view::CountViewRegistry::default();
        registry.register_range("reviews", "SELECT ?date ?product (COUNT(*) AS ?n) WHERE { ?review <urn:reviewFor> ?product . ?review <urn:date> ?date . } GROUP BY ?date ?product").unwrap();
        let provider = RangeCountServing::new(&store, &snapshot, &registry, Entailment::Simple, true);
        let options = Options { range_count_provider: Some(&provider as &dyn RangeCountProvider), ..Options::default() };
        let result = query_with(&*snapshot, "SELECT ?s WHERE { ?s <urn:other> ?o }", &options).unwrap();
        let rows = match result { QueryResult::Solutions { rows, .. } => rows.len(), other => panic!("expected solutions: {other:?}") };
        let routes = provider.receipt();
        assert!(routes.is_empty(), "matcher-ineligible query recorded a route: {routes}");
        let line = range_completion_line("ordinary_1", &routes, rows, true);
        assert_eq!(line, "range_view_completion request_id=ordinary_1 routes= rows_sent=0 status=complete");
        drop(provider);
        drop(snapshot);
        drop(store);
        std::fs::remove_dir_all(dir).unwrap();
    }
}

/// The body of a streamed JSON answer. `read` serializes the next window when the previous one is sent; an error ends the
/// body without its closing braces, so the body is invalid JSON: a client sees a truncated answer, never a wrong one. (tiny_http still writes the
/// chunked encoding's final `0` chunk when the reader returns an error, so the missing `]}}` is what protects the client, not a broken framing.)
struct JsonBody<'a, S: triplelight::storage::Snapshot> {
    stream: IdsJsonStream<triplelight::exec::IdSolutions>,
    snap: &'a S,
    buf: Vec<u8>,
    pos: usize,
}

impl<S: triplelight::storage::Snapshot> Read for JsonBody<'_, S> {
    fn read(&mut self, out: &mut [u8]) -> std::io::Result<usize> {
        while self.pos == self.buf.len() {
            match self.stream.next_piece(self.snap) {
                Ok(Some(piece)) => { self.buf = piece.into_bytes(); self.pos = 0 }
                Ok(None) => return Ok(0),
                Err(e) => { eprintln!("streamed answer failed after its first window: {e}"); return Err(std::io::Error::other(e)) }
            }
        }
        let n = out.len().min(self.buf.len() - self.pos);
        out[..n].copy_from_slice(&self.buf[self.pos..self.pos + n]);
        self.pos += n;
        Ok(n)
    }
}

fn error_code(kind: QueryErrorKind) -> u16 { match kind { QueryErrorKind::Syntax => 400, QueryErrorKind::Unsupported => 501, QueryErrorKind::Storage => 500, QueryErrorKind::GraphState => 400, QueryErrorKind::Cancelled | QueryErrorKind::Timeout | QueryErrorKind::ResourceLimit => 503 } }

/// A runtime explanation, requested explicitly with a raw SPARQL query body.
fn explain<S: triplelight::storage::Snapshot>(req: &mut tiny_http::Request, snap: &S, opts: Options<'_>, timeout: Option<std::time::Duration>, memory: Option<u64>, view: Option<&dyn Fn(&str, Entailment) -> CountViewRoute>) -> Resp {
    // Planning can touch derived orders: counted as a request in flight, so a path-class line it overlaps is rejected.
    let _in_flight = triplelight::storage::derived_paths::enter();
    let reply = |body, code| tiny_http::Response::from_string(body).with_status_code(code);
    if req.method() != &tiny_http::Method::Post {
        return reply("use POST with a SPARQL query body".to_string(), 405)
            .with_header(tiny_http::Header::from_bytes("Allow", "POST").unwrap());
    }
    if !req.headers().iter().any(|h| h.field.equiv("Content-Type")
        && h.value.as_str().split(';').next().is_some_and(|media| media.trim().eq_ignore_ascii_case("application/sparql-query"))) {
        return reply("expected application/sparql-query".to_string(), 415);
    }
    let entailment = match request_entailment(req.url(), None, opts.entailment) {
        Ok(value) => value,
        Err(e) => return reply(e, 400),
    };
    let query = match read_body(req.as_reader(), MAX_QUERY_BYTES) {
        Ok(query) => query,
        Err(e) => { let (text, status) = body_refusal(e, "query too large"); return reply(text, status) }
    };
    let interrupt = timeout.map(Interrupt::with_timeout);
    let budget = query_budget(memory);
    let opts = Options { entailment, interrupt: interrupt.as_ref(), memory_budget: budget.as_ref(), ..opts };
    let route = view.map(|inspect| inspect(&query, entailment));
    if let Some(reason) = interrupt.as_ref().and_then(Interrupt::stop_reason) {
        return reply(if reason == QueryErrorKind::Timeout { "query timed out" } else { "query cancelled" }.into(), 503);
    }
    if let Some(route @ CountViewRoute::Served { .. }) = &route {
        return reply(format!("Observed operator tree\n- declared count view\n{}\n", route.receipt()), 200);
    }
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| triplelight::exec::plan_trace::explain(snap, &query, &opts))) {
        Ok(Ok(report)) => reply(match route { Some(route) => format!("{}\n{report}", route.receipt()), None => report }, 200),
        Ok(Err(e)) => reply(e.to_string(), error_code(e.kind)),
        Err(_) => reply("query explanation failed".to_string(), 500),
    }
}

/// One SPARQL query against a snapshot, as an HTTP response. Errors: 400 (bad query), 501 (unsupported), 500 (storage);
/// never an empty result in place of a failure.
fn answer<'a, S: triplelight::storage::Snapshot>(snap: &'a S, q: &str, request_id: &str, opts: &Options<'_>, fmt: Format, view: Option<&dyn Fn(&triplelight::sparql::Query) -> CountViewRoute>) -> Reply<'a> {
    let before = triplelight::storage::disk_index::cache_trace_enabled().then(|| { triplelight::storage::disk_index::take_probe_trace(); triplelight::storage::disk_index::take_memo_hits(); triplelight::storage::disk_index::take_room_trace(); triplelight::storage::disk_index::take_tier_trace(); triplelight::storage::disk_index::cache_trace_snapshot() });
    let phases = triplelight::exec::phase::enabled().then(|| { triplelight::exec::phase::take(); triplelight::exec::phase::take_ranges(); Instant::now() });
    let exec_done = std::cell::Cell::new(None::<Instant>);
    let shape = std::cell::Cell::new((0usize, 0usize));
    let derived = triplelight::storage::derived_trace::enabled().then(|| { triplelight::storage::derived_trace::take(); Instant::now() });
    // Path classes (W9): drop what came before this request, and report this request's at its end. The guard keeps
    // the requests-in-flight count exact on every exit path.
    let in_flight = std::cell::Cell::new(Some(triplelight::storage::derived_paths::enter()));
    triplelight::storage::derived_paths::take();
    let head = log_head(q);
    let query_head = format!("request_id={request_id} query={head:?}");
    let response = (|| { match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let Some(inspect) = view else { return query_with(snap, q, opts) };
        let parsed = triplelight::exec::parse_query(q)?;
        if let Some(answer) = inspect(&parsed).answer(opts.raw_ids) {
            if let Some(reason) = opts.interrupt.and_then(Interrupt::stop_reason) {
                return Err(triplelight::exec::QueryError::new(reason, if reason == QueryErrorKind::Timeout { "query timed out" } else { "query cancelled" }));
            }
            return Ok(answer)
        }
        triplelight::exec::query_parsed_with(snap, &parsed, opts)
    })) {
        Ok(Ok(r)) => {
            exec_done.set(Some(Instant::now()));
            shape.set(match &r {
                QueryResult::Ids(sol) => (sol.rows, sol.vars.len()),
                QueryResult::Solutions { vars, rows } => (rows.len(), vars.len()),
                QueryResult::Boolean(_) => (1, 0),
                QueryResult::Graph(rows) => (rows.len(), 0),
            });
            // SPARQL JSON over id rows streams, unless a trace is on: the traces time the whole output, which a stream
            // spreads over the socket writes.
            let streaming = before.is_none() && phases.is_none() && derived.is_none();
            let (ct, b) = match r {
                QueryResult::Ids(sol) if streaming => {
                    // The head and the first window are produced before the status line, so a dictionary failure there
                    // still answers 500. A failure after that ends the body early (see `JsonBody`).
                    let mut stream = IdsJsonStream::new(sol, snap.has_rdf12_terms());
                    let mut first = String::new();
                    for _ in 0..2 {
                        match stream.next_piece(snap) {
                            Ok(Some(piece)) => first.push_str(&piece),
                            Ok(None) => break,
                            Err(e) => return Reply::Whole(tiny_http::Response::from_string(format!("storage error: {e}")).with_status_code(500), 0),
                        }
                    }
                    // The stream pulls derived rows after `answer` returns: its body holds the request's guard and logs
                    // the classes when it is done.
                    let body: Box<dyn Read + 'a> = Box::new(ClassedBody {
                        body: JsonBody { stream, snap, buf: first.into_bytes(), pos: 0 },
                        in_flight: in_flight.take(),
                        head: query_head.clone(),
                    });
                    let header = tiny_http::Header::from_bytes("Content-Type", "application/sparql-results+json").unwrap();
                    return Reply::Stream(tiny_http::Response::new(tiny_http::StatusCode(200), vec![header], body, None, None), shape.get().0);
                }
                QueryResult::Ids(sol) => match serialize_ids_v(&sol, snap, snap.has_rdf12_terms()) {
                    Ok(b) => ("application/sparql-results+json", b),
                    Err(e) => return Reply::Whole(tiny_http::Response::from_string(format!("storage error: {e}")).with_status_code(500), 0),
                },
                r => match fmt {
                    Format::Tsv => serialize_tsv(&r).unwrap_or_else(|| serialize(&r)),
                    Format::Csv => serialize_csv(&r).unwrap_or_else(|| serialize(&r)),
                    Format::Json => serialize(&r),
                },
            };
            Reply::Whole(tiny_http::Response::from_string(b).with_header(tiny_http::Header::from_bytes("Content-Type", ct).unwrap()), shape.get().0)
        }
        Ok(Err(e)) => Reply::Whole(tiny_http::Response::from_string(e.to_string()).with_status_code(error_code(e.kind)), 0),
        Err(e) => {
            let msg = e.downcast_ref::<String>().cloned().or_else(|| e.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default();
            let code = if msg.contains("not supported") { 501 } else { 500 };
            Reply::Whole(tiny_http::Response::from_string(msg).with_status_code(code), 0)
        }
    } })();
    if let Some(before) = before {
        let after = triplelight::storage::disk_index::cache_trace_snapshot();
        for (i,name) in ["spo","sop","pso","pos","osp","ops","dictionary.term","dictionary.id","quads"].iter().enumerate() {
            let d: Vec<u64> = (0..5).map(|j|after[i][j].saturating_sub(before[i][j])).collect();
            eprintln!("block_cache {name} hits={} misses={} pread_calls={} pread_bytes={} evictions={}",d[0],d[1],d[2],d[3],d[4]);
        }
        // Process-wide counters, reset at request entry: exact for one request at a time, like the cache lines above.
        let memo = triplelight::storage::disk_index::take_memo_hits();
        eprintln!("block_cache_memo_hits spo={} sop={} pso={} pos={} osp={} ops={} quads={}", memo[0], memo[1], memo[2], memo[3], memo[4], memo[5], memo[8]);
        let resident = triplelight::storage::disk_index::cache_resident_bytes();
        eprintln!("block_cache_resident_mb spo={} sop={} pso={} pos={} osp={} ops={} quads={}", resident[0] >> 20, resident[1] >> 20, resident[2] >> 20, resident[3] >> 20, resident[4] >> 20, resident[5] >> 20, resident[8] >> 20);
        let [same, gallop, full] = triplelight::storage::disk_index::take_probe_trace();
        eprintln!("probe_trace same_block={same} gallop={gallop} full={full}");
        let [room_calls, room_steps, local_evictions] = triplelight::storage::disk_index::take_room_trace();
        eprintln!("block_cache_room global_calls={room_calls} global_steps={room_steps} local_evictions={local_evictions}");
        let memory = triplelight::storage::process_memory();
        let cache_limit = triplelight::storage::disk_index::cache_budget_bytes();
        eprintln!("memory_budget cache_bytes={} resident_bytes={} total_bytes={} cache_limit_bytes={cache_limit}",
            memory.used(triplelight::storage::memory_manager::Pool::Cache), memory.used(triplelight::storage::memory_manager::Pool::Resident), memory.total());
        let [ehits, promotions, demotions] = triplelight::storage::disk_index::take_tier_trace();
        let decoded = triplelight::storage::disk_index::cache_resident_decoded_bytes();
        for (i, name) in ["spo", "sop", "pso", "pos", "osp", "ops"].iter().enumerate() {
            if ehits[i] + promotions[i] + demotions[i] > 0 || decoded[i] > 0 {
                eprintln!("block_cache_tier {name} e_hits={} promotions={} demotions={} decoded_mb={}", ehits[i], promotions[i], demotions[i], decoded[i] >> 20);
            }
        }
    }
    if let Some(t0) = phases {
        let end = Instant::now();
        let [parse, bgp, group, count, sort, filter, extend, join] = triplelight::exec::phase::take();
        let ranges = triplelight::exec::phase::take_ranges();
        let [index_read, dict_read] = triplelight::storage::disk_index::take_read_share();
        let spilled = triplelight::exec::phase::take_spilled();
        let exec_us = exec_done.get().map_or(0, |e| (e - t0).as_micros());
        let output_us = exec_done.get().map_or(0, |e| (end - e).as_micros());
        let (rows, cols) = shape.get();
        let head = log_head(q);
        eprintln!("phase_trace total_us={} parse_us={parse} bgp_us={bgp} group_us={group} count_us={count} sort_us={sort} index_read_us={index_read} dict_read_us={dict_read} filter_us={filter} extend_us={extend} join_us={join} spill_bytes={spilled} exec_us={exec_us} output_us={output_us} rows={rows} cols={cols} range_pushdown={ranges} query={head:?}", (end - t0).as_micros());
    }
    if let Some(t) = derived {
        let head = log_head(q);
        eprintln!("derived_trace ms={:.3} {} query={head:?}", t.elapsed().as_secs_f64() * 1e3, triplelight::storage::derived_trace::take());
    }
    // A whole reply is done: log its classes here (a streamed one logs from its body).
    if let Some(guard) = in_flight.take() { log_derived_paths(&query_head); drop(guard) }
    response
}

/// The client's `X-TripleLight-Request-Id` (up to 64 of `[A-Za-z0-9_-]`), else "unbound": receipt lines carry it.
fn request_id_of(req: &tiny_http::Request) -> String {
    req.headers().iter().find(|h| h.field.equiv("X-TripleLight-Request-Id"))
        .map(|h| h.value.as_str().to_string())
        .filter(|id| !id.is_empty() && id.len() <= 64 && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_'))
        .unwrap_or_else(|| "unbound".into())
}

/// The request's derived-order path classes (W9): one line per request while they are on, `none` if no derived path ran.
fn log_derived_paths(label: &str) {
    if let Some(classes) = triplelight::storage::derived_paths::take_line() { eprintln!("derived_paths {classes} {label}") }
}

/// A streamed answer's body that holds its request's in-flight guard until the stream is done or dropped, then logs
/// the request's path classes: the rows it pulls after `answer` returned are that request's work too.
struct ClassedBody<B: Read> {
    body: B,
    in_flight: Option<triplelight::storage::derived_paths::InFlight>,
    head: String,
}
impl<B: Read> Read for ClassedBody<B> {
    fn read(&mut self, out: &mut [u8]) -> std::io::Result<usize> { self.body.read(out) }
}
impl<B: Read> Drop for ClassedBody<B> {
    fn drop(&mut self) {
        if let Some(guard) = self.in_flight.take() { log_derived_paths(&self.head); drop(guard) }
    }
}

/// `triplelight serve-store <dir> [port] [--init data.nt]`: persistent store. Queries at /sparql, updates at /update
/// (SPARQL 1.1 protocol: `update=` form field or `application/sparql-update` body). An update is acknowledged only
/// after its WAL record is fsynced.
///
/// `--read-only` serves an existing store without writing to it (shared lock, no recovery or cleanup; several such servers can share one store,
/// and a writer is refused while they are up). A path that is not a store is an error, not a new empty store, and `--init` is refused.
fn serve_store(args: &[String], auth: &UpdateAuth) {
    let init = args.iter().position(|a| a == "--init").map(|i| std::path::PathBuf::from(&args[i + 1]));
    let workers = std::thread::available_parallelism().map_or(4, |n| n.get());
    // Every thread that can read a block at once sizes the I/O headroom each base charges inside the memory limit:
    // the Rayon workers, the request threads, the response writer and the spill reader.
    triplelight::storage::set_reading_threads_for_server(workers);
    let ablations = ablations(args);
    let timeout = query_timeout(args);
    let memory = query_memory(args);
    if memory.is_some() { sweep_stale_spills() }
    log_memory_policy();
    let t = Instant::now();
    let disk = args.iter().any(|a| a == "--disk");
    let views = declared_views(args);
    let views_on = views_enabled();
    if views.is_some() && !disk { eprintln!("declared count views require --disk"); std::process::exit(2) }
    let store = if args.iter().any(|a| a == "--read-only") {
        // `--read-only` serves the store without writing to it: a shared lock (any number of readers, no writer), no recovery, no truncation,
        // no cleanup. Several processes can serve one store this way, each with its own cache.
        if init.is_some() { eprintln!("--read-only cannot be combined with --init: a read-only server creates nothing"); std::process::exit(2) }
        let opened = if disk { triplelight::store::Store::open_read_only_with(&args[2], Box::new(triplelight::storage::DiskBase { workers })) }
                     else { triplelight::store::Store::open_read_only(&args[2], workers) };
        Ok(opened.unwrap_or_else(|e| crate::open_failed(&format!("{} read-only", args[2]), &e)))
    } else if disk {
        triplelight::store::Store::open_with(&args[2], init.as_deref(), Box::new(triplelight::storage::DiskBase { workers }))
    } else {
        triplelight::store::Store::open(&args[2], init.as_deref(), workers)
    }.unwrap_or_else(|e| crate::open_failed(&args[2], &e));
    eprintln!("opened {} in {:.2}s ({} pending changes replayed)", args[2], t.elapsed().as_secs_f64(), store.snapshot().delta_len());
    // Declared count views: compaction builds them for every new base; `--build-views` also builds them for the current
    // base now, an explicit administrator build (never implied by a query or a plain start).
    if let Some(views) = &views {
        store.set_view_builder(Some(views.clone()));
        if args.iter().any(|a| a == "--build-views") {
            if args.iter().any(|a| a == "--read-only") { eprintln!("--build-views writes views: not with --read-only"); std::process::exit(2) }
            let t = Instant::now();
            let _in_flight = triplelight::storage::derived_paths::enter();
            store.build_views();
            eprintln!("count views built for the current base in {:.2}s", t.elapsed().as_secs_f64());
        }
    }
    // Statistics describe the base; they plan while the pending changes stay small (`statistics_cover`, #111), and
    // compaction rebuilds them.
    let stats: std::sync::RwLock<Option<(usize, std::sync::Arc<Stats>)>> = std::sync::RwLock::new(None);
    let refresh = |stats: &std::sync::RwLock<Option<(usize, std::sync::Arc<Stats>)>>, snap: &triplelight::store::Overlay| {
        if args.iter().any(|a| a == "--no-stats") { return }
        let _in_flight = triplelight::storage::derived_paths::enter();
        let st = snap.persisted_base_stats()
            .and_then(|persisted| Stats::decode_persisted(persisted, snap.base_triples().ok()?))
            .unwrap_or_else(|| Stats::from_scans(|| snap.scan_base_for_stats()).expect("statistics"));
        *stats.write().unwrap() = Some((snap.base_id(), std::sync::Arc::new(st)));
    };
    refresh(&stats, &store.snapshot());
    let port = args.get(3).filter(|a| !a.starts_with("--")).map(String::as_str).unwrap_or("7878");
    let server = listen(port);
    // tests/cli/server_auth.rs (`spawn_server`) waits for this line, printed once the port is bound: keep its prefix.
    eprintln!("serving SPARQL at http://127.0.0.1:{port}/sparql and /update");
    report_forced_resident();
    // What the open store holds before any query: its directories (resident) and, for a base that derives an order,
    // its spill pool (operator bytes held at idle), so memory and footprint receipts count both.
    let budget = triplelight::storage::process_memory();
    eprintln!("memory at open resident_bytes={} operator_bytes={}", budget.used(triplelight::storage::memory_manager::Pool::Resident), budget.used(triplelight::storage::memory_manager::Pool::Operator));
    let (server, store, stats, refresh, views) = (&server, &store, &stats, &refresh, &views);
    std::thread::scope(|scope| for _ in 0..workers { scope.spawn(move || {
        for mut req in server.incoming_requests() {
            report_forced_resident();
            let url = req.url().to_string();
            let path = url.split('?').next().unwrap_or("");
            if path == "/io-stats" { let _ = req.respond(io_stats()); continue }
            if path == "/store-stats" {
                // L3 backpressure counters: the update delta's bytes in the memory budget, the commits it refused, and the
                // compactions refused because the new base did not fit beside the old one.
                let body = format!(
                    "{{\"overlay_bytes\":{},\"refused_commits\":{},\"merge_refused_oom\":{}}}",
                    store.overlay_bytes(), store.refused_commits(), triplelight::store::merge_refused_oom()
                );
                let _ = req.respond(tiny_http::Response::from_string(body)
                    .with_header(tiny_http::Header::from_bytes("Content-Type", "application/json").unwrap()));
                continue;
            }
            if path == "/explain" {
                let (generation, snap) = if views.is_some() { store.generation_snapshot() } else { (0, store.snapshot()) };
                let st = stats.read().unwrap().clone();
                let st = st.filter(|(base, _)| snap.delta_len() == 0 && *base == snap.base_id());
                let opts = Options { stats: st.as_ref().map(|(_, s)| &**s), ..ablations };
                let inspect = |query: &str, entailment| views.as_ref().map_or(CountViewRoute::NoMatch, |views| count_view_route(store, generation, &snap, views.registry(), query, entailment, views_on));
                let hook = views.as_ref().map(|_| &inspect as &dyn Fn(&str, Entailment) -> CountViewRoute);
                let resp = explain(&mut req, &*snap, opts, timeout, memory, hook);
                let _ = req.respond(resp);
                continue;
            }
            // Authorize before reading the body, so an unauthorized client cannot make the server buffer it.
            if path == "/update" && let Err(denied) = auth.check(&req) {
                early_rejection(path, denied.status_code().0);
                let _ = req.respond(denied);
                continue
            }
            let (limit, too_large) = if path == "/update" { (MAX_UPDATE_BYTES, "update too large") } else { (MAX_QUERY_BYTES, "query too large") };
            // A body declared too large is refused before any of it is read.
            if declared_length(&req).is_some_and(|n| n > limit) {
                early_rejection(path, 413);
                let _ = req.respond(tiny_http::Response::from_string(too_large).with_status_code(413));
                continue
            }
            let body = match read_body(req.as_reader(), limit) {
                Ok(body) => body,
                Err(e) => {
                    let (text, status) = body_refusal(e, too_large);
                    let _ = req.respond(tiny_http::Response::from_string(text).with_status_code(status)); continue
                }
            };
            let ctype = req.headers().iter().find(|h| h.field.equiv("Content-Type")).map(|h| h.value.as_str().to_string()).unwrap_or_default();
            let resp = if path == "/update" {
                let _in_flight = triplelight::storage::derived_paths::enter();
                let u = if ctype.starts_with("application/sparql-update") { Some(body) } else { form_param(&body, "update") };
                match u {
                    None => tiny_http::Response::from_string("missing update").with_status_code(400),
                    Some(u) => match store.update(&u) {
                        Ok(n) => {
                            let snap = store.snapshot();
                            if snap.delta_len() > 1_000_000 || store.overlay_over_share() {
                                if let Err(e) = store.compact() { eprintln!("compaction failed: {e} (merge_refused_oom={})", triplelight::store::merge_refused_oom()) } else { refresh(stats, &store.snapshot()) }
                            }
                            tiny_http::Response::from_string(format!("{n} triples changed"))
                        }
                        // Backpressure (L3): the memory budget cannot hold the update until a compaction runs, so the
                        // client is told to retry rather than given a failure.
                        // After a compaction refused for memory, retrying cannot help: no Retry-After then.
                        Err(e) if e.kind == QueryErrorKind::ResourceLimit => {
                            let resp = tiny_http::Response::from_string(e.to_string()).with_status_code(503);
                            if store.compaction_refused_for_memory() { resp }
                            else { resp.with_header(tiny_http::Header::from_bytes("Retry-After", "1").unwrap()) }
                        }
                        Err(e) => tiny_http::Response::from_string(e.to_string()).with_status_code(error_code(e.kind)),
                    },
                }
            } else {
                let entailment = request_entailment(&url, (!ctype.starts_with("application/sparql-query")).then_some(body.as_str()), ablations.entailment);
                let q = if ctype.starts_with("application/sparql-query") { Some(body) } else {
                    url.split_once('?').and_then(|(_, qs)| form_param(qs, "query")).or_else(|| form_param(&body, "query"))
                };
                match (q, entailment) {
                    (None, _) => tiny_http::Response::from_string("missing query").with_status_code(400),
                    (_, Err(e)) => tiny_http::Response::from_string(e).with_status_code(400),
                    (Some(q), Ok(entailment)) => {
                        let (generation, snap) = if views.is_some() && views_on { store.generation_snapshot() } else { (0, store.snapshot()) };
                        let st = stats.read().unwrap().clone();
                        let st = st.filter(|(base, st)| triplelight::embedded::statistics_cover(*base, st, &snap));
                        let fmt = accept_of(&req);
                        let interrupt = timeout.map(Interrupt::with_timeout);
                        let budget = query_budget(memory);
                        let range = views.as_ref().map(|views| RangeCountServing::new(store, &snap, views.registry(), entailment, views_on));
                        let provider = range.as_ref().map(|r| r as &dyn RangeCountProvider);
                        let opts = Options { range_count_provider: provider, stats: st.as_ref().map(|(_, s)| &**s), raw_ids: fmt == Format::Json, entailment, interrupt: interrupt.as_ref(), memory_budget: budget.as_ref(), ..ablations };
                        let inspect = |parsed: &triplelight::sparql::Query| views.as_ref().map_or(CountViewRoute::NoMatch, |views| count_view_route_parsed(store, generation, &snap, views.registry(), parsed, entailment, views_on));
                        let hook = views.as_ref().filter(|_| views_on).map(|_| &inspect as &dyn Fn(&triplelight::sparql::Query) -> CountViewRoute);
                        let request_id = request_id_of(&req);
                        let reply = answer(&*snap, &q, &request_id, &opts, fmt, hook);
                        let receipt = range.as_ref().map(RangeCountServing::receipt);
                        match reply {
                            Reply::Whole(r, rows) => {
                                let r = match &receipt {
                                    Some(s) => r.with_header(tiny_http::Header::from_bytes("X-TripleLight-Range-Route", s.as_bytes()).unwrap()),
                                    None => r,
                                };
                                let sent = req.respond(r);
                                if let Some(routes) = receipt {
                                    eprintln!("{}", range_completion_line(&request_id, &routes, rows, sent.is_ok()));
                                }
                                continue;
                            }
                            Reply::Stream(r, rows) => {
                                let r = match receipt {
                                    Some(s) => r.with_header(tiny_http::Header::from_bytes("X-TripleLight-Range-Route", s).unwrap()),
                                    None => r,
                                };
                                let sent = req.respond(r);
                                if let Some(routes) = range.as_ref().map(RangeCountServing::receipt) {
                                    eprintln!("{}", range_completion_line(&request_id, &routes, rows, sent.is_ok()));
                                }
                                continue;
                            }
                        }
                    }
                }
            };
            let _ = req.respond(resp);
        }
    }); });
}

/// Requests answered before their body was read (#123): an unauthorized update, or a declared body over the limit.
/// Each is logged with the running count, so a CI log shows whether that path ran when a client saw a reset.
fn early_rejection(path: &str, status: u16) {
    static COUNT: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let n = COUNT.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
    eprintln!("early rejection {n}: {status} {path}");
}

/// The declared `Content-Length`, if any.
fn declared_length(req: &tiny_http::Request) -> Option<u64> {
    req.headers().iter().find(|h| h.field.equiv("Content-Length")).and_then(|h| h.value.as_str().trim().parse().ok())
}

/// Idle timeouts on every connection (#123). tiny-http reads off an unread request body (one we rejected before
/// reading it) inside the worker that answered, with no cap; the vendored tiny-http (`vendor/tiny_http`) sets these
/// timeouts on each accepted connection, so a read that waits longer than the read timeout for a client's next bytes,
/// or a write that waits longer than the write timeout for a client to take more of an answer, fails and closes the
/// connection, which releases its worker. They bound each wait, not the whole transfer: a slow but steady upload or
/// download keeps going. Defaults: 10 s and 60 s; `TRIPLELIGHT_READ_IDLE_MS` and `TRIPLELIGHT_WRITE_IDLE_MS`
/// override them.
fn idle_timeouts() -> (std::time::Duration, std::time::Duration) {
    let ms = |name: &str, default: u64| std::time::Duration::from_millis(
        std::env::var(name).ok().and_then(|v| v.parse().ok()).filter(|&v: &u64| v > 0).unwrap_or(default));
    (ms("TRIPLELIGHT_READ_IDLE_MS", 10_000), ms("TRIPLELIGHT_WRITE_IDLE_MS", 60_000))
}

/// The server on `port`, its connections under `idle_timeouts`.
fn listen(port: &str) -> tiny_http::Server {
    let listener = std::net::TcpListener::bind(format!("{}:{port}", bind_host())).expect("bind");
    let (read, write) = idle_timeouts();
    tiny_http::Server::from_listener_with_timeouts(listener, None, Some(read), Some(write)).expect("serve")
}

/// Listen address host: 127.0.0.1 unless TRIPLELIGHT_HOST is set, e.g. 0.0.0.0 in a container.
fn bind_host() -> String {
    std::env::var("TRIPLELIGHT_HOST").unwrap_or_else(|_| "127.0.0.1".into())
}

fn is_loopback(host: &str) -> bool {
    host == "localhost" || host.parse::<std::net::IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

/// Largest query body accepted.
const MAX_QUERY_BYTES: u64 = 16 << 20;
/// Largest update body accepted (bulk loads go through `load`, not `/update`).
const MAX_UPDATE_BYTES: u64 = 64 << 20;

/// Why a request body was refused.
enum BodyError {
    TooLarge,
    Truncated,
    NotUtf8,
    Unreadable,
}

/// Reads a request body of at most `limit` bytes. The size is checked before the text is decoded, so a character split
/// at the limit is still too large, and a body that ends before its declared length is truncated, not complete.
fn read_body(body: impl Read, limit: u64) -> Result<String, BodyError> {
    let mut bytes = Vec::new();
    if let Err(e) = body.take(limit.saturating_add(1)).read_to_end(&mut bytes) {
        return Err(if e.kind() == std::io::ErrorKind::UnexpectedEof { BodyError::Truncated } else { BodyError::Unreadable });
    }
    if bytes.len() as u64 > limit {
        return Err(BodyError::TooLarge);
    }
    String::from_utf8(bytes).map_err(|_| BodyError::NotUtf8)
}

/// The status and text for a refused body; `too_large` names what was too large.
fn body_refusal(e: BodyError, too_large: &str) -> (String, u16) {
    match e {
        BodyError::TooLarge => (too_large.to_string(), 413),
        BodyError::Truncated => ("request body ended before its declared length".to_string(), 400),
        BodyError::NotUtf8 => ("request body is not valid UTF-8".to_string(), 400),
        BodyError::Unreadable => ("request body could not be read".to_string(), 400),
    }
}

/// The first 80 characters of `q` with its whitespace runs collapsed to one space, for log lines. Lazy: it reads only
/// as far into `q` as the 80 characters need, however long the query.
fn log_head(q: &str) -> String {
    q.split_whitespace().flat_map(|w| std::iter::once(' ').chain(w.chars())).skip(1).take(80).collect()
}

/// Who may call /update on `serve-store`.
///
/// - `TRIPLELIGHT_UPDATE_TOKEN` set: requests must send `Authorization: Bearer <token>` (401 otherwise).
/// - `--allow-unauthenticated-updates`: anyone who can reach the port, except requests carrying an `Origin` header
///   (a browser page posting a cross-origin form to localhost). Refused on a non-loopback address.
/// - otherwise, including `--read-only` (which also opens the store read-only, under a shared lock): nobody (403). Loopback alone is not an authentication boundary: any web
///   page in a local browser can POST to 127.0.0.1, so open updates are never the default.
pub(crate) enum UpdateAuth { ReadOnly, Token(String), Open }

impl UpdateAuth {
    fn from_args(args: &[String], host: &str) -> Result<UpdateAuth, String> {
        if args.iter().any(|a| a == "--read-only") { return Ok(UpdateAuth::ReadOnly) }
        if let Some(t) = std::env::var("TRIPLELIGHT_UPDATE_TOKEN").ok().filter(|t| !t.is_empty()) { return Ok(UpdateAuth::Token(t)) }
        if args.iter().any(|a| a == "--allow-unauthenticated-updates") {
            if is_loopback(host) { return Ok(UpdateAuth::Open) }
            return Err(format!("refusing unauthenticated updates on {host}: set TRIPLELIGHT_UPDATE_TOKEN or pass --read-only"))
        }
        Ok(UpdateAuth::ReadOnly)
    }

    fn check(&self, req: &tiny_http::Request) -> Result<(), Resp> {
        match self {
            UpdateAuth::Open if req.headers().iter().any(|h| h.field.equiv("Origin")) =>
                Err(tiny_http::Response::from_string("updates from browser pages are refused").with_status_code(403)),
            UpdateAuth::Open => Ok(()),
            UpdateAuth::ReadOnly => Err(tiny_http::Response::from_string(
                "updates are disabled: start the server with TRIPLELIGHT_UPDATE_TOKEN set").with_status_code(403)),
            UpdateAuth::Token(t) => {
                let sent = req.headers().iter().find(|h| h.field.equiv("Authorization")).map(|h| h.value.as_str().to_string());
                let ok = sent.as_deref().and_then(|v| v.strip_prefix("Bearer ")).is_some_and(|v| constant_time_eq(v.as_bytes(), t.as_bytes()));
                if ok { Ok(()) } else {
                    Err(tiny_http::Response::from_string("missing or wrong update token").with_status_code(401)
                        .with_header(tiny_http::Header::from_bytes("WWW-Authenticate", "Bearer").unwrap()))
                }
            }
        }
    }
}

/// Compares without an early exit on the first differing byte (the length is not secret).
fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    a.len() == b.len() && a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y)) == 0
}

/// Entry point for `serve` (in-memory, read-only) and `serve-store` (persistent, with /update).
pub(crate) fn run(cmd: &str, args: &[String]) {
    if cmd == "serve-store" {
        let auth = UpdateAuth::from_args(args, &bind_host()).unwrap_or_else(|e| { eprintln!("{e}"); std::process::exit(2) });
        eprintln!("updates: {}", match &auth { UpdateAuth::ReadOnly => "disabled (set TRIPLELIGHT_UPDATE_TOKEN to enable)", UpdateAuth::Token(_) => "require TRIPLELIGHT_UPDATE_TOKEN", UpdateAuth::Open => "open to local clients without a browser Origin (--allow-unauthenticated-updates)" });
        return serve_store(args, &auth);
    }
    serve_memory(args);
}

/// Benchmark ablations, all off by default and answer-preserving:
/// `--ablate=wcoj,count,fast-group,range,charpairs,sortprobe,stream0,csrpaths` disables the leapfrog triejoin, the exact
/// index-count aggregates, the ID hash-aggregation fast path, the range-filter pushdown, the planner's
/// characteristic-pair join estimates, sort-then-probe and the CSR adjacency for single-predicate path closures. (`--no-stats` turns
/// off the cost-based planner.) Unknown names are refused so a typo cannot silently measure the default.
fn ablations(args: &[String]) -> Options<'static> {
    // Not an ablation: the default entailment regime of requests that name none (`request_entailment`).
    let mut opts = Options { entailment: crate::entailment_arg(args), ..Options::default() };
    for name in args.iter().filter_map(|a| a.strip_prefix("--ablate=")).flat_map(|v| v.split(',')).filter(|n| !n.is_empty()) {
        match name {
            "wcoj" => opts.wcoj = false,
            "count" => opts.count_pushdown = false,
            "fast-group" => opts.general_group = true,
            "range" => opts.range_pushdown = false,
            "charpairs" => opts.char_pairs = false,
            "sortprobe" => opts.sorted_probe = false,
            "stream0" => opts.fold_stream_first = false,
            "csrpaths" => opts.csr_paths = false,
            other => { eprintln!("unknown --ablate name {other:?} (expected wcoj, count, fast-group, range, charpairs, sortprobe, stream0, csrpaths)"); std::process::exit(2) }
        }
    }
    if args.iter().any(|a| a.starts_with("--ablate=")) {
        eprintln!("ablations: wcoj={} count_pushdown={} fast_group={} range_pushdown={} char_pairs={} sorted_probe={} fold_stream_first={} csr_paths={}", opts.wcoj, opts.count_pushdown, !opts.general_group, opts.range_pushdown, opts.char_pairs, opts.sorted_probe, opts.fold_stream_first, opts.csr_paths);
    }
    opts
}

/// `triplelight serve <data> [port]`: load a file into memory and answer queries (no updates).
fn serve_memory(args: &[String]) {
            log_memory_policy();
            let snap = load(&args[2], args);
            let port = args.get(3).map(String::as_str).unwrap_or("7878");
            // Optimizer statistics (on by default, --no-stats disables) are built on a background thread so the
            // server answers immediately: until they are ready, joins use the greedy order. Join and leapfrog orders
            // then come from the cost model, which a work gate skips for small queries (round-2 benchmarks).
            let stats: std::sync::RwLock<Option<std::sync::Arc<Stats>>> = std::sync::RwLock::new(None);
            let want_stats = !args.iter().any(|a| a == "--no-stats");
            eprintln!("optimizer statistics: {}", if want_stats { "loading or building in background" } else { "off" });
            let ablations = ablations(args);
            let timeout = query_timeout(args);
            let memory = query_memory(args);
            if memory.is_some() { sweep_stale_spills() }
            let server = listen(port);
            eprintln!("serving SPARQL at http://127.0.0.1:{port}/sparql");
            // One worker per core: queries run concurrently against the same immutable snapshot.
            let workers = std::thread::available_parallelism().map_or(4, |n| n.get());
            let (server, snap, stats) = (&server, &snap, &stats);
            std::thread::scope(|scope| {
            if want_stats { scope.spawn(move || {
                let _in_flight = triplelight::storage::derived_paths::enter();
                let t = Instant::now();
                let loaded = snap.persisted_stats().and_then(|persisted| {
                    let count = snap.count(triplelight::model::Perm::Spo, &[]).ok()?;
                    Stats::decode_persisted(persisted, count)
                });
                let source = if loaded.is_some() { "persisted" } else { "scan" };
                match loaded.map(Ok).unwrap_or_else(|| Stats::from_snapshot(snap)) {
                    Ok(st) => { *stats.write().unwrap() = Some(std::sync::Arc::new(st)); eprintln!("statistics ready after {:.2}s ({source})", t.elapsed().as_secs_f64()) }
                    Err(e) => eprintln!("statistics failed ({e}); continuing with greedy join order"),
                }
            }); }
            for _ in 0..workers { scope.spawn(move || {
            for mut req in server.incoming_requests() {
                let url = req.url().to_string();
                if url.split('?').next() == Some("/io-stats") { let _ = req.respond(io_stats()); continue }
                if url.split('?').next() == Some("/explain") {
                    let st = stats.read().unwrap().clone();
                    let opts = Options { stats: st.as_deref(), ..ablations };
                    let resp = explain(&mut req, snap, opts, timeout, memory, None);
                    let _ = req.respond(resp);
                    continue;
                }
                if declared_length(&req).is_some_and(|n| n > MAX_QUERY_BYTES) {
                    let _ = req.respond(tiny_http::Response::from_string("query too large").with_status_code(413));
                    continue;
                }
                let body = match read_body(req.as_reader(), MAX_QUERY_BYTES) {
                    Ok(body) => body,
                    Err(e) => {
                        let (text, status) = body_refusal(e, "query too large");
                        let _ = req.respond(tiny_http::Response::from_string(text).with_status_code(status));
                        continue;
                    }
                };
                let is_query_body = req.headers().iter().any(|h| h.field.equiv("Content-Type") && h.value.as_str().starts_with("application/sparql-query"));
                let entailment = request_entailment(&url, (!is_query_body).then_some(body.as_str()), ablations.entailment);
                let q = if is_query_body { Some(body) } else {
                    url.split_once('?').and_then(|(_, qs)| form_param(qs, "query")).or_else(|| form_param(&body, "query"))
                };
                let st = stats.read().unwrap().clone();
                let fmt = accept_of(&req);
                let resp = match (q, entailment) {
                    (None, _) => tiny_http::Response::from_string("missing query").with_status_code(400),
                    (_, Err(e)) => tiny_http::Response::from_string(e).with_status_code(400),
                    (Some(q), Ok(entailment)) => {
                        let interrupt = timeout.map(Interrupt::with_timeout);
                        let budget = query_budget(memory);
                        let opts = Options { stats: st.as_deref(), raw_ids: fmt == Format::Json, entailment, interrupt: interrupt.as_ref(), memory_budget: budget.as_ref(), ..ablations };
                        match answer(snap, &q, &request_id_of(&req), &opts, fmt, None) { Reply::Whole(r, _) => r, Reply::Stream(r, _) => { let _ = req.respond(r); continue } }
                    }
                };
                let _ = req.respond(resp);
            }
            }); } });
}

#[cfg(test)]
mod accept_tests {
    use super::*;

    #[test]
    fn entailment_comes_from_the_url_then_the_form_then_the_server_default() {
        let rdfs = Entailment::Rdfs;
        assert_eq!(request_entailment("/sparql", None, Entailment::Simple), Ok(Entailment::Simple));
        assert_eq!(request_entailment("/sparql", None, rdfs), Ok(rdfs));
        assert_eq!(request_entailment("/sparql?entailment=rdfs", None, Entailment::Simple), Ok(rdfs));
        assert_eq!(request_entailment("/sparql?entailment=simple", Some("entailment=rdfs"), rdfs), Ok(Entailment::Simple));
        assert_eq!(request_entailment("/sparql", Some("query=ASK%7B%7D&entailment=rdfs"), Entailment::Simple), Ok(rdfs));
        // A typo is refused, never silently answered under the default.
        assert!(request_entailment("/sparql?entailment=owl", None, Entailment::Simple).is_err());
    }

    #[test]
    fn the_log_head_collapses_whitespace_and_stops_at_80_characters() {
        assert_eq!(log_head("  SELECT ?s\n\tWHERE  { ?s ?p ?o }  "), "SELECT ?s WHERE { ?s ?p ?o }");
        let long = format!("SELECT * {{ {} }}", "?s ?p ?o . ".repeat(1 << 20));
        let head = log_head(&long);
        assert_eq!(head.chars().count(), 80);
        assert_eq!(head, long.split_whitespace().collect::<Vec<_>>().join(" ").chars().take(80).collect::<String>());
    }

    #[test]
    fn q_zero_is_not_acceptable() {
        assert!(format_from_accept("text/csv;q=0, application/sparql-results+json") == Format::Json);
    }
    #[test]
    fn first_listed_wins_a_tie_and_higher_q_wins_otherwise() {
        assert!(format_from_accept("text/csv, text/tab-separated-values") == Format::Csv);
        assert!(format_from_accept("text/tab-separated-values, text/csv") == Format::Tsv);
        assert!(format_from_accept("text/csv;q=0.5, text/tab-separated-values;q=0.9") == Format::Tsv);
    }
    #[test]
    fn whole_media_types_only_and_json_is_the_default() {
        assert!(format_from_accept("") == Format::Json);
        assert!(format_from_accept("*/*") == Format::Json);
        assert!(format_from_accept("text/csv-schema") == Format::Json);
        assert!(format_from_accept("application/sparql-results+json;q=0.2, text/csv;q=0.8") == Format::Csv);
        assert!(format_from_accept("TEXT/CSV; charset=utf-8") == Format::Csv);
    }
}
