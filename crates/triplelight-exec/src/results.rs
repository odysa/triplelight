//! SPARQL 1.1 Query Results JSON and N-Triples output.
use super::{IdSolutions, QueryResult, UNBOUND};
use crate::model::TermId;
use crate::storage::Dictionary;
use triplelight_rdf::TermRef;
use triplelight_rdf::{Term, Variable};
use std::fmt::Write;

/// True if `b` must be escaped in a JSON string: `"`, `\` or a C0 control. Each is one ASCII byte, never part of a
/// multi-byte UTF-8 sequence.
#[inline(always)]
fn needs_escape(b: u8) -> bool { (b < 0x20) | (b == b'"') | (b == b'\\') }

/// A JSON string. Most values (IRIs above all) contain no byte that needs escaping: a branchless fold over the bytes,
/// which the compiler vectorizes, finds that, and the string is copied in one piece. Otherwise the clean runs between
/// escaped bytes are copied whole (#105: per-byte work here was the largest part of formatting 8M-row answers).
fn esc(s: &str, out: &mut String) {
    out.push('"');
    if !s.as_bytes().iter().fold(false, |any, &b| any | needs_escape(b)) {
        out.push_str(s);
        out.push('"');
        return;
    }
    let mut start = 0;
    for (i, &b) in s.as_bytes().iter().enumerate() {
        let quoted = match b {
            b'"' => "\\\"",
            b'\\' => "\\\\",
            b'\n' => "\\n",
            b'\r' => "\\r",
            b'\t' => "\\t",
            0..=0x1f => "",
            _ => continue,
        };
        out.push_str(&s[start..i]);
        if quoted.is_empty() { let _ = write!(out, "\\u{b:04x}"); } else { out.push_str(quoted) }
        start = i + 1;
    }
    out.push_str(&s[start..]);
    out.push('"');
}

fn term_json(t: &Term, out: &mut String) { term_ref_json(t.as_ref(), out) }

#[cfg(feature = "rdf-12")]
fn direction_str(d: triplelight_rdf::BaseDirection) -> &'static str {
    match d { triplelight_rdf::BaseDirection::Ltr => "ltr", triplelight_rdf::BaseDirection::Rtl => "rtl" }
}

/// True if the term is a SPARQL 1.2 feature (a triple term or a base-direction literal). The JSON writer announces
/// `"version":"1.2"` only for results that contain one, so a 1.1 client sees unchanged output.
#[cfg(feature = "rdf-12")]
fn is_rdf12(t: &Term) -> bool {
    match t.as_ref() { TermRef::Triple(_) => true, TermRef::Literal(l) => l.direction().is_some(), _ => false }
}
#[cfg(not(feature = "rdf-12"))]
fn is_rdf12(_: &Term) -> bool { false }

/// Media type of a SPARQL JSON result, with the 1.2 version parameter when the body announces version 1.2.
const JSON_TYPE: &str = "application/sparql-results+json";
const JSON_TYPE_12: &str = "application/sparql-results+json; version=1.2";

fn term_ref_json(t: TermRef<'_>, out: &mut String) {
    match t {
        // Valid RFC 3987 IRIs never contain `"`, `\`, or C0 control bytes (`< 0x20`).
        TermRef::NamedNode(n) => {
            out.push_str("{\"type\":\"uri\",\"value\":\"");
            out.push_str(n.as_str());
            out.push_str("\"}");
            return;
        }
        TermRef::BlankNode(b) => { out.push_str("{\"type\":\"bnode\",\"value\":"); esc(b.as_str(), out); }
        TermRef::Literal(l) => {
            out.push_str("{\"type\":\"literal\",\"value\":"); esc(l.value(), out);
            if let Some(lang) = l.language() {
                out.push_str(",\"xml:lang\":"); esc(lang, out);
                // SPARQL 1.2 Query Results JSON: a base direction is the "its:dir" member next to "xml:lang".
                #[cfg(feature = "rdf-12")]
                if let Some(dir) = l.direction() { out.push_str(",\"its:dir\":"); esc(direction_str(dir), out); }
            }
            else if l.datatype() != triplelight_rdf::vocab::xsd::STRING {
                out.push_str(",\"datatype\":\"");
                out.push_str(l.datatype().as_str());
                out.push_str("\"}");
                return;
            }
        }
        // SPARQL 1.2 Query Results JSON: {"type":"triple","value":{"subject":S,"predicate":P,"object":O}}, recursive.
        #[cfg(feature = "rdf-12")]
        TermRef::Triple(t) => {
            out.push_str("{\"type\":\"triple\",\"value\":{\"subject\":");
            match t.subject.as_ref() {
                triplelight_rdf::NamedOrBlankNodeRef::NamedNode(n) => term_ref_json(TermRef::NamedNode(n), out),
                triplelight_rdf::NamedOrBlankNodeRef::BlankNode(b) => term_ref_json(TermRef::BlankNode(b), out),
            }
            out.push_str(",\"predicate\":"); term_ref_json(TermRef::NamedNode(t.predicate.as_ref()), out);
            out.push_str(",\"object\":"); term_ref_json(t.object.as_ref(), out);
            out.push('}');
        }
    }
    out.push('}');
}

/// Shared JSON framing for decoded rows and borrowed dictionary fragments.
/// Each chunk keeps its leading comma; the combined body drops only the first.
struct SolutionsWriter {
    names: Vec<String>,
    version12: bool,
}

impl SolutionsWriter {
    fn start(vars: &[Variable], version12: bool, out: &mut String) -> Self {
        out.push_str("{\"head\":{\"vars\":[");
        for (i, v) in vars.iter().enumerate() { if i > 0 { out.push(',') } esc(v.as_str(), out); }
        out.push_str(if version12 { "],\"version\":\"1.2\"},\"results\":{\"bindings\":[" } else { "]},\"results\":{\"bindings\":[" });
        let names: Vec<String> = vars.iter().map(|v| { let mut s = String::new(); esc(v.as_str(), &mut s); s.push(':'); s }).collect();
        Self { names, version12 }
    }

    fn content_type(&self) -> &'static str {
        json_content_type(self.version12)
    }

    fn row<T>(&self, row: impl IntoIterator<Item = Option<T>>, out: &mut String, mut term: impl FnMut(T, &mut String)) {
        out.push_str(",{");
        let mut first = true;
        for (name, value) in self.names.iter().zip(row) {
            let Some(value) = value else { continue };
            if !first { out.push(',') }
            first = false;
            out.push_str(name);
            term(value, out);
        }
        out.push('}');
    }

    /// Write a row of stored IDs directly from a pre-formatted fragment lookup (no `Option` wrapping when all bound).
    fn row_ids<'a>(&self, row: &[TermId], out: &mut String, all_bound: bool, mut frag: impl FnMut(usize, TermId) -> &'a str) {
        out.push_str(",{");
        if all_bound {
            for (i, (name, &id)) in self.names.iter().zip(row).enumerate() {
                if i > 0 { out.push(',') }
                out.push_str(name);
                out.push_str(frag(i, id));
            }
        } else {
            let mut first = true;
            for (i, (name, &id)) in self.names.iter().zip(row).enumerate() {
                if id == UNBOUND { continue }
                if !first { out.push(',') }
                first = false;
                out.push_str(name);
                out.push_str(frag(i, id));
            }
        }
        out.push('}');
    }
}

/// Serializes `items` in parallel chunks of `chunk` items and appends them to `out` in order, a bounded window of
/// chunks at a time (task #84). Each chunk's rows start with a comma; the first one's is dropped. Only one window of
/// chunk strings is alive at once, so peak memory is the output plus one window, not the output two or three times
/// over (the earlier collect-then-concat kept every chunk, their concatenation and `out` alive together).
fn append_chunks<T: Sync, E: Send>(items: &[T], chunk: usize, out: &mut String,
                                   f: impl Fn(&[T]) -> Result<String, E> + Sync + Send) -> Result<(), E> {
    emit_chunks(items, chunk, f, |s| { out.push_str(s); Ok::<(), std::convert::Infallible>(()) }).map_err(|e| match e { EmitError::Chunk(e) => e, EmitError::Sink(never) => match never {} })
}

/// Why `emit_chunks` stopped: a chunk failed to serialize, or the sink refused the bytes.
enum EmitError<E, K> { Chunk(E), Sink(K) }

/// Serializes `items` in parallel windows and hands each chunk, in order, to `sink` as soon as its window is ready. The
/// leading comma of the first chunk is dropped. Memory is one window, not the whole body.
fn emit_chunks<T: Sync, E: Send, K>(items: &[T], chunk: usize, f: impl Fn(&[T]) -> Result<String, E> + Sync + Send,
                                    mut sink: impl FnMut(&str) -> Result<(), K>) -> Result<(), EmitError<E, K>> {
    use rayon::prelude::*;
    let window = chunk * rayon::current_num_threads().max(1) * 4;
    let mut first = true;
    for part in items.chunks(window) {
        let strings: Vec<String> = part.par_chunks(chunk).map(&f).collect::<Result<_, _>>().map_err(EmitError::Chunk)?;
        for s in strings {
            sink(if first { s.strip_prefix(',').unwrap_or(&s) } else { &s }).map_err(EmitError::Sink)?;
            first = false;
        }
    }
    Ok(())
}

/// Returns (content type, body).
pub fn serialize(r: &QueryResult) -> (&'static str, String) {
    let mut out = String::new();
    match r {
        QueryResult::Boolean(b) => { let _ = write!(out, "{{\"head\":{{}},\"boolean\":{b}}}"); ("application/sparql-results+json", out) }
        QueryResult::Solutions { vars, rows } => {
            let version12 = rows.iter().any(|row| row.iter().flatten().any(is_rdf12));
            let writer = SolutionsWriter::start(vars, version12, &mut out);
            let _ = append_chunks(rows, 4096, &mut out, |chunk| -> Result<String, std::convert::Infallible> {
                let mut out = String::with_capacity(chunk.len() * 96);
                for row in chunk {
                    writer.row(row.iter().map(Option::as_ref), &mut out, term_json);
                }
                Ok(out)
            });
            out.push_str("]}}");
            (writer.content_type(), out)
        }
        QueryResult::Ids(_) => panic!("IdSolutions are serialized with serialize_ids"),
        QueryResult::Graph(ts) => {
            for t in ts { let _ = writeln!(out, "{t} ."); }
            ("application/n-triples", out)
        }
    }
}

/// SPARQL JSON straight from term IDs: each term is written from the dictionary's borrowed bytes, so a large result
/// never materializes owned `Term`s. Rows are serialized in parallel chunks.
pub fn serialize_ids<D: Dictionary + Sync + ?Sized>(sol: &IdSolutions, dict: &D) -> Result<String, crate::storage::StorageError> {
    serialize_ids_v(sol, dict, false)
}

/// Like `serialize_ids`; `store_has_rdf12` is the snapshot's `has_rdf12_terms()`. When it is true, or a computed term is a
/// 1.2 term, the head announces `"version":"1.2"`. A store without 1.2 terms keeps byte-identical 1.1 output.
pub fn serialize_ids_v<D: Dictionary + Sync + ?Sized>(sol: &IdSolutions, dict: &D, store_has_rdf12: bool) -> Result<String, crate::storage::StorageError> {
    IdsJsonStream::new(sol, store_has_rdf12).into_json(dict).map(|(_, body)| body)
}

/// Why `serialize_ids_to` stopped. After the first bytes are written the output is incomplete: callers must not treat it as an answer.
#[derive(Debug)]
pub enum WriteIdsError { Storage(crate::storage::StorageError), Io(std::io::Error) }
impl std::fmt::Display for WriteIdsError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self { Self::Storage(e) => write!(f, "{e}"), Self::Io(e) => write!(f, "{e}") }
    }
}
impl std::error::Error for WriteIdsError {}

