//! The same single-line SELECT transport and clock boundaries as
//! wdbench-ids and wdbench-owned. Drivers supply the attached index.
use crate::Bridge;
use std::{
    hint::black_box,
    io::{self, BufRead, Write},
    time::{Duration, Instant},
};
use triplelight::{
    exec::{Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, query_with, results},
    storage::Snapshot,
};

#[path = "../../../wdbench/src/memory.rs"]
mod memory;

#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub timeout: Duration,
    pub memory_bytes: u64,
    pub max_rows: usize,
    pub max_bytes: usize,
}

/// Read one SELECT per line. Do not echo query text or errors into the
/// protocol. One failed result cannot leave a partial answer on the wire.
pub fn run_ids(
    snapshot: &Bridge,
    limits: &Limits,
    input: impl BufRead,
    output: impl Write,
) -> io::Result<()> {
    session(snapshot, limits, Mode::Ids, input, output, |_| Ok(()))
}

/// Read one SELECT per line, including construction of owned RDF terms in
/// the measured engine interval.
pub fn run_owned(
    snapshot: &Bridge,
    limits: &Limits,
    input: impl BufRead,
    output: impl Write,
) -> io::Result<()> {
    session(snapshot, limits, Mode::Owned, input, output, |_| Ok(()))
}

/// Record a baseline and one cumulative snapshot per request. Only use in
/// separate serial diagnostic runs. A fresh process starts a new series.
pub fn run_ids_measured(
    snapshot: &Bridge,
    limits: &Limits,
    input: impl BufRead,
    output: impl Write,
    trace: impl Write,
) -> io::Result<()> {
    traced(snapshot, limits, Mode::Ids, input, output, trace)
}

/// Same untimed serial diagnostics as run_ids_measured for the owned path.
pub fn run_owned_measured(
    snapshot: &Bridge,
    limits: &Limits,
    input: impl BufRead,
    output: impl Write,
    trace: impl Write,
) -> io::Result<()> {
    traced(snapshot, limits, Mode::Owned, input, output, trace)
}

#[derive(Clone, Copy)]
enum Mode {
    Ids,
    Owned,
}

fn traced(
    snapshot: &Bridge,
    limits: &Limits,
    mode: Mode,
    input: impl BufRead,
    output: impl Write,
    mut trace: impl Write,
) -> io::Result<()> {
    let name = match mode {
        Mode::Ids => "ids",
        Mode::Owned => "owned",
    };
    session(snapshot, limits, mode, input, output, |request| {
        let totals = snapshot.totals().ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                "enable bridge diagnostics first",
            )
        })?;
        let work = |v: production::contract::Work| {
            serde_json::json!({
                "read_bytes":v.read_bytes,"decoded":v.decoded,"sorted":v.sorted,"buffered":v.buffered
            })
        };
        let line = serde_json::json!({
            "v":1, "request":request,"mode":name, "index":snapshot.name(), "metered":snapshot.metered(),
            "startup":work(snapshot.startup()),"traffic":work(totals.traffic),
            "dictionary":snapshot.dictionary_trace(),"counts":totals.counts,"seeks":totals.seeks,
            "visits":totals.visits,"resumes":totals.resumes,"streamed":totals.streamed,
            "pages":totals.pages,"batched":totals.batched,"page_capacity_bytes":totals.page_capacity_bytes,
            "refused_tails":totals.refused_tails,"malformed":totals.malformed,
        });
        writeln!(trace, "{line}")?;
        trace.flush()
    })
}

