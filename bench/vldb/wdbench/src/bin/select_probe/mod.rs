//! Framing, bounded serialization and process protocol shared by dedicated
//! SELECT diagnostics. Each experiment defines its own policies and counters.
use std::error::Error;
use std::io::{self, BufRead, Write};
use std::time::Duration;
use triplelight::exec::{
    Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, query_with, results,
};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

const ROWS: usize = 100_000;
const BYTES: usize = 32 << 20;

pub(super) trait Experiment {
    const USAGE: &'static str;
    const DISK: &'static str;
    const FIXTURE: &'static str;
    fn budget(mode: &str) -> io::Result<MemoryBudget>;
    fn counters(runtime: &MemoryBudget) -> (&'static str, [u64; 10]);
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

pub(super) fn request<E: Experiment>(
    db: &impl Snapshot,
    line: &str,
    out: &mut impl Write,
) -> io::Result<()> {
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
    let runtime = E::budget(mode)?;
    let (result, rows, body) = evaluate(db, query, &runtime, raw);
    let (decision, metrics) = E::counters(&runtime);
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

pub(super) fn run<E: Experiment>() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, version, store] = args.as_slice() else {
        return Err(E::USAGE.into());
    };
    if version != E::DISK && version != E::FIXTURE {
        return Err("unsupported protocol".into());
    }
    if std::env::vars_os().any(|(k, _)| {
        let key = k.to_string_lossy();
        key.starts_with("TL_") || key.starts_with("TRIPLELIGHT_")
    }) {
        return Err("inherited engine controls".into());
    }
    if version == E::FIXTURE {
        let graph =
            triplelight::storage::MemorySnapshot::from_ntriples(std::fs::File::open(store)?)?;
        return Ok(serve::<E>(&graph)?);
    }
    disk_index::set_cache_budget_mb(1024)?;
    let snapshot = DiskSnapshot::open(store)?;
    serve::<E>(&snapshot)?;
    Ok(())
}

fn serve<E: Experiment>(snapshot: &impl Snapshot) -> io::Result<()> {
    let mut out = io::stdout().lock();
    writeln!(out, "ready {}", snapshot.count(Perm::Spo, &[])?)?;
    out.flush()?;
    for line in io::stdin().lock().lines() {
        request::<E>(snapshot, &line?, &mut out)?;
        out.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn oversized_frames_cannot_return_partial_bodies() {
        let mut body = Body(vec![0; BYTES]);
        assert!(body.write_all(b"x").is_err());
        assert_eq!(body.0.len(), BYTES);
    }
}