/// The bytes of `serialize_ids_v`, written to `w` window by window instead of built as one `String`. Peak memory is one window of
/// rows; the first bytes leave before the later windows are serialized. On error the output so far is a truncated body.
pub fn serialize_ids_to<D: Dictionary + Sync + ?Sized>(sol: &IdSolutions, dict: &D, store_has_rdf12: bool, w: &mut dyn std::io::Write) -> Result<(), WriteIdsError> {
    let mut stream = IdsJsonStream::new(sol, store_has_rdf12);
    while let Some(chunks) = stream.next_chunks(dict).map_err(WriteIdsError::Storage)? {
        for chunk in chunks { w.write_all(chunk.as_bytes()).map_err(WriteIdsError::Io)?; }
    }
    Ok(())
}

#[doc(hidden)]
pub enum JsonQuery {
    Buffered(QueryResult),
    Scan(JsonScan),
}

impl From<QueryResult> for JsonQuery {
    fn from(r: QueryResult) -> Self { Self::Buffered(r) }
}

/// The HTTP JSON adapter can defer one large index scan. Everything else
/// follows the same query path, including errors before the status line.
#[doc(hidden)]
pub fn query_for_json<S: crate::Snapshot>(snap: &S, text: &str, opts: &crate::Options<'_>) -> Result<JsonQuery, crate::QueryError> {
    crate::catching_query_failure(|| {
        let q = crate::parse_query(text, Default::default())?;
        crate::run_with_select(snap, None, &q, opts, Default::default(), |ctx, snap, pattern, opts| {
            // A deadline or budget failure must still produce a status
            // before any body is sent. Preserve explicit plan requests.
            if opts.raw_ids && opts.memory_budget.is_none() && opts.interrupt.is_none()
                && !opts.force_wide_tables && !opts.auto_wide_tables && opts.entailment == crate::Entailment::Simple
                && matches!(q, crate::Query::Select { dataset: None, .. })
                && let Some(scan) = crate::bgp::scan::Projection::plan(ctx, pattern, window_rows())
            {
                return Ok(JsonQuery::Scan(JsonScan(scan, snap.has_rdf12_terms())));
            }
            crate::run_select(ctx, snap, pattern, opts).map(JsonQuery::Buffered)
        })
    })
}

#[doc(hidden)]
pub struct JsonScan(crate::bgp::scan::Projection, bool);

fn json_content_type(version12: bool) -> &'static str {
    if version12 { JSON_TYPE_12 } else { JSON_TYPE }
}

impl JsonScan {
    pub fn content_type(&self) -> &'static str { json_content_type(self.1) }


    /// Open on the same pinned snapshot used to plan this request. The
    /// header goes out with the first successfully decoded 4K rows. The
    /// trailer is emitted only after successful exhaustion of the scan.
    pub fn windows(self, snap: &impl crate::Snapshot) -> impl Iterator<Item = std::io::Result<Vec<String>>> {
        let mut input = self.0.open(snap);
        let mut writer = None;
        let mut done = false;
        std::iter::from_fn(move || {
            if done { return None }
            done = true;
            let limit = if writer.is_none() { 4096 } else { window_rows() };
            let rows = match input.next_rows(limit) {
                Ok(Some(rows)) => rows,
                Ok(None) => return Some(Ok(vec!["]}}".to_string()])),
                Err(e) => return Some(Err(e)),
            };
            let mut head = String::new();
            let writer = writer.get_or_insert_with(|| SolutionsWriter::start(&rows.vars, self.1, &mut head));
            Some(writer.chunks(rows, snap, 0..rows.len(), !head.is_empty()).map(|mut chunks| {
                if !head.is_empty() { chunks.insert(0, head) }
                done = false;
                chunks
            }))
        })
    }
}

/// SPARQL JSON for id solutions, pulled one window of row chunks at a time: the head, then one parallel window of chunk
/// strings per call (without joining the window into one allocation), then the closing braces. `S` is `&IdSolutions` or
/// an owned `IdSolutions`, so a response body can own its rows and drain each chunk straight into the output buffer
/// (peak memory is one window of rows, and the first bytes are available before the later rows are decoded). The chunks
/// concatenate to exactly `serialize_ids_v`. After an `Err` the stream is unusable: the output so far is a truncated
/// body.
pub struct IdsJsonStream<S> {
    sol: S,
    writer: SolutionsWriter,
    head: Option<String>,
    next_row: usize,
    finished: bool,
}

impl<S: std::borrow::Borrow<IdSolutions>> IdsJsonStream<S> {
    pub fn new(sol: S, store_has_rdf12: bool) -> Self {
        let rows: &IdSolutions = sol.borrow();
        // 1.2 version announcement from the store-level flag (no peeking at stored terms) or from computed terms (scratch).
        let version12 = store_has_rdf12 || rows.scratch.values().any(is_rdf12);
        let mut head = String::new();
        let writer = SolutionsWriter::start(&rows.vars, version12, &mut head);
        Self { sol, writer, head: Some(head), next_row: 0, finished: false }
    }

    /// Media type corresponding to the version written in this result's head.
    pub fn content_type(&self) -> &'static str { self.writer.content_type() }

    /// Collect all remaining fragments with their SPARQL JSON media type.
    pub fn into_json<D: Dictionary + Sync + ?Sized>(mut self, dict: &D) -> Result<(&'static str, String), crate::storage::StorageError> {
        let mut out = String::new();
        while let Some(chunks) = self.next_chunks(dict)? {
            out.reserve(chunks.iter().map(String::len).sum());
            for chunk in chunks { out.push_str(&chunk); }
        }
        Ok((self.content_type(), out))
    }

    /// Whether any rows remain to format, excluding the closing delimiters.
    pub fn has_pending_rows(&self) -> bool { self.next_row < self.sol.borrow().len() }

    /// The next window of body chunks, or `None` once the closing braces have been returned. The leading `,` is stripped
    /// from the first chunk of the first row window only.
    pub fn next_chunks<D: Dictionary + Sync + ?Sized>(&mut self, dict: &D) -> Result<Option<Vec<String>>, crate::storage::StorageError> {
        if let Some(head) = self.head.take() { return Ok(Some(vec![head])) }
        if self.finished { return Ok(None) }
        if !self.has_pending_rows() {
            self.finished = true;
            return Ok(Some(vec!["]}}".to_string()]));
        }
        let sol: &IdSolutions = self.sol.borrow();
        let end = self.next_row.saturating_add(window_rows()).min(sol.len());
        let strings = self.writer.chunks(sol, dict, self.next_row..end, self.next_row == 0)?;
        self.next_row = end;
        Ok(Some(strings))
    }

    /// The next piece of the body, or `None` once the closing braces have been returned.
    pub fn next_piece<D: Dictionary + Sync + ?Sized>(&mut self, dict: &D) -> Result<Option<String>, crate::storage::StorageError> {
        let Some(mut chunks) = self.next_chunks(dict)? else { return Ok(None) };
        if chunks.len() == 1 {
            return Ok(Some(chunks.pop().unwrap()));
        }
        Ok(Some(concat_pieces(&chunks)))
    }
}

// Two chunks per worker let the reader overlap two windows within the
// old four-chunk bound. Cap each window at 128K rows on large pools.
fn window_rows() -> usize { 4096 * (rayon::current_num_threads() * 2).min(32) }

impl SolutionsWriter {
    fn chunks<D: Dictionary + Sync + ?Sized>(&self, sol: &IdSolutions, dict: &D, rows: std::ops::Range<usize>, first: bool) -> Result<Vec<String>, crate::storage::StorageError> {
        use rayon::prelude::*;
        let w = sol.width();
        let mut strings: Vec<String> = if w == 0 {
            // An empty projection still has one empty object per match.
            vec![",{}".repeat(rows.len())]
        } else {
            sol.ids[rows.start * w..rows.end * w].par_chunks(w * 4096)
                .map(|c| self.rows_json(sol, dict, c))
                .collect::<Result<_, _>>()?
        };
        if first && let Some(first) = strings.first_mut() && first.starts_with(',') {
            first.remove(0);
        }
        Ok(strings)
    }
}

const PAR_FORMAT_MIN_ROWS: usize = 8_192;
const PAR_FORMAT_MIN_SUBCHUNK: usize = 2_048;

/// Sub-chunk row count for parallel row formatting within `rows_json`, or `None` when serial is faster.
fn parallel_subchunk(rows: usize) -> Option<usize> {
    let threads = rayon::current_num_threads();
    if rows < PAR_FORMAT_MIN_ROWS || threads < 2 {
        return None;
    }
    Some((rows / (threads * 2)).max(PAR_FORMAT_MIN_SUBCHUNK))
}

fn concat_pieces(pieces: &[String]) -> String {
    let mut out = String::with_capacity(pieces.iter().map(String::len).sum());
    for p in pieces { out.push_str(p); }
    out
}

/// Sorted single-column chunks already follow the dictionary's storage order.
/// Collapse duplicate runs before lookup and emit each decoded row directly.
/// Only a backend that returns callbacks out of order needs a scatter buffer.
fn rows_json_sorted_1col<D: Dictionary + Sync + ?Sized>(name: &str, dict: &D, chunk: &[TermId], has_dups: bool) -> Result<String, crate::storage::StorageError> {
    let mut unique = Vec::new();
    let mut runs: Vec<usize> = Vec::new();
    let ids = if has_dups {
        unique.reserve(chunk.len());
        runs.reserve(chunk.len());
        for &id in chunk {
            if unique.last() == Some(&id) {
                *runs.last_mut().unwrap() += 1;
            } else {
                unique.push(id);
                runs.push(1);
            }
        }
        unique.as_slice()
    } else {
        chunk
    };
    let mut out = String::new();
    let mut arena = String::new();
    let mut deferred = Vec::new();
    let mut next = 0;
    let row = |t: TermRef<'_>, dst: &mut String| {
        dst.push_str(",{");
        dst.push_str(name);
        term_ref_json(t, dst);
        dst.push('}');
    };
    dict.with_terms(ids, &mut |i, t| {
        if deferred.is_empty() && i == next {
            if next == 0 {
                // A single unusually long first IRI should not determine the
                // allocation for all 4,096 rows.
                let estimate = match t {
                    TermRef::NamedNode(n) => name.len() + n.as_str().len().min(256) + 32,
                    _ => name.len() + 67,
                };
                out.reserve(chunk.len().saturating_mul(estimate));
            }
            let start = out.len();
            row(t, &mut out);
            if has_dups {
                let end = out.len();
                for _ in 1..runs[i] { out.extend_from_within(start..end); }
            }
            next += 1;
        } else {
            if deferred.is_empty() { deferred.resize(ids.len() - next, 0..0); }
            let start = arena.len();
            row(t, &mut arena);
            deferred[i - next] = start..arena.len();
        }
    })?;
    for (i, range) in deferred.into_iter().enumerate() {
        let count = if has_dups { runs[i + next] } else { 1 };
        for _ in 0..count { out.push_str(&arena[range.clone()]); }
    }
    Ok(out)
}