fn session(
    snapshot: &Bridge,
    limits: &Limits,
    mode: Mode,
    input: impl BufRead,
    mut output: impl Write,
    mut observe: impl FnMut(usize) -> io::Result<()>,
) -> io::Result<()> {
    if limits.memory_bytes == 0 || Instant::now().checked_add(limits.timeout).is_none() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let mut probe = memory::Probe::open()?;
    observe(0)?;
    writeln!(output, "ready {}", snapshot.rows())?;
    output.flush()?;
    for (i, line) in input.lines().enumerate() {
        let text = line?;
        let budget = MemoryBudget::spilling(limits.memory_bytes);
        let budget = match &probe {
            Some(p) => p.enable(budget),
            None => budget,
        };
        let result = execute(snapshot, &text, limits, mode, &budget, &mut output);
        if let Some(p) = &mut probe {
            p.record(&budget)?;
        }
        observe(i + 1)?;
        result?;
        output.flush()?;
    }
    Ok(())
}

struct Body {
    bytes: Vec<u8>,
    limit: usize,
}
impl Write for Body {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        if input.len() > self.limit - self.bytes.len() {
            return Err(io::Error::other("answer exceeds byte budget"));
        }
        self.bytes.extend_from_slice(input);
        Ok(input.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn classify(kind: QueryErrorKind) -> &'static str {
    match kind {
        QueryErrorKind::Timeout => "timeout",
        QueryErrorKind::ResourceLimit => "memory_limit",
        QueryErrorKind::Unsupported => "unsupported",
        QueryErrorKind::Syntax => "syntax",
        QueryErrorKind::Storage => "storage_error",
        QueryErrorKind::Cancelled | QueryErrorKind::GraphState => "error",
    }
}

fn execute(
    snapshot: &Bridge,
    text: &str,
    limits: &Limits,
    mode: Mode,
    budget: &MemoryBudget,
    output: &mut impl Write,
) -> io::Result<()> {
    let interrupt = Interrupt::with_timeout(limits.timeout);
    let options = Options {
        raw_ids: matches!(mode, Mode::Ids),
        interrupt: Some(&interrupt),
        memory_budget: Some(budget),
        ..Default::default()
    };
    let started = Instant::now();
    let result = match query_with(snapshot, text, &options) {
        Ok(result) => result,
        Err(e) => {
            return writeln!(
                output,
                "{} {} 0 0",
                classify(e.kind),
                started.elapsed().as_nanos()
            );
        }
    };
    // The owned timer includes the same work as the public owned worker,
    // including construction of terms and consumption of all solutions.
    let (count, ns, bytes) = match (mode, &result) {
        (Mode::Ids, QueryResult::Ids(ids)) => {
            let n = ids.len();
            if n > limits.max_rows {
                return writeln!(
                    output,
                    "oversized_rows {} {n} 0",
                    started.elapsed().as_nanos()
                );
            }
            for row in ids.ids.chunks(ids.width().max(1)) {
                black_box(row);
            }
            let ns = started.elapsed().as_nanos();
            let mut body = Body {
                bytes: Vec::new(),
                limit: limits.max_bytes,
            };
            match results::serialize_ids_to(ids, snapshot, snapshot.has_rdf12_terms(), &mut body) {
                Ok(()) => (n, ns, body.bytes),
                Err(results::WriteIdsError::Io(_)) => {
                    return writeln!(output, "oversized_bytes {ns} {n} 0");
                }
                Err(results::WriteIdsError::Storage(_)) => {
                    return writeln!(output, "storage_error {ns} {n} 0");
                }
            }
        }
        (Mode::Owned, QueryResult::Solutions { rows, .. }) => {
            let n = rows.len();
            if n > limits.max_rows {
                return writeln!(
                    output,
                    "oversized_rows {} {n} 0",
                    started.elapsed().as_nanos()
                );
            }
            for row in rows {
                black_box(row.as_slice());
            }
            let ns = started.elapsed().as_nanos();
            let (_, body) = results::serialize(&result);
            if body.len() > limits.max_bytes {
                return writeln!(output, "oversized_bytes {ns} {n} 0");
            }
            (n, ns, body.into_bytes())
        }
        _ => {
            return writeln!(
                output,
                "unexpected_result {} 0 0",
                started.elapsed().as_nanos()
            );
        }
    };
    writeln!(output, "ok {ns} {count} {}", bytes.len())?;
    output.write_all(&bytes)
}
