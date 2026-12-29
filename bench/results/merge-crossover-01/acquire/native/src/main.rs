//! One persistent, read-only ID executor for run.py. Requests are single-line
//! O or F, tab, SELECT. The fixed reply header is followed by exactly the announced bytes.
//! Never echo input fragments or errors containing input into a receipt.
#[cfg(feature = "runtime-probe")]
mod memory;

use std::error::Error;
use std::hint::black_box;
use std::io::{self, BufRead, Write};
use std::time::{Duration, Instant};

use triplelight::exec::{
    Interrupt, MemoryBudget, MergeSip, Options, QueryErrorKind, QueryResult, results,
};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

struct Limits {
    merge_sip: Option<MergeSip>,
    timeout: Duration,
    memory_bytes: u64,
    max_rows: usize,
    max_bytes: usize,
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
    snapshot: &DiskSnapshot,
    text: &str,
    limits: &Limits,
    budget: &MemoryBudget,
    output: &mut impl Write,
) -> io::Result<()> {
    let interrupt = Interrupt::with_timeout(limits.timeout);
    let options = Options {
        raw_ids: true,
        interrupt: Some(&interrupt),
        memory_budget: Some(budget),
        ..Default::default()
    };
    let started = Instant::now();
    let ids = match triplelight::exec::query_configured(
        snapshot,
        text,
        &options.with_merge_sip(limits.merge_sip),
    ) {
        Ok(QueryResult::Ids(ids)) => ids,
        Err(e) => {
            return writeln!(
                output,
                "{} {} 0 0",
                classify(e.kind),
                started.elapsed().as_nanos()
            );
        }
        Ok(_) => {
            return writeln!(
                output,
                "unexpected_result {} 0 0",
                started.elapsed().as_nanos()
            );
        }
    };
    let count = ids.len();
    if count > limits.max_rows {
        return writeln!(
            output,
            "oversized_rows {} {count} 0",
            started.elapsed().as_nanos()
        );
    }
    for row in ids.ids.chunks(ids.width().max(1)) {
        black_box(row);
    }
    let ns = started.elapsed().as_nanos();
    // As in embedded_bench.rs, stop the ID clock before checking typed terms.
    // A late error or an oversized answer discards even a valid-looking prefix.
    let mut body = Body {
        bytes: Vec::new(),
        limit: limits.max_bytes,
    };
    match results::serialize_ids_to(&ids, snapshot, snapshot.has_rdf12_terms(), &mut body) {
        Ok(()) => {
            writeln!(output, "ok {ns} {count} {}", body.bytes.len())?;
            output.write_all(&body.bytes)
        }
        Err(results::WriteIdsError::Io(_)) => writeln!(output, "oversized_bytes {ns} {count} 0"),
        Err(results::WriteIdsError::Storage(_)) => writeln!(output, "storage_error {ns} {count} 0"),
    }
}

fn request(line: &str) -> Result<(MergeSip, &str), &'static str> {
    let (tag, query) = line.split_once('\t').ok_or("missing policy")?;
    let choice = match tag {
        "O" => MergeSip::Off,
        "F" => MergeSip::Fence,
        _ => return Err("unknown policy"),
    };
    if query.is_empty() || query.contains('\t') {
        return Err("invalid request");
    }
    Ok((choice, query))
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, base, cache, timeout, memory, max_rows, max_bytes] = args.as_slice() else {
        return Err(
            "usage: wdbench-ids BASE CACHE_MIB TIMEOUT_SECONDS MEMORY_MIB MAX_ROWS MAX_BYTES"
                .into(),
        );
    };
    let mut limits = Limits {
        merge_sip: None,
        timeout: Duration::try_from_secs_f64(timeout.parse()?)?,
        memory_bytes: memory
            .parse::<u64>()?
            .checked_mul(1 << 20)
            .ok_or("invalid memory limit")?,
        max_rows: max_rows.parse()?,
        max_bytes: max_bytes.parse()?,
    };
    let make_budget = MemoryBudget::worker_chain_budget()?.unwrap_or(MemoryBudget::spilling);
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    let snapshot = DiskSnapshot::open(base)?;
    #[cfg(feature = "runtime-probe")]
    let mut probe = memory::Probe::open()?;
    let mut output = io::stdout().lock();
    let trace = disk_index::cache_trace_enabled();
    writeln!(
        output,
        "ready {} sipcross454-v1",
        snapshot.count(Perm::Spo, &[])?
    )?;
    output.flush()?;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let (policy, query) = request(&line)?;
        limits.merge_sip = Some(policy);
        let budget = make_budget(limits.memory_bytes);
        #[cfg(feature = "runtime-probe")]
        let budget = match &probe {
            Some(p) => p.enable(budget),
            None => budget,
        };
        let result = if trace {
            // Hold the frame until both diagnostic lines have reached stderr.
            let mut frame = Vec::new();
            let before = disk_index::cache_trace_snapshot();
            execute(&snapshot, query, &limits, &budget, &mut frame)?;
            let mut delta = disk_index::cache_trace_snapshot();
            for (row, previous) in delta.iter_mut().zip(before) {
                for (value, old) in row.iter_mut().zip(previous) {
                    *value = value.checked_sub(old).ok_or("counter drift")?;
                }
            }
            eprintln!("cache454 {delta:?}");
            output.write_all(&frame)
        } else {
            execute(&snapshot, query, &limits, &budget, &mut output)
        };
        #[cfg(feature = "runtime-probe")]
        if let Some(p) = &mut probe {
            p.record(&budget)?;
        }
        result?;
        output.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn policy_is_required_on_each_request() {
        for (tag, expected) in [("F", MergeSip::Fence), ("O", MergeSip::Off)] {
            assert_eq!(request(&format!("{tag}\tSELECT")), Ok((expected, "SELECT")));
        }
        for line in ["SELECT", "off\tSELECT", "F\t", "O\tF\tSELECT"] {
            assert!(request(line).is_err());
        }
    }

    #[test]
    fn body_rejects_a_chunk_crossing_the_limit() {
        let mut body = Body {
            bytes: Vec::new(),
            limit: 4,
        };
        body.write_all(b"ab").unwrap();
        assert!(body.write_all(b"cde").is_err());
        assert_eq!(body.bytes, b"ab");
        body.write_all(b"cd").unwrap();
        assert!(body.write_all(b"e").is_err());
    }
}