impl SolutionsWriter {
    /// Sparse, fully bound rows. Sort positions of changes within each column,
    /// then merge those short lists into one dictionary request. A scan's
    /// leading column is already sorted. Columns sharing a value also share
    /// its formatted fragment, even for a large literal.
    fn sparse_rows<const W: usize, D: Dictionary + Sync + ?Sized>(
        &self,
        dict: &D,
        chunk: &[TermId],
    ) -> Result<String, crate::storage::StorageError> {
        debug_assert!(chunk.len() <= u16::MAX as usize && chunk.len().is_multiple_of(W));
        let positions: [Vec<u16>; W] = std::array::from_fn(|col| {
            let mut starts = Vec::with_capacity(chunk.len() / W);
            starts.push(col as u16);
            for p in (col + W..chunk.len()).step_by(W) {
                if chunk[p] != chunk[p - W] { starts.push(p as u16); }
            }
            starts.sort_unstable_by_key(|&p| chunk[usize::from(p)]);
            starts
        });
        let mut pending = positions.each_ref().map(Vec::as_slice);
        let mut codes = vec![0u16; chunk.len()];
        let mut ids = Vec::with_capacity(chunk.len());
        loop {
            let mut least = None;
            for (col, starts) in pending.iter().enumerate() {
                if let Some(&p) = starts.first() {
                    let id = chunk[usize::from(p)];
                    if least.is_none_or(|(_, other)| id < other) { least = Some((col, id)); }
                }
            }
            let Some((col, id)) = least else { break };
            if ids.last() != Some(&id) { ids.push(id); }
            while let Some((&p, rest)) = pending[col].split_first() {
                if chunk[usize::from(p)] != id { break }
                codes[usize::from(p)] = ids.len() as u16;
                pending[col] = rest;
            }
        }
        drop(positions);
        // Code zero repeats the preceding row's value in this column. Until
        // the dictionary fills a span, its end counts occurrences for sizing.
        let mut spans = vec![0..0; ids.len() + 1];
        for i in 0..codes.len() {
            if codes[i] == 0 { codes[i] = codes[i - W]; }
            spans[usize::from(codes[i])].end += 1;
        }
        let fields: [String; W] = std::array::from_fn(|i| {
            let prefix = if i == 0 { ",{" } else { "," };
            format!("{prefix}{}", self.names[i])
        });
        let framing = 1 + fields.iter().map(String::len).sum::<usize>();
        let mut bytes = framing.saturating_mul(chunk.len() / W);
        let mut arena = String::with_capacity(ids.len() * 64);
        dict.with_terms(&ids, &mut |i, term| {
            let start = arena.len();
            term_ref_json(term, &mut arena);
            bytes = bytes.saturating_add((arena.len() - start).saturating_mul(spans[i + 1].end));
            spans[i + 1] = start..arena.len();
        })?;
        drop(ids);
        let mut out = String::new();
        out.try_reserve_exact(bytes).map_err(std::io::Error::other)?;
        for row in codes.as_chunks::<W>().0 {
            for (field, &code) in fields.iter().zip(row) {
                out.push_str(field);
                out.push_str(&arena[spans[usize::from(code)].clone()]);
            }
            out.push('}');
        }
        debug_assert_eq!(out.len(), bytes);
        Ok(out)
    }

    /// For nearby IDs, use an offset table to sort and deduplicate in linear time.
    /// Before lookup each lane holds an occurrence count. The callback replaces it
    /// with the index of the formatted term and contributes its exact output size.
    fn dense_rows<D: Dictionary + Sync + ?Sized>(
        &self,
        dict: &D,
        chunk: &[TermId],
    ) -> Result<Option<String>, crate::storage::StorageError> {
        // A cell count and a dictionary position must each fit in u16.
        // At most three lanes per cell keeps the table plus bitmap below
        // the size of the unsorted TermId buffer used by the general path.
        let width = self.names.len();
        if width < 2 || !(512..=u16::MAX as usize).contains(&chunk.len()) { return Ok(None) }
        let (first, last) = chunk.iter().fold((u64::MAX, 0), |(lo, hi), &TermId(x)| (lo.min(x), hi.max(x)));
        if first == UNBOUND.0 || last - first >= chunk.len() as u64 * 3 { return Ok(None) }
        let lane = |id: TermId| (id.0 - first) as usize;
        let mut index = vec![0u16; (last - first) as usize + 1];
        let mut words = vec![0u64; index.len().div_ceil(64)];
        for &id in chunk {
            let pos = lane(id);
            index[pos] += 1;
            words[pos / 64] |= 1 << (pos % 64);
        }
        // Visit set bits in order for the dictionary's sorted batch reader.
        let mut ids = Vec::with_capacity(words.iter().map(|bits| bits.count_ones() as usize).sum());
        for (word, mut bits) in words.into_iter().enumerate() {
            while bits != 0 {
                ids.push(TermId(first + (64 * word + bits.trailing_zeros() as usize) as u64));
                bits &= bits - 1;
            }
        }
        let mut arena = String::with_capacity(ids.len() * 64);
        let mut spans = vec![0..0; ids.len()];
        // Each row adds ",{", a closing brace and width - 1 field separators.
        let framing = 2 + width + self.names.iter().map(String::len).sum::<usize>();
        let mut bytes = framing.saturating_mul(chunk.len() / width);
        dict.with_terms(&ids, &mut |i, t| {
            let start = arena.len();
            term_ref_json(t, &mut arena);
            spans[i] = start..arena.len();
            let slot = &mut index[lane(ids[i])];
            bytes = bytes.saturating_add(usize::from(*slot).saturating_mul(arena.len() - start));
            *slot = i as u16;
        })?;
        drop(ids);
        let mut out = String::new();
        out.try_reserve_exact(bytes).map_err(std::io::Error::other)?;
        let fragment = |id| &arena[spans[usize::from(index[lane(id)])].clone()];
        // A join often varies only the leading binding. Reuse the bytes of
        // an unchanged suffix directly from the output, even for large literals.
        let mut suffix = 0..0;
        let mut previous: &[TermId] = &[];
        let head = format!(",{{{}", self.names[0]);
        for row in chunk.chunks_exact(width) {
            out.push_str(&head);
            out.push_str(fragment(row[0]));
            if &row[1..] == previous {
                out.extend_from_within(suffix.clone());
            } else {
                let start = out.len();
                for (name, &id) in self.names[1..].iter().zip(&row[1..]) {
                    out.push(',');
                    out.push_str(name);
                    out.push_str(fragment(id));
                }
                out.push('}');
                previous = &row[1..];
                suffix = start..out.len();
            }
        }
        debug_assert_eq!(out.len(), bytes);
        Ok(Some(out))
    }

    /// The JSON rows of one chunk of ids (each row starts with a comma).
    fn rows_json<D: Dictionary + Sync + ?Sized>(&self, sol: &IdSolutions, dict: &D, chunk: &[TermId]) -> Result<String, crate::storage::StorageError> {
        let w = self.names.len();
        let has_scratch = !sol.scratch.is_empty();
        // Single-column non-decreasing chunks (e.g. a single-variable index scan like LUBM q14, or a star-center
        // projection like WatDiv C3) need neither sorting nor hash-map lookups.
        if w == 1 && !has_scratch && chunk.first().is_none_or(|&id| id != UNBOUND) {
            let mut non_decreasing = true;
            let mut has_dups = false;
            for p in chunk.windows(2) {
                if p[0] > p[1] { non_decreasing = false; break }
                if p[0] == p[1] { has_dups = true }
            }
            if non_decreasing {
                return rows_json_sorted_1col(&self.names[0], dict, chunk, has_dups);
            }
        }
        // Decode every distinct stored ID of this chunk with one batched dictionary call (one cache access per
        // dictionary block on disk), then assemble rows in their original order. Callbacks may arrive in any
        // order; an error discards the whole chunk.
        if !has_scratch && let Some(out) = self.dense_rows(dict, chunk)? {
            return Ok(out);
        }
        let all_stored = !has_scratch && !chunk.contains(&UNBOUND);
        // Keep the merge and position codes bounded. Wider or incomplete
        // results continue through the general distinct-ID path below.
        if all_stored && (512..=u16::MAX as usize).contains(&chunk.len()) {
            match w {
                2 => return self.sparse_rows::<2, _>(dict, chunk),
                3 => return self.sparse_rows::<3, _>(dict, chunk),
                _ => {}
            }
        }
        let mut distinct: Vec<TermId> = if all_stored && w > 1 && chunk.len() >= 256 {
            // Join results frequently repeat all but one binding. Drop consecutive
            // repeats in each column before sorting, while retaining original rows.
            let mut ids = Vec::with_capacity(chunk.len());
            ids.extend_from_slice(&chunk[..w]);
            ids.extend(chunk[w..].iter().zip(chunk).filter_map(|(&id, &prev)| (id != prev).then_some(id)));
            ids
        } else if all_stored {
            chunk.to_vec()
        } else {
            chunk.iter().copied().filter(|id| *id != UNBOUND && !(has_scratch && sol.scratch.contains_key(id))).collect()
        };
        distinct.sort_unstable();
        distinct.dedup();
        // Fragments go into one arena string (no allocation per term); `spans` maps each ID to its slice in O(1).
        let mut arena = String::with_capacity(distinct.len() * 64);
        let mut spans: crate::id_hash::IdMap<(u32, u32)> =
            crate::id_hash::IdMap::with_capacity_and_hasher(distinct.len(), Default::default());
        dict.with_terms(&distinct, &mut |i, t| {
            let start = arena.len();
            term_ref_json(t, &mut arena);
            spans.insert(distinct[i], (start as u32, arena.len() as u32));
        })?;
        let avg_term = arena.len().checked_div(distinct.len()).unwrap_or(64);
        let var_bytes: usize = self.names.iter().map(String::len).sum();
        let row_est = 3 + var_bytes + w.saturating_mul(avg_term + 1);
        let write_rows = |sub_chunk: &[TermId], out: &mut String| {
            if !has_scratch {
                let fragment = |id| {
                    let (a, b) = spans[&id];
                    &arena[a as usize..b as usize]
                };
                if all_stored && w > 1 && distinct.len() <= sub_chunk.len() / 2 {
                    // Cache the previous fragment per column to skip repeated hash probes.
                    let mut fields = vec![(UNBOUND, ""); w];
                    for row in sub_chunk.chunks_exact(w) {
                        self.row_ids(row, out, true, |i, id| {
                            if fields[i].0 != id { fields[i] = (id, fragment(id)); }
                            fields[i].1
                        });
                    }
                } else {
                    for row in sub_chunk.chunks_exact(w) {
                        self.row_ids(row, out, all_stored, |_, id| fragment(id));
                    }
                }
                return;
            }
            for row in sub_chunk.chunks_exact(w) {
                self.row(row.iter().map(|&id| (id != UNBOUND).then_some(id)), out, |id, out| {
                    if let Some(t) = sol.scratch.get(&id) {
                        term_json(t, out);
                    } else {
                        let &(a, b) = &spans[&id];
                        out.push_str(&arena[a as usize..b as usize]);
                    }
                });
            }
        };
        let chunk_rows = chunk.len() / w;
        if let Some(sub_rows) = parallel_subchunk(chunk_rows).filter(|&s| s < chunk_rows) {
            use rayon::prelude::*;
            let pieces: Vec<String> = chunk.par_chunks(sub_rows * w).map(|sub_chunk| {
                let mut piece = String::with_capacity((sub_chunk.len() / w).saturating_mul(row_est));
                write_rows(sub_chunk, &mut piece);
                piece
            }).collect();
            return Ok(concat_pieces(&pieces));
        }
        let mut out = String::with_capacity(chunk_rows.saturating_mul(row_est));
        write_rows(chunk, &mut out);
        Ok(out)
    }
}

// ---- SPARQL 1.2 Query Results CSV and TSV (task #104; draft of 2026-11-16, fixtures in tests/fixtures/rdf12-results) ----

