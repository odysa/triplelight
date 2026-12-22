//! Separate structural diagnostic for mandatory-star absence checks.
//! No timing protocol, no scratch, no query or error text in receipts.
use std::error::Error;
use std::io::{self, BufRead, Write};
use std::time::Duration;
use triplelight::exec::{
    ComponentOutcome, ComponentReport, Interrupt, MemoryBudget, Options, QueryErrorKind,
    QueryResult, query_with, results,
};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

const ROWS: usize = 100_000;
const BYTES: usize = 32 << 20;

fn budget(mode: &str) -> io::Result<MemoryBudget> {
    let base = MemoryBudget::new(32 << 20).with_accounting();
    Ok(match mode {
        "off" => base,
        "scalar" => base.with_component_guard(4096, 65_536, false),
        "aligned" => base.with_component_guard(4096, 65_536, true),
        "tiny" => base.with_component_guard(16, 64, true),
        _ => return Err(io::Error::other("unsupported policy")),
    })
}

fn counters(report: Option<ComponentReport>) -> (&'static str, [u64; 10]) {
    let Some(r) = report else {
        return ("none", [0; 10]);
    };
    let code = match r.outcome {
        ComponentOutcome::Empty => "empty",
        ComponentOutcome::Witness => "witness",
        ComponentOutcome::UnknownTerm => "unknown_term",
        ComponentOutcome::VertexLimit => "vertex_limit",
        ComponentOutcome::WorkLimit => "work_limit",
        ComponentOutcome::Workspace => "workspace",
        ComponentOutcome::Aborted => "aborted",
        _ => "unknown",
    };
    (
        code,
        [
            r.vertices,
            r.frontier_bytes,
            r.work,
            r.lookups,
            r.closure_seeks,
            r.leading_seeks,
            r.spoke_seeks,
            r.counts,
            r.probes,
            r.initialization,
        ],
    )
}

fn status(kind: QueryErrorKind) -> &'static str {
    match kind {
        QueryErrorKind::Timeout => "timeout",
        QueryErrorKind::ResourceLimit => "memory_limit",
        QueryErrorKind::Unsupported => "unsupported",
        QueryErrorKind::Syntax => "syntax",
        QueryErrorKind::Storage => "storage_error",
        QueryErrorKind::Cancelled => "cancelled",
        QueryErrorKind::GraphState => "graph_error",
    }
}

struct Body(Vec<u8>);

