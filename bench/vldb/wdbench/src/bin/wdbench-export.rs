//! Untimed SELECT export for spool.py. A successful reply acknowledges a closed
//! private file. The supervisor rechecks the row count, byte count and hash.
use sha2::{Digest, Sha256};
use std::error::Error;
use std::fmt::Write as _;
use std::fs::File;
use std::io::{self, BufRead, BufWriter, Write};
use std::path::Path;
use std::time::{Duration, Instant};
use triplelight::exec::{
    Interrupt, MemoryBudget, Options, QueryErrorKind as Kind, QueryResult, query_with, results,
};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

struct Capped<W> {
    out: W,
    digest: Sha256,
    remaining: usize,
    exceeded: bool,
}

impl<W: Write> Write for Capped<W> {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        if data.len() > self.remaining {
            self.exceeded = true;
            return Err(io::Error::other("answer exceeds byte budget"));
        }
        self.out.write_all(data)?;
        self.digest.update(data);
        self.remaining -= data.len();
        Ok(data.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        self.out.flush()
    }
}

struct Export<'a> {
    path: &'a Path,
    timeout: Duration,
    memory: u64,
    rows: usize,
    bytes: usize,
}

impl Export<'_> {
    fn capture(&self, base: &DiskSnapshot, text: &str) -> Result<String, &'static str> {
        let started = Instant::now();
        let interrupt = Interrupt::with_timeout(self.timeout);
        let budget = MemoryBudget::spilling(self.memory);
        let options = Options {
            raw_ids: true,
            interrupt: Some(&interrupt),
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let answer = query_with(base, text, &options).map_err(|err| match err.kind {
            Kind::Timeout => "timeout",
            Kind::ResourceLimit => "memory_limit",
            Kind::Unsupported => "unsupported",
            Kind::Syntax => "syntax",
            Kind::Storage => "storage_error",
            Kind::Cancelled | Kind::GraphState => "error",
        })?;
        let QueryResult::Ids(ids) = answer else {
            return Err("unexpected_result");
        };
        if ids.len() > self.rows {
            return Err("oversized_rows");
        }
        let file = File::create_new(self.path).map_err(|_| "io_error")?;
        let mut body = Capped {
            out: BufWriter::new(file),
            digest: Sha256::new(),
            remaining: self.bytes,
            exceeded: false,
        };
        results::serialize_ids_to(&ids, base, base.has_rdf12_terms(), &mut body).map_err(
            |err| match err {
                results::WriteIdsError::Storage(_) => "storage_error",
                results::WriteIdsError::Io(_) if body.exceeded => "oversized_bytes",
                results::WriteIdsError::Io(_) => "io_error",
            },
        )?;
        body.flush().map_err(|_| "io_error")?;
        if started.elapsed() > self.timeout {
            return Err("timeout");
        }
        let bytes = self.bytes - body.remaining;
        let mut reply = format!("ok {} {bytes} ", ids.len());
        for byte in body.digest.finalize() {
            write!(reply, "{byte:02x}").unwrap();
        }
        Ok(reply)
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, base, cache, timeout, memory, rows, bytes, path] = args.as_slice() else {
        return Err("use wdbench-export with spool.py".into());
    };
    let export = Export {
        path: Path::new(path),
        timeout: Duration::try_from_secs_f64(timeout.parse()?)?,
        memory: memory
            .parse::<u64>()?
            .checked_mul(1 << 20)
            .ok_or("invalid memory limit")?,
        rows: rows.parse()?,
        bytes: bytes.parse()?,
    };
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    let base = DiskSnapshot::open(base)?;
    let mut output = io::stdout().lock();
    writeln!(output, "ready {}", base.count(Perm::Spo, &[])?)?;
    output.flush()?;
    for line in io::stdin().lock().lines() {
        let reply = export.capture(&base, &line?).unwrap_or_else(String::from);
        writeln!(output, "{reply}")?;
        output.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn byte_cap_is_inclusive_and_precedes_hashing_and_writing() {
        let mut sink = Capped {
            out: Vec::new(),
            digest: Sha256::new(),
            remaining: 4,
            exceeded: false,
        };
        sink.write_all(b"1234").unwrap();
        assert!(!sink.exceeded);
        assert!(sink.write_all(b"5").is_err());
        assert!(sink.exceeded);
        assert_eq!(sink.out, b"1234");
        assert_eq!(sink.digest.finalize(), Sha256::digest(b"1234"));
    }
}