/// Numeric and boolean literals whose lexical form is already a Turtle token print without quotes or datatype
/// (`123`, `1.5`, `1.5e3`, `true`), as in the spec's TSV examples.
fn turtle_bare(datatype: &str, v: &str) -> bool {
    let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    fn signed(s: &str) -> &str { s.strip_prefix(['+', '-']).unwrap_or(s) }
    match datatype {
        "http://www.w3.org/2001/XMLSchema#integer" => digits(signed(v)),
        "http://www.w3.org/2001/XMLSchema#decimal" => { let u = signed(v); match u.split_once('.') { Some((a, b)) => digits(b) && (a.is_empty() || digits(a)), None => false } }
        "http://www.w3.org/2001/XMLSchema#double" => {
            let u = signed(v);
            match u.split_once(['e', 'E']) {
                Some((m, e)) => digits(signed(e)) && (digits(m) || m.split_once('.').is_some_and(|(a, b)| (a.is_empty() || digits(a)) && (b.is_empty() || digits(b)) && !(a.is_empty() && b.is_empty()))),
                None => false,
            }
        }
        "http://www.w3.org/2001/XMLSchema#boolean" => v == "true" || v == "false",
        _ => false,
    }
}

/// Turtle-style term for TSV: `<iri>`, `_:label`, `"lex"`, `"lex"@lang`, `"lex"@lang--dir`, `"lex"^^<dt>`, `<<( s p o )>>`.
fn tsv_term(t: TermRef<'_>, out: &mut String) {
    match t {
        TermRef::NamedNode(n) => { out.push('<'); out.push_str(n.as_str()); out.push('>'); }
        TermRef::BlankNode(b) => { out.push_str("_:"); out.push_str(b.as_str()); }
        TermRef::Literal(l) if turtle_bare(l.datatype().as_str(), l.value()) => out.push_str(l.value()),
        TermRef::Literal(l) => {
            out.push('"');
            for c in l.value().chars() {
                match c {
                    '"' => out.push_str("\\\""),
                    '\\' => out.push_str("\\\\"),
                    '\n' => out.push_str("\\n"),
                    '\r' => out.push_str("\\r"),
                    '\t' => out.push_str("\\t"),
                    c => out.push(c),
                }
            }
            out.push('"');
            if let Some(lang) = l.language() {
                out.push('@'); out.push_str(lang);
                #[cfg(feature = "rdf-12")]
                if let Some(dir) = l.direction() { out.push_str("--"); out.push_str(direction_str(dir)); }
            } else if l.datatype() != triplelight_rdf::vocab::xsd::STRING {
                out.push_str("^^<"); out.push_str(l.datatype().as_str()); out.push('>');
            }
        }
        #[cfg(feature = "rdf-12")]
        TermRef::Triple(t) => {
            out.push_str("<<( ");
            match t.subject.as_ref() {
                triplelight_rdf::NamedOrBlankNodeRef::NamedNode(n) => tsv_term(TermRef::NamedNode(n), out),
                triplelight_rdf::NamedOrBlankNodeRef::BlankNode(b) => tsv_term(TermRef::BlankNode(b), out),
            }
            out.push(' '); tsv_term(TermRef::NamedNode(t.predicate.as_ref()), out);
            out.push(' '); tsv_term(t.object.as_ref(), out);
            out.push_str(" )>>");
        }
    }
}

/// True if an RFC 4180 CSV field containing `s` must be wrapped in double quotes.
fn csv_needs_quote(s: &str) -> bool {
    // Independent byte comparisons let the common clean-field scan vectorize.
    s.as_bytes().iter().fold(false, |any, &b| any | (b == b',') | (b == b'"') | (b == b'\n') | (b == b'\r'))
}

/// Append `s` to `out`, replacing each `"` with `quote_rep` without allocating.
fn push_escaped_quotes(s: &str, quote_rep: &str, out: &mut String) {
    let mut rest = s;
    while let Some(i) = rest.find('"') {
        out.push_str(&rest[..i]);
        out.push_str(quote_rep);
        rest = &rest[i + 1..];
    }
    out.push_str(rest);
}

/// True if formatting `t` as a CSV field produces a comma, quote, or line break requiring RFC 4180 quoting.
fn csv_term_needs_quote(t: TermRef<'_>, inner: bool) -> bool {
    match t {
        TermRef::NamedNode(n) => csv_needs_quote(n.as_str()),
        TermRef::BlankNode(b) => csv_needs_quote(b.as_str()),
        TermRef::Literal(l) => inner || csv_needs_quote(l.value()),
        #[cfg(feature = "rdf-12")]
        TermRef::Triple(t) => {
            let s = match t.subject.as_ref() {
                triplelight_rdf::NamedOrBlankNodeRef::NamedNode(n) => TermRef::NamedNode(n),
                triplelight_rdf::NamedOrBlankNodeRef::BlankNode(b) => TermRef::BlankNode(b),
            };
            csv_term_needs_quote(s, true)
                || csv_term_needs_quote(TermRef::NamedNode(t.predicate.as_ref()), true)
                || csv_term_needs_quote(t.object.as_ref(), true)
        }
    }
}

/// Lexical form for CSV written directly into `out`: the IRI, `_:label`, or the literal's lexical value, with no type
/// markers. A triple term is `<<( s p o )>>` with each part in this form, except that a literal part is wrapped in
/// double quotes with embedded quotes doubled (as in the draft's example). When `outer_quoted` is true, every emitted
/// `"` is doubled once more for the enclosing RFC 4180 field quotes.
fn csv_term_escaped(t: TermRef<'_>, inner: bool, outer_quoted: bool, out: &mut String) {
    match t {
        TermRef::NamedNode(n) => {
            if outer_quoted { push_escaped_quotes(n.as_str(), "\"\"", out); } else { out.push_str(n.as_str()); }
        }
        TermRef::BlankNode(b) => {
            out.push_str("_:");
            if outer_quoted { push_escaped_quotes(b.as_str(), "\"\"", out); } else { out.push_str(b.as_str()); }
        }
        TermRef::Literal(l) if inner => {
            if outer_quoted {
                out.push_str("\"\"");
                push_escaped_quotes(l.value(), "\"\"\"\"", out);
                out.push_str("\"\"");
            } else {
                out.push('"');
                push_escaped_quotes(l.value(), "\"\"", out);
                out.push('"');
            }
        }
        TermRef::Literal(l) => {
            if outer_quoted { push_escaped_quotes(l.value(), "\"\"", out); } else { out.push_str(l.value()); }
        }
        #[cfg(feature = "rdf-12")]
        TermRef::Triple(t) => {
            out.push_str("<<( ");
            match t.subject.as_ref() {
                triplelight_rdf::NamedOrBlankNodeRef::NamedNode(n) => csv_term_escaped(TermRef::NamedNode(n), true, outer_quoted, out),
                triplelight_rdf::NamedOrBlankNodeRef::BlankNode(b) => csv_term_escaped(TermRef::BlankNode(b), true, outer_quoted, out),
            }
            out.push(' ');
            csv_term_escaped(TermRef::NamedNode(t.predicate.as_ref()), true, outer_quoted, out);
            out.push(' ');
            csv_term_escaped(t.object.as_ref(), true, outer_quoted, out);
            out.push_str(" )>>");
        }
    }
}

/// Write a term as an RFC 4180 CSV field directly into `out` without allocating.
fn csv_term_field(t: TermRef<'_>, out: &mut String) {
    if csv_term_needs_quote(t, false) {
        out.push('"');
        csv_term_escaped(t, false, true, out);
        out.push('"');
    } else {
        csv_term_escaped(t, false, false, out);
    }
}

/// RFC 4180 field: quoted, with quotes doubled, when it holds a comma, a quote or a line break.
fn csv_field(s: &str, out: &mut String) {
    if csv_needs_quote(s) {
        out.push('"');
        push_escaped_quotes(s, "\"\"", out);
        out.push('"');
    } else {
        out.push_str(s);
    }
}

/// SPARQL Results text formats. CSV fields contain lexical values, TSV
/// fields retain RDF term syntax. Neither format has a footer that could
/// distinguish a failed dictionary read from a complete answer.
#[derive(Clone, Copy)]
pub enum Delimited { Csv, Tsv }

impl Delimited {
    fn content_type(self) -> &'static str {
        match self {
            Self::Csv => "text/csv; charset=utf-8",
            Self::Tsv => "text/tab-separated-values; charset=utf-8",
        }
    }

    fn separator(self) -> char { match self { Self::Csv => ',', Self::Tsv => '\t' } }
    fn newline(self) -> &'static str { match self { Self::Csv => "\r\n", Self::Tsv => "\n" } }

    fn header(self, vars: &[Variable]) -> String {
        let mut out = String::new();
        for (i, var) in vars.iter().enumerate() {
            if i > 0 { out.push(self.separator()); }
            match self {
                Self::Csv => csv_field(var.as_str(), &mut out),
                Self::Tsv => { out.push('?'); out.push_str(var.as_str()); }
            }
        }
        out.push_str(self.newline());
        out
    }

    fn field(self, term: TermRef<'_>, out: &mut String) {
        match self { Self::Csv => csv_term_field(term, out), Self::Tsv => tsv_term(term, out) }
    }

    fn serialize(self, result: &QueryResult) -> Option<(&'static str, String)> {
        let QueryResult::Solutions { vars, rows } = result else { return None };
        let mut out = self.header(vars);
        for row in rows {
            for (i, cell) in row.iter().enumerate() {
                if i > 0 { out.push(self.separator()); }
                if let Some(term) = cell { self.field(term.as_ref(), &mut out); }
            }
            out.push_str(self.newline());
        }
        Some((self.content_type(), out))
    }

    /// Formats a SELECT against its original dictionary. Retain the complete
    /// text until every batch succeeds, without materializing owned RDF rows.
    pub fn serialize_ids<D: Dictionary + Sync + ?Sized>(
        self, sol: &IdSolutions, dict: &D,
    ) -> Result<(&'static str, String), crate::storage::StorageError> {
        use rayon::prelude::*;
        let mut out = self.header(&sol.vars);
        let width = sol.width();
        if width == 0 {
            for _ in 0..sol.len() { out.push_str(self.newline()); }
        } else if !sol.is_empty() {
            // Bound temporary storage by cells too, even on wide projections.
            let batch = width * (16_384 / width).clamp(1, 4096);
            if sol.ids.len() <= batch {
                self.batch(sol, dict, &sol.ids, &mut out)?;
            } else {
                let window = batch * (2 * rayon::current_num_threads()).min(32);
                for part in sol.ids.chunks(window) {
                    let pieces: Vec<String> = part.par_chunks(batch).map(|ids| {
                        let mut piece = String::new();
                        self.batch(sol, dict, ids, &mut piece)?;
                        Ok::<_, crate::storage::StorageError>(piece)
                    }).collect::<Result<_, _>>()?;
                    out.try_reserve(pieces.iter().map(String::len).sum()).map_err(std::io::Error::other)?;
                    for piece in pieces { out.push_str(&piece); }
                }
            }
        }
        Ok((self.content_type(), out))
    }

    // Format each distinct term once. Scatter slices to the original cells
    // because the dictionary may visit the requested IDs in any order.
    fn batch<D: Dictionary + Sync + ?Sized>(
        self, sol: &IdSolutions, dict: &D, ids: &[TermId], out: &mut String,
    ) -> Result<(), crate::storage::StorageError> {
        let width = sol.width();
        let mut bytes = 0usize;
        let mut arena = String::new();
        let mut spans = vec![0..0; ids.len()];
        let mut record = |positions: &[usize], term: TermRef<'_>| {
            let start = arena.len();
            self.field(term, &mut arena);
            bytes = bytes.saturating_add((arena.len() - start).saturating_mul(positions.len()));
            for &p in positions { spans[p] = start..arena.len(); }
        };
        let mut prefix = 0;
        if width == 1 && sol.scratch.is_empty() && ids.first() != Some(&UNBOUND) && ids.windows(2).all(|w| w[0] < w[1]) {
            // An ordered scan can usually write straight into the batch.
            // Any callbacks that arrive early still use the ordinary spans.
            dict.with_terms(ids, &mut |i, term| {
                if i == prefix {
                    self.field(term, out);
                    out.push_str(self.newline());
                    prefix += 1;
                } else {
                    record(&[i], term);
                }
            })?;
            if prefix == ids.len() { return Ok(()) }
        } else {
            let mut order: Vec<usize> = (0..ids.len()).filter(|&p| ids[p] != UNBOUND).collect();
            order.sort_unstable_by_key(|&p| ids[p]);
            let mut stored = Vec::new();
            let mut groups = Vec::new();
            for positions in order.chunk_by(|&a, &b| ids[a] == ids[b]) {
                let id = ids[positions[0]];
                if let Some(term) = sol.scratch.get(&id) {
                    record(positions, term.as_ref());
                } else {
                    stored.push(id);
                    groups.push(positions);
                }
            }
            if !stored.is_empty() {
                dict.with_terms(&stored, &mut |i, term| record(groups[i], term))?;
            }
        }
        let rows = (ids.len() - prefix) / width;
        bytes = bytes.saturating_add((width - 1 + self.newline().len()) * rows);
        out.try_reserve_exact(bytes).map_err(std::io::Error::other)?;
        for row in spans[prefix..].chunks_exact(width) {
            for (i, span) in row.iter().enumerate() {
                if i > 0 { out.push(self.separator()); }
                out.push_str(&arena[span.clone()]);
            }
            out.push_str(self.newline());
        }
        Ok(())
    }
}