impl Write for Body {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if bytes.len() > BYTES - self.0.len() {
            return Err(io::Error::other("size limit"));
        }
        self.0.extend_from_slice(bytes);
        Ok(bytes.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn evaluate(
    db: &impl Snapshot,
    query: &str,
    runtime: &MemoryBudget,
    raw: bool,
) -> (&'static str, usize, Vec<u8>) {
    let interrupt = Interrupt::with_timeout(Duration::from_secs(8));
    let opts = Options {
        interrupt: Some(&interrupt),
        memory_budget: Some(runtime),
        raw_ids: raw,
        ..Options::default()
    };
    match query_with(db, query, &opts) {
        Ok(QueryResult::Ids(ids)) if raw => {
            let count = ids.len();
            if count > ROWS {
                return ("oversized_rows", count, vec![]);
            }
            let mut out = Body(vec![]);
            match results::serialize_ids_to(&ids, db, db.has_rdf12_terms(), &mut out) {
                Ok(()) => ("ok", count, out.0),
                Err(results::WriteIdsError::Io(_)) => ("oversized_bytes", count, vec![]),
                Err(results::WriteIdsError::Storage(_)) => ("storage_error", count, vec![]),
            }
        }
        Ok(ref answer @ QueryResult::Solutions { ref rows, .. }) if !raw => {
            let count = rows.len();
            if count > ROWS {
                return ("oversized_rows", count, vec![]);
            }
            // Owned serialization builds a full string before the byte cap.
            let (_, body) = results::serialize(answer);
            if body.len() > BYTES {
                ("oversized_bytes", count, vec![])
            } else {
                ("ok", count, body.into_bytes())
            }
        }
        Err(err) => (status(err.kind), 0, vec![]),
        Ok(_) => ("unexpected_result", 0, vec![]),
    }
}

fn request(db: &impl Snapshot, line: &str, out: &mut impl Write) -> io::Result<()> {
    let (delivery, tail) = line
        .split_once('\t')
        .ok_or_else(|| io::Error::other("missing delivery"))?;
    let (mode, query) = tail
        .split_once('\t')
        .ok_or_else(|| io::Error::other("missing policy"))?;
    let raw = match delivery {
        "ids" => true,
        "owned" => false,
        _ => return Err(io::Error::other("invalid delivery")),
    };
    let runtime = budget(mode)?;
    let (result, rows, body) = evaluate(db, query, &runtime, raw);
    let (decision, metrics) = counters(runtime.component_report());
    let r = runtime.report().expect("fresh accounted budget");
    let memory = [
        r.admitted_bytes,
        r.reserved_bytes,
        r.peak_reserved_bytes,
        r.unwound_bytes,
        r.refusals,
        r.refused_bytes,
        r.materialized_rows,
        r.materialized_bytes,
        r.flat_rows,
        r.flat_bytes,
        r.spill_bytes,
        r.live_spill_bytes,
        r.aborted_spill_bytes,
        r.cleanup_failures,
        u64::from(r.saturated),
    ];
    write!(out, "{result} {rows} {} {decision}", body.len())?;
    for v in metrics.into_iter().chain(memory) {
        write!(out, " {v}")?;
    }
    writeln!(out)?;
    out.write_all(&body)
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, version, store] = args.as_slice() else {
        return Err("usage: wdbench-component component-v1 BASE".into());
    };
    if version != "component-v1" && version != "component-fixture-v1" {
        return Err("unsupported protocol".into());
    }
    if std::env::vars_os().any(|(k, _)| {
        let key = k.to_string_lossy();
        key.starts_with("TL_") || key.starts_with("TRIPLELIGHT_")
    }) {
        return Err("inherited engine controls".into());
    }
    if version == "component-fixture-v1" {
        let graph =
            triplelight::storage::MemorySnapshot::from_ntriples(std::fs::File::open(store)?)?;
        return Ok(serve(&graph)?);
    }
    disk_index::set_cache_budget_mb(1024)?;
    let snapshot = DiskSnapshot::open(store)?;
    serve(&snapshot)?;
    Ok(())
}

fn serve(snapshot: &impl Snapshot) -> io::Result<()> {
    let mut out = io::stdout().lock();
    writeln!(out, "ready {}", snapshot.count(Perm::Spo, &[])?)?;
    out.flush()?;
    for line in io::stdin().lock().lines() {
        request(snapshot, &line?, &mut out)?;
        out.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::storage::MemorySnapshot;

    fn reply(db: &impl Snapshot, kind: &str, mode: &str, text: &str) -> (Vec<String>, Vec<u8>) {
        let mut raw = Vec::new();
        request(db, &format!("{kind}\t{mode}\t{text}"), &mut raw).unwrap();
        let eol = raw.iter().position(|&b| b == b'\n').unwrap();
        let header: Vec<_> = std::str::from_utf8(&raw[..eol])
            .unwrap()
            .split_ascii_whitespace()
            .map(str::to_owned)
            .collect();
        let body = raw[eol + 1..].to_vec();
        assert_eq!(header.len(), 29);
        assert_eq!(header[2], body.len().to_string());
        assert_eq!(header[15], "0");
        (header, body)
    }

    #[test]
    fn gate_outcomes_and_result_bags_are_separate_in_both_modes() {
        let input = "<urn:x> <urn:leaf> <urn:a> .
<urn:x> <urn:p> <urn:other> .
<urn:i> <urn:g> <urn:z> .
<urn:t> <urn:q> <urn:t> .\n";
        let text = "SELECT * WHERE { ?x <urn:leaf> ?a . <urn:i> <urn:g> ?b . ?x <urn:p>/<urn:q>* <urn:t> }";
        for hit in [false, true] {
            let extra = if hit {
                "<urn:x> <urn:p> <urn:t> .\n"
            } else {
                ""
            };
            let db = MemorySnapshot::from_ntriples(format!("{input}{extra}").as_bytes()).unwrap();
            for kind in ["ids", "owned"] {
                let (old, reference) = reply(&db, kind, "off", text);
                assert_eq!(old[0], "ok");
                assert_eq!(old[1], if hit { "1" } else { "0" });
                assert_eq!(old[3], "none");
                for mode in ["scalar", "aligned", "tiny"] {
                    let (code, body) = reply(&db, kind, mode, text);
                    assert_eq!(code[3], if hit { "witness" } else { "empty" });
                    assert_eq!(body, reference);
                }
            }
        }
    }

    #[test]
    fn invalid_input_and_oversized_frames_cannot_return_partial_bodies() {
        let db = MemorySnapshot::from_ntriples("".as_bytes()).unwrap();
        let (header, body) = reply(&db, "ids", "aligned", "malformed query");
        assert!(body.is_empty());
        assert_eq!(header[0], "syntax");
        assert_eq!(header[3], "none");
        for line in ["", "ids bad query", "bad\toff\tquery", "ids\tbad\tquery"] {
            let mut bytes = Vec::new();
            assert!(request(&db, line, &mut bytes).is_err());
            assert!(bytes.is_empty());
        }
        let mut body = Body(vec![0; BYTES]);
        assert!(body.write_all(b"x").is_err());
        assert_eq!(body.0.len(), BYTES);
    }
}
