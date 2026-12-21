//! Untimed, opt-in resource diagnostics. No query, terms or serialized
//! results enter this stream. The driver joins records by request order.
use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use triplelight::exec::{MemoryBudget, MemoryReport};

pub(super) struct Probe {
    log: File,
    request: u64,
    force_rows: Option<usize>,
    origin: Option<(u64, File)>,
}

impl Probe {
    pub(super) fn open() -> io::Result<Option<Self>> {
        let Some(path) = std::env::var_os("TL_MEMORY_LOG") else {
            return Ok(None);
        };
        // The private harness creates an empty log before worker startup.
        // Append on restart so an earlier failure is never overwritten.
        let log = OpenOptions::new().append(true).open(&path)?;
        let origin = match std::env::var_os("TL_MEMORY_ORIGIN_BYTES") {
            Some(raw) => {
                let threshold = raw
                    .to_str()
                    .and_then(|s| s.parse::<u64>().ok())
                    .filter(|n| *n > 0)
                    .ok_or_else(|| io::Error::other("invalid TL_MEMORY_ORIGIN_BYTES"))?;
                let mut trace = path;
                trace.push(".origin");
                Some((threshold, OpenOptions::new().append(true).open(trace)?))
            }
            None => None,
        };
        let force_rows = std::env::var_os("TL_MEMORY_SPILL_ROWS")
            .map(|raw| {
                raw.to_str()
                    .and_then(|s| s.parse().ok())
                    .ok_or_else(|| io::Error::other("invalid TL_MEMORY_SPILL_ROWS"))
            })
            .transpose()?;
        Ok(Some(Self {
            log,
            request: 0,
            force_rows,
            origin,
        }))
    }

    pub(super) fn enable(&self, budget: MemoryBudget) -> MemoryBudget {
        let mut tracked = budget.with_accounting();
        if let Some((threshold, _)) = self.origin {
            assert!(tracked.trace_reservations_at(threshold));
        }
        match self.force_rows {
            None => tracked,
            Some(rows) => tracked.with_spill_rows(rows),
        }
    }

    pub(super) fn record(&mut self, budget: &MemoryBudget) -> io::Result<()> {
        self.request += 1;
        let report = budget.report().expect("probe enabled");
        let line = render(self.request, budget.limit(), self.force_rows, report);
        self.log.write_all(line.as_bytes())?;
        if let Some((threshold, file)) = &mut self.origin {
            write_origin(file, self.request, *threshold, budget)?;
        }
        Ok(())
    }
}

// Backtraces may contain local paths. Keep this length-delimited stream
// separate from the shareable accounting data, even when there is no hit.
fn write_origin(
    out: &mut impl Write,
    request: u64,
    threshold: u64,
    budget: &MemoryBudget,
) -> io::Result<()> {
    if let Some((before, after, trace)) = budget.reservation_trace() {
        let body = trace.to_string();
        writeln!(out, "{request} {threshold} {before} {after} {}", body.len())?;
        out.write_all(body.as_bytes())
    } else {
        writeln!(out, "{request} {threshold} 0 0 0")
    }
}

fn render(request: u64, limit: u64, force: Option<usize>, r: MemoryReport) -> String {
    let forced = force.map_or_else(|| "null".into(), |v| v.to_string());
    format!(
        concat!(
            "{{\"v\":1,\"request\":{},\"limit_bytes\":{},\"force_rows\":{},",
            "\"admitted_bytes\":{},\"reserved_bytes\":{},\"peak_reserved_bytes\":{},",
            "\"unwound_bytes\":{},\"refusals\":{},\"refused_bytes\":{},",
            "\"materialized_rows\":{},\"materialized_bytes\":{},\"flat_rows\":{},\"flat_bytes\":{},",
            "\"spill_bytes\":{},\"live_spill_bytes\":{},\"peak_spill_bytes\":{},",
            "\"aborted_spill_bytes\":{},\"cleanup_failures\":{},\"saturated\":{}}}\n"
        ),
        request,
        limit,
        forced,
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
        r.peak_spill_bytes,
        r.aborted_spill_bytes,
        r.cleanup_failures,
        r.saturated,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn private_origin_frames_handle_misses_and_body_lengths() {
        let mut budget = MemoryBudget::new(64).with_accounting();
        assert!(budget.trace_reservations_at(32));
        let mut bytes = Vec::new();
        write_origin(&mut bytes, 1, 32, &budget).unwrap();
        assert_eq!(bytes, b"1 32 0 0 0\n");
        bytes.clear();
        drop(budget.try_charge(40).unwrap());
        write_origin(&mut bytes, 2, 32, &budget).unwrap();
        let line = bytes.iter().position(|c| *c == b'\n').unwrap();
        assert_eq!(
            &bytes[..line],
            format!("2 32 0 40 {}", bytes.len() - line - 1).as_bytes()
        );
    }

    #[test]
    fn every_request_gets_a_new_budget_and_repeatable_diagnostics() {
        let first = MemoryBudget::new(512).with_accounting();
        let held = first.try_charge(500).unwrap();
        assert!(first.try_charge(25).is_err());
        drop(held);
        let a = render(1, first.limit(), None, first.report().unwrap());
        let second = MemoryBudget::new(512).with_accounting();
        let b = render(2, second.limit(), Some(0), second.report().unwrap());
        assert!(a.contains("\"refused_bytes\":25,"));
        assert!(a.contains("\"force_rows\":null,"));
        assert!(b.contains("\"force_rows\":0,"));
        assert!(b.contains("\"refusals\":0,"));
        assert_eq!(a.lines().count(), 1);
        assert_eq!(b.lines().count(), 1);
    }
}