/// SPARQL Results TSV for a solutions result, with a header of tab-separated
/// variable names and an empty field for each unbound cell.
pub fn serialize_tsv(r: &QueryResult) -> Option<(&'static str, String)> { Delimited::Tsv.serialize(r) }

/// SPARQL Results CSV for a solutions result. Fields contain lexical values
/// (lossy by design), with an empty field for each unbound cell.
pub fn serialize_csv(r: &QueryResult) -> Option<(&'static str, String)> { Delimited::Csv.serialize(r) }

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight_rdf::{BlankNode, Literal, NamedNode};

    fn iri(s: &str) -> Term { NamedNode::new_unchecked(s).into() }
    fn lit(s: &str) -> Term { Literal::new_simple_literal(s).into() }
    fn result(vars: &[&str], rows: Vec<Vec<Option<Term>>>) -> QueryResult {
        QueryResult::Solutions { vars: vars.iter().map(|v| Variable::new_unchecked(*v)).collect(), rows }
    }
    fn lf(s: &str) -> String { s.replace("\r\n", "\n") }

    /// `esc` copies clean runs whole; it must write exactly what the earlier char-by-char escaper wrote.
    #[test]
    fn esc_matches_the_char_by_char_escaper() {
        fn reference(s: &str) -> String {
            let mut out = String::from('"');
            for c in s.chars() {
                match c {
                    '"' => out.push_str("\\\""),
                    '\\' => out.push_str("\\\\"),
                    '\n' => out.push_str("\\n"),
                    '\r' => out.push_str("\\r"),
                    '\t' => out.push_str("\\t"),
                    c if (c as u32) < 0x20 => { let _ = write!(out, "\\u{:04x}", c as u32); }
                    c => out.push(c),
                }
            }
            out.push('"');
            out
        }
        let all_controls: String = (0u8..0x20).map(char::from).collect();
        for s in ["", "http://www.Department0.University0.edu/UndergraduateStudent123", "\"", "\\", "a\"b\\c\nd\re\tf",
                  "\u{0}\u{1}\u{1f}\u{7f}", "Grüße, 東京 😀 \"quoted\"\n", "\u{7f}\u{80}\u{2028}\u{2029}", "trailing\\", "\"leading",
                  all_controls.as_str(), "x\u{1b}[0m😀\u{0}"] {
            let mut got = String::new();
            esc(s, &mut got);
            assert_eq!(got, reference(s), "{s:?}");
        }
    }

    /// The mixed example of the SPARQL 1.2 CSV/TSV drafts (2026-11-16), without the directional literal.
    fn mixed() -> QueryResult {
        let b = |l: &str| -> Term { BlankNode::new_unchecked(l).into() };
        result(&["x", "literal"], vec![
            vec![Some(iri("http://example/x")), Some(lit("String"))],
            vec![Some(iri("http://example/x")), Some(lit("String-with-dquote\""))],
            vec![Some(b("b0")), Some(lit("Blank node"))],
            vec![None, Some(lit("Missing 'x'"))],
            vec![None, None],
            vec![Some(iri("http://example/x")), None],
            vec![Some(b("b1")), Some(Literal::new_language_tagged_literal_unchecked("String-with-lang", "en").into())],
            vec![Some(b("b1")), Some(Literal::new_typed_literal("123", NamedNode::new_unchecked("http://www.w3.org/2001/XMLSchema#integer")).into())],
        ])
    }

    #[test]
    fn tsv_follows_the_spec_example() {
        let (ct, body) = serialize_tsv(&mixed()).unwrap();
        assert_eq!(ct, "text/tab-separated-values; charset=utf-8");
        assert_eq!(body, "?x\t?literal\n<http://example/x>\t\"String\"\n<http://example/x>\t\"String-with-dquote\\\"\"\n_:b0\t\"Blank node\"\n\t\"Missing 'x'\"\n\t\n<http://example/x>\t\n_:b1\t\"String-with-lang\"@en\n_:b1\t123\n");
    }

    #[test]
    fn csv_follows_the_spec_example() {
        let (ct, body) = serialize_csv(&mixed()).unwrap();
        assert_eq!(ct, "text/csv; charset=utf-8");
        assert_eq!(lf(&body), "x,literal\nhttp://example/x,String\nhttp://example/x,\"String-with-dquote\"\"\"\n_:b0,Blank node\n,Missing 'x'\n,\nhttp://example/x,\n_:b1,String-with-lang\n_:b1,123\n");
    }

    #[test]
    fn boolean_and_graph_results_have_no_csv_or_tsv_form() {
        assert!(serialize_tsv(&QueryResult::Boolean(true)).is_none());
        assert!(serialize_csv(&QueryResult::Boolean(true)).is_none());
    }

    use std::collections::HashMap;
    use std::sync::atomic::{AtomicUsize, Ordering};
    struct MapDict {
        terms: HashMap<TermId, Term>,
        decoded: AtomicUsize,
        cancel: Option<crate::Interrupt>,
    }
    impl Dictionary for MapDict {
        fn lookup(&self, _: &Term) -> Result<Option<TermId>, crate::storage::StorageError> { Ok(None) }
        fn resolve(&self, id: TermId) -> Result<Term, crate::storage::StorageError> {
            self.terms.get(&id).cloned().ok_or_else(|| crate::storage::StorageError::other("missing"))
        }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), crate::storage::StorageError> {
            f(self.resolve(id)?.as_ref());
            Ok(())
        }
        // Deliver callbacks in reverse order to check that both result formats restore input order.
        fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, TermRef<'_>)) -> Result<(), crate::storage::StorageError> {
            self.decoded.fetch_add(ids.len(), Ordering::Relaxed);
            for (i, &id) in ids.iter().enumerate().rev() {
                f(i, self.resolve(id)?.as_ref());
                if let Some(stop) = &self.cancel { stop.cancel(); }
            }
            Ok(())
        }
    }

    fn sample_dictionary() -> MapDict {
        MapDict {
            terms: HashMap::from([
                (TermId(1), iri("http://example/s1")),
                (TermId(2), iri("http://example/s2")),
                (TermId(3), lit("hello \"world\"\n")),
                (TermId(4), Literal::new_typed_literal("42", NamedNode::new_unchecked("http://www.w3.org/2001/XMLSchema#integer")).into()),
            ]),
            decoded: AtomicUsize::new(0),
            cancel: None,
        }
    }

    fn check_delimited(sol: IdSolutions, dict: &MapDict) {
        let csv = Delimited::Csv.serialize_ids(&sol, dict).unwrap();
        let tsv = Delimited::Tsv.serialize_ids(&sol, dict).unwrap();
        let owned = sol.decode(dict);
        assert_eq!(csv, serialize_csv(&owned).unwrap());
        assert_eq!(tsv, serialize_tsv(&owned).unwrap());
    }

    #[test]
    fn delimited_batches_preserve_order_duplicates_and_unbound_cells() {
        let mut dict = sample_dictionary();
        dict.terms.insert(TermId(5), BlankNode::new_unchecked("b1").into());
        dict.terms.insert(TermId(6), lit("東, \"\r\n\\\t"));
        dict.terms.insert(TermId(7), lit(""));
        dict.terms.insert(TermId(8), Literal::new_typed_literal("007x", triplelight_rdf::vocab::xsd::INTEGER).into());
        let computed = TermId(crate::SCRATCH | 1);
        let term: Term = Literal::new_language_tagged_literal_unchecked("é, \"quote\"", "fr").into();
        let rows = 17_125;
        let ids = (0..rows as u64).flat_map(|i| [
            TermId(i % 9), TermId((i / 2) % 9), if i % 7 == 0 { UNBOUND } else { computed },
            TermId(3), TermId(4),
        ]).collect();
        let vars = ["x", "y", "z", "text", "n"].map(Variable::new_unchecked).to_vec();
        check_delimited(IdSolutions { vars, rows, ids, scratch: HashMap::from([(computed, term)]) }, &dict);

        // Even strictly sorted IDs can be delivered in reverse dictionary order.
        let vars = vec![Variable::new_unchecked("v")];
        let ids = (1..=8).map(TermId).collect();
        check_delimited(IdSolutions { vars, rows: 8, ids, scratch: HashMap::new() }, &dict);
    }

    #[test]
    fn delimited_empty_projections_and_empty_fields_keep_their_row_count() {
        let dict = sample_dictionary();
        for format in [Delimited::Csv, Delimited::Tsv] {
            let mut sol = IdSolutions { vars: vec![], rows: 3, ids: vec![], scratch: HashMap::new() };
            assert_eq!(format.serialize_ids(&sol, &dict).unwrap().1, format.newline().repeat(4));
            sol.vars = vec![Variable::new_unchecked("x")];
            sol.ids = vec![UNBOUND; 3];
            let body = format.serialize_ids(&sol, &dict).unwrap().1;
            assert_eq!(body, format.header(&sol.vars) + &format.newline().repeat(3));
            sol.rows = 0;
            sol.ids.clear();
            assert_eq!(format.serialize_ids(&sol, &dict).unwrap().1, format.header(&sol.vars));
        }
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 0);
    }

    #[test]
    fn delimited_reads_once_per_distinct_id_in_a_batch_and_discards_partial_errors() {
        let vars = ["x", "y"].map(Variable::new_unchecked).to_vec();
        let mut sol = IdSolutions {
            vars, rows: 4096, ids: [TermId(1), TermId(2)].repeat(4096), scratch: HashMap::new(),
        };
        for format in [Delimited::Csv, Delimited::Tsv] {
            let dict = sample_dictionary();
            format.serialize_ids(&sol, &dict).unwrap();
            assert_eq!(dict.decoded.load(Ordering::Relaxed), 2);
            // The dictionary returns id 2 before it fails to read id 1.
            let mut broken = sample_dictionary();
            broken.terms.remove(&TermId(1));
            assert!(format.serialize_ids(&sol, &broken).unwrap_err().to_string().contains("missing"));
        }
        sol.ids.extend([TermId(1), TermId(99)]);
        sol.rows += 1;
        assert!(Delimited::Csv.serialize_ids(&sol, &sample_dictionary()).is_err());
    }

    // One full preflight batch, then a failed block. Only the subject
    // column can be decoded completely in the first batch.
    impl crate::Snapshot for MapDict {
        fn count(&self, _: crate::Perm, _: &[TermId]) -> std::io::Result<u64> { Ok(1_000_000) }
        fn seek(&self, _: crate::Perm, _: &[TermId], _: TermId) -> std::io::Result<Option<TermId>> { unreachable!() }
        fn scan<'a>(&'a self, _: crate::Perm, _: &[TermId]) -> Box<dyn Iterator<Item = std::io::Result<crate::model::TripleBatch>> + 'a> {
            let b = crate::model::TripleBatch { cols: [
                vec![TermId(1); 4096], vec![TermId(2); 4096], (3..4099).map(TermId).collect(),
            ] };
            Box::new([Ok(b), Err(std::io::Error::other("bad block"))].into_iter())
        }
    }

    #[test]
    fn direct_scan_stops_on_dict_or_scan_failure_without_a_trailer() {
        let snap = sample_dictionary();
        let opts = crate::Options { raw_ids: true, ..Default::default() };
        for (col, error) in [("o", "missing"), ("s", "bad block")] {
            let q = format!("SELECT ?{col} {{ ?s ?p ?o }}");
            let JsonQuery::Scan(scan) = query_for_json(&snap, &q, &opts).unwrap() else { panic!("{q}") };
            let mut windows = scan.windows(&snap);
            if col == "s" {
                let first = windows.next().unwrap().unwrap().concat();
                assert!(first.starts_with(r#"{"head""#));
                assert!(!first.ends_with("]}}"));
            }
            assert_eq!(windows.next().unwrap().unwrap_err().to_string(), error);
            assert!(windows.next().is_none());
        }
    }

    #[test]
    fn reverse_batches_preserve_runs_scratch_and_unbound_cells() {
        let dict = sample_dictionary();
        let scratch = TermId(crate::SCRATCH | 1);
        let computed: Term = Literal::new_simple_literal("computed").into();
        let n = 8195;
        let ids = (0..n as u64).flat_map(|i| [
            TermId(i % 3 + 1), TermId((i / 101) % 3 + 1),
            if i % 13 == 0 { UNBOUND } else { scratch },
            if i % 3 == 0 { TermId(2) } else { UNBOUND },
        ]).collect::<Vec<_>>();
        let expected = ids.as_chunks::<4>().0.iter().map(|row| row.iter().map(|&id| {
            if id == UNBOUND { None }
            else if id == scratch { Some(computed.clone()) }
            else { Some(dict.terms[&id].clone()) }
        }).collect::<Vec<_>>()).collect::<Vec<_>>();
        let sol = IdSolutions {
            vars: ["a", "b", "c", "d"].map(Variable::new_unchecked).to_vec(),
            ids, scratch: HashMap::from([(scratch, computed)]), rows: n,
        };
        let QueryResult::Solutions { rows, .. } = sol.decode(&dict) else { unreachable!() };
        assert_eq!(rows, expected);
        assert!((n..2 * n).contains(&dict.decoded.load(Ordering::Relaxed)), "a repeated column should read one term per run");
    }

    #[test]
    fn an_error_after_partial_callbacks_discards_all_rows() {
        for vars in [vec![Variable::new_unchecked("x")], ["x", "y"].map(Variable::new_unchecked).to_vec()] {
            let mut ids = vec![TermId(1); 5000 * vars.len()];
            ids[4151 * vars.len() - 1] = TermId(99);
            let sol = IdSolutions { vars, rows: 5000, ids, scratch: HashMap::new() };
            let err = crate::catching_query_failure(|| Ok(sol.decode(&sample_dictionary()))).unwrap_err();
            assert_eq!(err.kind, crate::QueryErrorKind::Storage);
            assert!(err.message.contains("missing"));
        }
    }

    #[test]
    fn interruption_during_a_dictionary_callback_discards_the_answer() {
        // One batch. Cancellation must stop before a second column or
        // before returning the answer when the first column was the last.
        for vars in [vec![Variable::new_unchecked("x")], ["x", "y"].map(Variable::new_unchecked).to_vec()] {
            let mut dict = sample_dictionary();
            dict.cancel = Some(crate::Interrupt::new());
            let ids = vec![TermId(1); 128 * vars.len()];
            let multi = vars.len() > 1;
            let sol = IdSolutions { vars, rows: 128, ids, scratch: HashMap::new() };
            let err = crate::catching_query_failure(|| Ok(sol.decode_with_interrupt(&dict, dict.cancel.as_ref()))).unwrap_err();
            assert_eq!(err.kind, crate::QueryErrorKind::Cancelled);
            if multi { assert_eq!(dict.decoded.load(Ordering::Relaxed), 1); }
        }
    }

    #[test]
    fn serialize_ids_matches_decoded_serialize() {
        let dict = sample_dictionary();
        let scratch_id = TermId(0xe << 60 | 1);
        let scratch = HashMap::from([(scratch_id, lit("computed"))]);
        // 1. Single-column strictly sorted (takes the sorted fast path without RLE).
        let sorted_1col = IdSolutions {
            vars: vec![Variable::new_unchecked("x")],
            ids: vec![TermId(1), TermId(2), TermId(3), TermId(4)],
            scratch: HashMap::new(),
            rows: 4,
        };
        assert_eq!(serialize_ids(&sorted_1col, &dict).unwrap(), serialize(&sorted_1col.decode(&dict)).1);
        // 1b. Single-column non-decreasing with duplicate runs (takes the RLE fast path).
        let rle_1col = IdSolutions {
            vars: vec![Variable::new_unchecked("x")],
            ids: vec![TermId(1), TermId(1), TermId(1), TermId(2), TermId(3), TermId(3), TermId(4), TermId(4), TermId(4), TermId(4)],
            scratch: HashMap::new(),
            rows: 10,
        };
        dict.decoded.store(0, Ordering::Relaxed);
        let body = serialize_ids(&rle_1col, &dict).unwrap();
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 4, "RLE fast path decodes each unique ID once");
        assert_eq!(body, serialize(&rle_1col.decode(&dict)).1);
        // 1c. Single-column all-identical run (RLE edge case: 1 unique ID).
        let all_same_1col = IdSolutions {
            vars: vec![Variable::new_unchecked("x")],
            ids: vec![TermId(3); 7],
            scratch: HashMap::new(),
            rows: 7,
        };
        dict.decoded.store(0, Ordering::Relaxed);
        let body = serialize_ids(&all_same_1col, &dict).unwrap();
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 1, "all-identical RLE decodes 1 unique ID");
        assert_eq!(body, serialize(&all_same_1col.decode(&dict)).1);
        // 1d. Single-column non-decreasing starting with UNBOUND (must fall back to general path).
        let unbound_sorted_1col = IdSolutions {
            vars: vec![Variable::new_unchecked("x")],
            ids: vec![UNBOUND, UNBOUND, TermId(1), TermId(1)],
            scratch: HashMap::new(),
            rows: 4,
        };
        assert_eq!(serialize_ids(&unbound_sorted_1col, &dict).unwrap(), serialize(&unbound_sorted_1col.decode(&dict)).1);
        // 2. Single-column with duplicates, UNBOUND, and scratch (takes the general path).
        let mixed_1col = IdSolutions {
            vars: vec![Variable::new_unchecked("x")],
            ids: vec![TermId(2), UNBOUND, TermId(2), scratch_id, TermId(1)],
            scratch: scratch.clone(),
            rows: 5,
        };
        assert_eq!(serialize_ids(&mixed_1col, &dict).unwrap(), serialize(&mixed_1col.decode(&dict)).1);
        // 3. Multi-column with repeated IDs, UNBOUND, and scratch.
        let multi_col = IdSolutions {
            vars: vec![Variable::new_unchecked("x"), Variable::new_unchecked("y"), Variable::new_unchecked("z")],
            ids: vec![
                TermId(1), TermId(3), UNBOUND,
                TermId(2), TermId(3), scratch_id,
                TermId(1), TermId(4), TermId(2),
            ],
            scratch,
            rows: 3,
        };
        assert_eq!(serialize_ids(&multi_col, &dict).unwrap(), serialize(&multi_col.decode(&dict)).1);
    }

    #[test]
    fn sparse_json_merges_runs_across_columns_and_sizes_large_literals_exactly() {
        for width in [2, 3] {
            let mut dict = sample_dictionary();
            let long = TermId(u64::MAX);
            let delta = TermId(0xd000_0000_0000_0100);
            dict.terms.insert(long, lit(&"東京\n\"".repeat(32_768)));
            dict.terms.insert(delta, BlankNode::new_unchecked("delta").into());
            let vals = [TermId(1), delta, TermId(3), TermId(2)];
            let vars = ["a\"b", "y", "z"].map(Variable::new_unchecked)[..width].to_vec();
            let mut ids = Vec::new();
            for i in 0..1024 {
                let row = [vals[i % 4], vals[(i / 53) % 4], vals[(i % 71) % 4]];
                ids.extend_from_slice(&row[..width]);
            }
            ids[433 * width] = long;
            ids[711 * width + 1] = long;
            let sol = IdSolutions { vars, ids, rows: 1024, scratch: HashMap::new() };
            let mut head = String::new();
            let writer = SolutionsWriter::start(&sol.vars, false, &mut head);
            let body = writer.rows_json(&sol, &dict, &sol.ids).unwrap();
            assert_eq!(dict.decoded.load(Ordering::Relaxed), 5);
            assert!(body.capacity() < 2 * body.len());
            head.push_str(body.strip_prefix(',').unwrap());
            head.push_str("]}}");
            // The mock dictionary delivers the highest ID first. A later
            // failed callback must still discard all of its fragments.
            let missing = dict.terms.remove(&TermId(1)).unwrap();
            assert!(serialize_ids(&sol, &dict).is_err());
            dict.terms.insert(TermId(1), missing);
            assert_eq!(head, serialize(&sol.decode(&dict)).1);
        }
    }

    #[test]
    fn sparse_json_uses_the_last_u16_code() {
        let mut dict = sample_dictionary();
        let ids: Vec<_> = (1..=u64::from(u16::MAX)).map(|i| TermId(i * 100)).collect();
        for &id in &ids { dict.terms.insert(id, iri(&format!("urn:{}", id.0))); }
        let vars = ["a", "b", "c"].map(Variable::new_unchecked);
        let writer = SolutionsWriter::start(&vars, false, &mut String::new());
        let body = writer.sparse_rows::<3, _>(&dict, &ids).unwrap();
        assert_eq!(dict.decoded.load(Ordering::Relaxed), ids.len());
        assert!(body.ends_with(r#""c":{"type":"uri","value":"urn:6553500"}}"#));
    }

    #[test]
    fn dense_json_sizes_skewed_terms_and_reuses_only_matching_suffixes() {
        let mut dict = sample_dictionary();
        // The present IDs straddle bitmap words, near the largest possible ID.
        let id = |i: u64| TermId(u64::MAX - i);
        dict.terms.insert(id(0), iri("urn:a"));
        dict.terms.insert(id(63), lit("x\n\"\\"));
        dict.terms.insert(id(64), Literal::new_language_tagged_literal("café", "fr").unwrap().into());
        dict.terms.insert(id(128), lit(&"漢\n".repeat(65_536)));
        let vars = ["a\"b", "y", "z"].map(Variable::new_unchecked).to_vec();
        let rows = 1024;
        let ids = (0..rows).flat_map(|i| [
            if i % 2 == 0 { id(0) } else { id(64) },
            if i % 31 == 0 { id(0) } else { id(63) },
            if i == 257 { id(128) } else { id(64) },
        ]).collect();
        let sol = IdSolutions { vars, ids, rows, scratch: HashMap::new() };
        let mut head = String::new();
        let writer = SolutionsWriter::start(&sol.vars, false, &mut head);
        let body = writer.dense_rows(&dict, &sol.ids).unwrap().unwrap();
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 4);
        // One large literal occurs just once. Reserving the mean distinct
        // term size for every occurrence would allocate hundreds of MiB.
        assert!(body.capacity() < 2 * body.len());
        head.push_str(body.strip_prefix(',').unwrap());
        head.push_str("]}}");
        assert_eq!(serialize_ids(&sol, &dict).unwrap(), head);
        assert_eq!(head, serialize(&sol.decode(&dict)).1);
    }

    #[test]
    fn dense_json_bounds_counts_and_declines_sparse_or_unbound_ids() {
        let dict = sample_dictionary();
        let vars = ["a", "b", "c"].map(Variable::new_unchecked);
        let writer = SolutionsWriter::start(&vars, false, &mut String::new());
        let mut ids = vec![TermId(1); u16::MAX as usize];
        let body = writer.dense_rows(&dict, &ids).unwrap().unwrap();
        assert_eq!(body.matches("http://example/s1").count(), ids.len());
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 1);
        ids.extend([TermId(1); 3]);
        assert!(writer.dense_rows(&dict, &ids).unwrap().is_none());
        ids.truncate(3000);
        for value in [TermId(u64::MAX), UNBOUND] {
            ids[1] = value;
            assert!(writer.dense_rows(&dict, &ids).unwrap().is_none());
        }
    }

    #[test]
    fn dense_json_discards_partial_callbacks_and_stops_at_a_failed_sink() {
        let mut dict = sample_dictionary();
        let vars = ["x", "y"].map(Variable::new_unchecked).to_vec();
        let ids = [TermId(1), TermId(2)].repeat(512);
        let sol = IdSolutions { vars, ids, rows: 512, scratch: HashMap::new() };
        let mut short = [0u8; 4];
        let result = serialize_ids_to(&sol, &dict, false, &mut short.as_mut_slice());
        assert!(matches!(result, Err(WriteIdsError::Io(_))));
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 0);
        // Reverse callbacks deliver ID 2 successfully before ID 1 fails.
        dict.terms.remove(&TermId(1));
        let mut output = Vec::new();
        let result = serialize_ids_to(&sol, &dict, false, &mut output);
        assert!(matches!(result, Err(WriteIdsError::Storage(_))));
        let mut head = String::new();
        SolutionsWriter::start(&sol.vars, false, &mut head);
        assert_eq!(output, head.as_bytes());
    }

    #[test]
    fn rows_json_parallel_matches_serial_serialize() {
        fn wrap_chunk(vars: &[Variable], rows_body: &str) -> String {
            let mut out = String::new();
            let _ = SolutionsWriter::start(vars, false, &mut out);
            out.push_str(rows_body.strip_prefix(',').unwrap_or(rows_body));
            out.push_str("]}}");
            out
        }

        const N: usize = 10_000;
        let xsd_int = NamedNode::new_unchecked("http://www.w3.org/2001/XMLSchema#integer");
        let mut terms = HashMap::with_capacity(N);
        for i in 0..N {
            let id = TermId(i as u64 + 1);
            let t = match i % 5 {
                0 => iri(&format!("http://www.Department0.University0.edu/UndergraduateStudent{i}")),
                1 => Literal::new_typed_literal(i.to_string(), xsd_int.as_ref()).into(),
                2 => lit(&format!("val \"quoted\" \\ line\n{i}")),
                3 => Literal::new_language_tagged_literal_unchecked(format!("label-{i}"), "en").into(),
                _ => BlankNode::new_unchecked(format!("b{i}")).into(),
            };
            terms.insert(id, t);
        }
        let dict = MapDict { terms, decoded: AtomicUsize::new(0), cancel: None };

        // 1. 1-column strictly ascending (LUBM Q14 pattern).
        let vars_1 = vec![Variable::new_unchecked("x")];
        let sorted_ids: Vec<TermId> = (1..=N as u64).map(TermId).collect();
        let sol_sorted = IdSolutions { vars: vars_1.clone(), ids: sorted_ids, scratch: HashMap::new(), rows: N };
        let mut head = String::new();
        let w1 = SolutionsWriter::start(&vars_1, false, &mut head);
        let body = w1.rows_json(&sol_sorted, &dict, &sol_sorted.ids).unwrap();
        assert_eq!(wrap_chunk(&vars_1, &body), serialize(&sol_sorted.decode(&dict)).1);

        // 2. 1-column non-decreasing RLE (WatDiv C3 pattern: >= 2048 unique IDs across >= 10_000 rows).
        let mut rle_ids = Vec::with_capacity(N);
        for i in 1..=3_500u64 {
            let run = if i <= 3_000 { 3 } else { 2 };
            rle_ids.extend(std::iter::repeat_n(TermId(i), run));
        }
        let rle_rows = rle_ids.len();
        assert!(rle_rows >= N);
        let sol_rle = IdSolutions { vars: vars_1.clone(), ids: rle_ids, scratch: HashMap::new(), rows: rle_rows };
        dict.decoded.store(0, Ordering::Relaxed);
        let body = w1.rows_json(&sol_rle, &dict, &sol_rle.ids).unwrap();
        assert_eq!(dict.decoded.load(Ordering::Relaxed), 3_500);
        assert_eq!(wrap_chunk(&vars_1, &body), serialize(&sol_rle.decode(&dict)).1);

        // 3. 3-column mixed with repeated IDs, UNBOUND, and scratch (LUBM Q9 pattern).
        let scratch_id = TermId(0xe << 60 | 7);
        let scratch = HashMap::from([(scratch_id, lit("computed \"value\""))]);
        let vars_3 = vec![Variable::new_unchecked("s"), Variable::new_unchecked("p"), Variable::new_unchecked("o")];
        let mut multi_ids = Vec::with_capacity(N * 3);
        for i in 0..N as u64 {
            let s = TermId((i * 7) % N as u64 + 1);
            let p = if i % 11 == 0 { UNBOUND } else { TermId((i * 3) % 500 + 1) };
            let o = if i % 13 == 0 { scratch_id } else { TermId((N as u64 - i).max(1)) };
            multi_ids.extend([s, p, o]);
        }
        let sol_multi = IdSolutions { vars: vars_3.clone(), ids: multi_ids, scratch, rows: N };
        let mut head3 = String::new();
        let w3 = SolutionsWriter::start(&vars_3, false, &mut head3);
        let body = w3.rows_json(&sol_multi, &dict, &sol_multi.ids).unwrap();
        assert_eq!(wrap_chunk(&vars_3, &body), serialize(&sol_multi.decode(&dict)).1);
    }

    #[test]
    fn next_chunks_matches_next_piece_and_ordered_matches_out_of_order() {
        use std::collections::HashMap;
        #[derive(Clone, Copy)]
        enum OrderMode { InOrder, PartialOutOfOrder, Reverse }
        struct OrderedDict {
            terms: HashMap<TermId, Term>,
            mode: OrderMode,
        }
        impl Dictionary for OrderedDict {
            fn lookup(&self, _: &Term) -> Result<Option<TermId>, crate::storage::StorageError> { Ok(None) }
            fn resolve(&self, id: TermId) -> Result<Term, crate::storage::StorageError> {
                self.terms.get(&id).cloned().ok_or_else(|| crate::storage::StorageError::other("missing"))
            }
            fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), crate::storage::StorageError> {
                f(self.resolve(id)?.as_ref());
                Ok(())
            }
            fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, TermRef<'_>)) -> Result<(), crate::storage::StorageError> {
                match self.mode {
                    OrderMode::InOrder => {
                        for (i, &id) in ids.iter().enumerate() { f(i, self.resolve(id)?.as_ref()); }
                    }
                    OrderMode::PartialOutOfOrder => {
                        let split = ids.len() / 2;
                        for (i, &id) in ids[..split].iter().enumerate() { f(i, self.resolve(id)?.as_ref()); }
                        for (i, &id) in ids[split..].iter().enumerate().rev() { f(split + i, self.resolve(id)?.as_ref()); }
                    }
                    OrderMode::Reverse => {
                        for (i, &id) in ids.iter().enumerate().rev() { f(i, self.resolve(id)?.as_ref()); }
                    }
                }
                Ok(())
            }
        }
        // An empty projection must stream even though it has no term IDs.
        let empty = IdSolutions { vars: vec![], ids: vec![], scratch: HashMap::new(), rows: 131_073 };
        let dict = OrderedDict { terms: HashMap::new(), mode: OrderMode::Reverse };
        let mut stream = IdsJsonStream::new(&empty, false);
        let mut body = stream.next_piece(&dict).unwrap().unwrap();
        body.push_str(&stream.next_piece(&dict).unwrap().unwrap());
        assert!(stream.has_pending_rows());
        while let Some(piece) = stream.next_piece(&dict).unwrap() { body.push_str(&piece); }
        assert_eq!(body, serialize(&empty.decode(&dict)).1);

        const N: usize = 9_000;
        let mut terms = HashMap::with_capacity(N);
        for i in 1..=N as u64 {
            let t = if i % 3 == 0 { lit(&format!("v\"{i}\"\n")) } else { iri(&format!("http://example/r{i}")) };
            terms.insert(TermId(i), t);
        }
        let ids: Vec<TermId> = (1..=N as u64).map(TermId).collect();
        let sol = IdSolutions { vars: vec![Variable::new_unchecked("x")], ids, scratch: HashMap::new(), rows: N };
        let expected_decoded = serialize(&IdSolutions {
            vars: sol.vars.clone(),
            ids: sol.ids.clone(),
            scratch: HashMap::new(),
            rows: sol.rows,
        }.decode(&OrderedDict { terms: terms.clone(), mode: OrderMode::InOrder })).1;

        for mode in [OrderMode::InOrder, OrderMode::PartialOutOfOrder, OrderMode::Reverse] {
            let dict = OrderedDict { terms: terms.clone(), mode };
            // Mixed run lengths and a partly reversed callback suffix. The
            // first mismatched callback may occur after several direct writes.
            let repeated = IdSolutions {
                vars: sol.vars.clone(),
                ids: (1..=4096).flat_map(|i| std::iter::repeat_n(TermId(i), 1 + i as usize % 5)).collect(),
                scratch: HashMap::new(),
                rows: (1..=4096).map(|i| 1 + i % 5).sum(),
            };
            let mut bytes = Vec::new();
            serialize_ids_to(&repeated, &dict, false, &mut bytes).unwrap();
            assert_eq!(bytes, serialize(&repeated.decode(&dict)).1.as_bytes());

            // A different binding can vary on either side of a run boundary.
            let clustered = IdSolutions {
                vars: ["s", "p", "o"].map(Variable::new_unchecked).to_vec(),
                ids: (0..N as u64).flat_map(|i| [TermId(i + 1), TermId(1 + i / 29), TermId(1 + (i / 31) % 13)]).collect(),
                scratch: HashMap::new(),
                rows: N,
            };
            assert_eq!(serialize_ids(&clustered, &dict).unwrap(), serialize(&clustered.decode(&dict)).1);

            let mut s_chunks = IdsJsonStream::new(&sol, false);
            let mut from_chunks = String::new();
            let mut chunk_count = 0usize;
            while let Some(chunks) = s_chunks.next_chunks(&dict).unwrap() {
                for c in chunks {
                    from_chunks.push_str(&c);
                    chunk_count += 1;
                }
            }
            let mut s_piece = IdsJsonStream::new(&sol, false);
            let mut from_piece = String::new();
            while let Some(piece) = s_piece.next_piece(&dict).unwrap() {
                from_piece.push_str(&piece);
            }
            assert_eq!(from_chunks, from_piece, "next_chunks vs next_piece mismatch");
            assert_eq!(from_chunks, expected_decoded, "decoded parity mismatch");
            assert!(chunk_count >= 5, "expected multiple row chunks plus head and trailer, got {chunk_count}");
        }
        // Empty solution and zero-width solution parity.
        for empty in [
            IdSolutions { vars: vec![Variable::new_unchecked("x")], ids: vec![], scratch: HashMap::new(), rows: 0 },
            IdSolutions { vars: vec![], ids: vec![], scratch: HashMap::new(), rows: 3 },
        ] {
            let dict = OrderedDict { terms: terms.clone(), mode: OrderMode::InOrder };
            let mut sc = IdsJsonStream::new(&empty, false);
            let mut gc = String::new();
            while let Some(cs) = sc.next_chunks(&dict).unwrap() { for c in cs { gc.push_str(&c); } }
            let mut sp = IdsJsonStream::new(&empty, false);
            let mut gp = String::new();
            while let Some(p) = sp.next_piece(&dict).unwrap() { gp.push_str(&p); }
            assert_eq!(gc, gp);
        }
    }

    #[test]
    fn csv_escaping_matches_reference() {
        fn ref_csv_term(t: TermRef<'_>, inner: bool, out: &mut String) {
            match t {
                TermRef::NamedNode(n) => out.push_str(n.as_str()),
                TermRef::BlankNode(b) => { out.push_str("_:"); out.push_str(b.as_str()); }
                TermRef::Literal(l) if inner => { out.push('"'); out.push_str(&l.value().replace('"', "\"\"")); out.push('"'); }
                TermRef::Literal(l) => out.push_str(l.value()),
                #[cfg(feature = "rdf-12")]
                TermRef::Triple(t) => {
                    out.push_str("<<( ");
                    match t.subject.as_ref() {
                        triplelight_rdf::NamedOrBlankNodeRef::NamedNode(n) => ref_csv_term(TermRef::NamedNode(n), true, out),
                        triplelight_rdf::NamedOrBlankNodeRef::BlankNode(b) => ref_csv_term(TermRef::BlankNode(b), true, out),
                    }
                    out.push(' ');
                    ref_csv_term(TermRef::NamedNode(t.predicate.as_ref()), true, out);
                    out.push(' ');
                    ref_csv_term(t.object.as_ref(), true, out);
                    out.push_str(" )>>");
                }
            }
        }
        fn ref_csv_field(s: &str, out: &mut String) {
            if s.contains([',', '"', '\n', '\r']) {
                out.push('"');
                out.push_str(&s.replace('"', "\"\""));
                out.push('"');
            } else {
                out.push_str(s);
            }
        }
        let rows = vec![
            vec![Some(lit("plain")), Some(lit("a,b")), Some(lit("a\"b"))],
            vec![Some(lit("a\nb")), Some(lit("a\rb")), Some(lit("\"\"quoted, \r\n\"\""))],
            vec![Some(iri("http://example/a")), Some(BlankNode::new_unchecked("b0").into()), None],
        ];
        let vars = vec!["a", "b,c", "d\"e"];
        let r = result(&vars, rows.clone());
        let (_, got) = serialize_csv(&r).unwrap();
        let mut expected = String::new();
        for (i, v) in vars.iter().enumerate() { if i > 0 { expected.push(',') } ref_csv_field(v, &mut expected); }
        expected.push_str("\r\n");
        for row in &rows {
            for (i, cell) in row.iter().enumerate() {
                if i > 0 { expected.push(',') }
                if let Some(t) = cell {
                    let mut f = String::new();
                    ref_csv_term(t.as_ref(), false, &mut f);
                    ref_csv_field(&f, &mut expected);
                }
            }
            expected.push_str("\r\n");
        }
        assert_eq!(got, expected);
    }

    #[cfg(feature = "rdf-12")]
    mod rdf12 {
        use super::*;
        use triplelight_rdf::{BaseDirection, Triple};

        fn triple(s: &str, p: &str, o: Term) -> Term { Triple::new(NamedNode::new_unchecked(s), NamedNode::new_unchecked(p), o).into() }

        /// The triple-term example of the drafts: a plain string, and a triple term holding IRIs and a literal with quotes.
        fn triples() -> QueryResult {
            result(&["x", "triple"], vec![
                vec![Some(lit("Alice")), Some(triple("http://example/alice", "http://example/knows", iri("http://example/bob")))],
                vec![Some(lit("Carol")), Some(triple("http://example/carol", "http://example/says", lit("Hello world, my name is \"Alice\".")))],
            ])
        }

        #[test]
        fn dense_and_sparse_json_preserve_recursive_and_directional_terms() {
            let dir: Term = Literal::new_directional_language_tagged_literal("שלום", "he", BaseDirection::Rtl).unwrap().into();
            for other in [TermId(2), TermId(u64::MAX)] {
                let mut dict = sample_dictionary();
                dict.terms.insert(TermId(1), triple("urn:a", "urn:p", triple("urn:b", "urn:q", dir.clone())));
                dict.terms.insert(other, dir.clone());
                let vars = ["t", "lang"].map(Variable::new_unchecked).to_vec();
                let ids = (0..512).flat_map(|i| [if i % 2 == 0 { TermId(1) } else { other }, other]).collect();
                let sol = IdSolutions { vars, ids, rows: 512, scratch: HashMap::new() };
                assert_eq!(serialize_ids_v(&sol, &dict, true).unwrap(), serialize(&sol.decode(&dict)).1);
            }
        }

        #[test]
        fn owned_runs_preserve_nested_triples_and_direction() {
            let dir: Term = Literal::new_directional_language_tagged_literal("שלום", "he", BaseDirection::Rtl).unwrap().into();
            let nested = triple("urn:a", "urn:p", triple("urn:b", "urn:q", dir.clone()));
            let mut dict = sample_dictionary();
            dict.terms.insert(TermId(1), nested.clone());
            dict.terms.insert(TermId(2), dir.clone());
            let scratch = TermId(crate::SCRATCH | 1);
            let ids = (0..4100).flat_map(|i| [
                if i % 73 == 0 { TermId(2) } else { TermId(1) },
                if i % 5 == 0 { UNBOUND } else { scratch },
            ]).collect();
            let sol = IdSolutions {
                vars: ["stored", "computed"].map(Variable::new_unchecked).to_vec(),
                rows: 4100, ids, scratch: HashMap::from([(scratch, dir.clone())]),
            };
            let QueryResult::Solutions { rows, .. } = sol.decode(&dict) else { unreachable!() };
            assert_eq!(rows.len(), 4100);
            for (i, row) in rows.iter().enumerate() {
                assert_eq!(row[0].as_ref(), Some(if i % 73 == 0 { &dir } else { &nested }));
                assert_eq!(row[1].as_ref(), (i % 5 != 0).then_some(&dir));
            }
        }

        #[test]
        fn delimited_batches_preserve_recursive_triples_and_direction() {
            let dir: Term = Literal::new_directional_language_tagged_literal("שלום", "he", BaseDirection::Rtl).unwrap().into();
            let nested = triple("urn:a", "urn:p", triple("urn:b", "urn:q", lit("Hello, \"world\"\n")));
            let mut dict = sample_dictionary();
            dict.terms.insert(TermId(1), nested);
            dict.terms.insert(TermId(2), dir.clone());
            let computed = TermId(crate::SCRATCH | 1);
            let vars = ["nested", "stored", "computed"].map(Variable::new_unchecked).to_vec();
            let ids = [TermId(1), TermId(2), computed].repeat(4100);
            check_delimited(IdSolutions { vars, ids, rows: 4100, scratch: HashMap::from([(computed, dir)]) }, &dict);
        }

        #[test]
        fn tsv_triple_terms() {
            let (_, body) = serialize_tsv(&triples()).unwrap();
            assert_eq!(body, "?x\t?triple\n\"Alice\"\t<<( <http://example/alice> <http://example/knows> <http://example/bob> )>>\n\"Carol\"\t<<( <http://example/carol> <http://example/says> \"Hello world, my name is \\\"Alice\\\".\" )>>\n");
        }

        #[test]
        fn csv_triple_terms() {
            let (_, body) = serialize_csv(&triples()).unwrap();
            // Only the triple column is compared with the draft: its x column is printed quoted there, unlike the draft's other CSV example.
            let lines: Vec<String> = lf(&body).lines().map(str::to_string).collect();
            assert_eq!(lines[0], "x,triple");
            assert_eq!(lines[1], "Alice,<<( http://example/alice http://example/knows http://example/bob )>>");
            assert_eq!(lines[2], "Carol,\"<<( http://example/carol http://example/says \"\"Hello world, my name is \"\"\"\"Alice\"\"\"\".\"\" )>>\"");
        }

        #[test]
        fn json_triple_term_and_direction_announce_version_1_2() {
            let dir: Term = Literal::new_directional_language_tagged_literal("String-with-lang-dir", "en", BaseDirection::Ltr).unwrap().into();
            let r = result(&["x", "t"], vec![vec![Some(dir), Some(triple("http://example/a", "http://example/p", lit("v")))]]);
            let (ct, body) = serialize(&r);
            assert_eq!(ct, "application/sparql-results+json; version=1.2");
            assert!(body.starts_with("{\"head\":{\"vars\":[\"x\",\"t\"],\"version\":\"1.2\"}"), "{body}");
            assert!(body.contains("\"xml:lang\":\"en\",\"its:dir\":\"ltr\""), "{body}");
            assert!(body.contains("{\"type\":\"triple\",\"value\":{\"subject\":{\"type\":\"uri\",\"value\":\"http://example/a\"},\"predicate\":{\"type\":\"uri\",\"value\":\"http://example/p\"},\"object\":{\"type\":\"literal\",\"value\":\"v\"}}}"), "{body}");
        }

        #[test]
        fn a_result_without_1_2_terms_keeps_the_1_1_output() {
            let (ct, body) = serialize(&mixed());
            assert_eq!(ct, "application/sparql-results+json");
            assert!(!body.contains("version"), "{body}");
        }

        #[test]
        fn non_ascii_directional_literal_through_both_writers() {
            let dir: Term = Literal::new_directional_language_tagged_literal("שלום", "he", BaseDirection::Rtl).unwrap().into();
            let r = result(&["l"], vec![vec![Some(dir)]]);
            assert_eq!(serialize_tsv(&r).unwrap().1, "?l\n\"שלום\"@he--rtl\n");
            assert_eq!(lf(&serialize_csv(&r).unwrap().1), "l\nשלום\n");
        }

        #[test]
        fn tsv_directional_literal() {
            let dir: Term = Literal::new_directional_language_tagged_literal("String-with-lang-dir", "en", BaseDirection::Ltr).unwrap().into();
            let (_, body) = serialize_tsv(&result(&["l"], vec![vec![Some(dir)]])).unwrap();
            assert_eq!(body, "?l\n\"String-with-lang-dir\"@en--ltr\n");
        }
    }
}
