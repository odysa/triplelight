//! Closed-loop concurrency probe for small, identical SELECTs. Retain every
//! result until all clients finish so JSON and pipes never enter the makespan.
use std::error::Error;
use std::hint::black_box;
use std::io::{self, BufRead, Write};
use std::sync::{Barrier, mpsc::sync_channel};
use std::thread;
use std::time::{Duration, Instant};
use triplelight::exec::{
    Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, query_with, results,
};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

struct Plan {
    raw_ids: bool,
    clients: usize,
    iterations: usize,
    timeout: Duration,
    memory: u64,
    spill: bool,
    max_rows: usize,
    max_bytes: usize,
}

struct Sample {
    elapsed: Duration,
    end: Instant,
    count: usize,
    answer: Result<QueryResult, &'static str>,
}

struct Burst {
    elapsed: Duration,
    clients: Vec<Vec<Sample>>,
}

impl Plan {
    fn parse(args: &[String]) -> Result<(&str, usize, Self), Box<dyn Error>> {
        let [
            protocol,
            mode,
            base,
            cache,
            seconds,
            memory,
            rows,
            bytes,
            clients,
            iterations,
            spill,
        ] = args
        else {
            return Err("usage: wdbench-burst burst-v1 ids|owned BASE CACHE_MIB TIMEOUT_SECONDS MEMORY_MIB MAX_ROWS MAX_BYTES CLIENTS ITERATIONS spill|strict".into());
        };
        if protocol != "burst-v1" {
            return Err("expected burst-v1".into());
        }
        let plan = Plan {
            raw_ids: match mode.as_str() {
                "ids" => true,
                "owned" => false,
                _ => return Err("expected ids or owned".into()),
            },
            clients: clients.parse()?,
            iterations: iterations.parse()?,
            timeout: Duration::try_from_secs_f64(seconds.parse()?)?,
            memory: memory
                .parse::<u64>()?
                .checked_mul(1 << 20)
                .ok_or("invalid memory limit")?,
            spill: match spill.as_str() {
                "spill" => true,
                "strict" => false,
                _ => return Err("expected spill or strict".into()),
            },
            max_rows: rows.parse()?,
            max_bytes: bytes.parse()?,
        };
        if !matches!(plan.clients, 1 | 4)
            || plan.iterations == 0
            || plan.clients.checked_mul(plan.iterations).is_none()
            || Instant::now().checked_add(plan.timeout).is_none()
        {
            return Err("expected 1 or 4 clients, positive iterations and valid duration".into());
        }
        Ok((base, cache.parse()?, plan))
    }

    fn measure(&self, db: &impl Snapshot, query: &str) -> Sample {
        let budget = if self.spill {
            MemoryBudget::spilling(self.memory)
        } else {
            MemoryBudget::new(self.memory)
        };
        let interrupt = Interrupt::with_timeout(self.timeout);
        let opts = Options {
            raw_ids: self.raw_ids,
            interrupt: Some(&interrupt),
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let start = Instant::now();
        let result = query_with(db, query, &opts);
        let mut count = 0;
        let failure = match &result {
            Ok(QueryResult::Ids(ids)) if self.raw_ids => {
                count = ids.len();
                if count <= self.max_rows {
                    for row in ids.ids.chunks(ids.width().max(1)) {
                        black_box(row);
                    }
                }
                None
            }
            Ok(QueryResult::Solutions { rows, .. }) if !self.raw_ids => {
                count = rows.len();
                if count <= self.max_rows {
                    for row in rows {
                        black_box(row.as_slice());
                    }
                }
                None
            }
            Ok(_) => Some("unexpected_result"),
            Err(e) => Some(match e.kind {
                QueryErrorKind::Timeout => "timeout",
                QueryErrorKind::ResourceLimit => "memory_limit",
                QueryErrorKind::Unsupported => "unsupported",
                QueryErrorKind::Syntax => "syntax",
                QueryErrorKind::Storage => "storage_error",
                QueryErrorKind::Cancelled | QueryErrorKind::GraphState => "error",
            }),
        };
        let end = Instant::now();
        let answer = match failure {
            Some(status) => Err(status),
            None if count > self.max_rows => Err("oversized_rows"),
            None => Ok(result.expect("classified successful SELECT")),
        };
        Sample {
            elapsed: end - start,
            end,
            count,
            answer,
        }
    }

    fn run(&self, db: &impl Snapshot, query: &str) -> io::Result<Burst> {
        let gate = &Barrier::new(self.clients + 1);
        thread::scope(|scope| {
            let mut workers = Vec::with_capacity(self.clients);
            for _ in 0..self.clients {
                let mut calls = Vec::new();
                calls
                    .try_reserve_exact(self.iterations)
                    .map_err(io::Error::other)?;
                // Rendezvous only after all spawns succeed. On setup error,
                // dropping the senders releases any clients waiting here.
                let (arm, ready) = sync_channel(0);
                let handle = thread::Builder::new().spawn_scoped(scope, move || {
                    if ready.recv().is_ok() {
                        gate.wait();
                        for _ in 0..self.iterations {
                            calls.push(self.measure(db, query));
                        }
                    }
                    calls
                })?;
                workers.push((arm, handle));
            }
            for (arm, _) in &workers {
                arm.send(()).map_err(io::Error::other)?;
            }
            let mut clients = Vec::with_capacity(self.clients);
            let start = Instant::now();
            gate.wait();
            let mut last = start;
            for (_, handle) in workers {
                let samples = handle
                    .join()
                    .map_err(|_| io::Error::other("client panic"))?;
                last = last.max(samples.last().expect("positive iterations").end);
                clients.push(samples);
            }
            Ok(Burst {
                elapsed: last - start,
                clients,
            })
        })
    }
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

fn encode(result: QueryResult, db: &impl Snapshot, limit: usize) -> Result<Vec<u8>, &'static str> {
    match result {
        QueryResult::Ids(ids) => {
            let mut out = Body {
                bytes: Vec::new(),
                limit,
            };
            match results::serialize_ids_to(&ids, db, db.has_rdf12_terms(), &mut out) {
                Ok(()) => Ok(out.bytes),
                Err(results::WriteIdsError::Io(_)) => Err("oversized_bytes"),
                Err(results::WriteIdsError::Storage(_)) => Err("storage_error"),
            }
        }
        owned @ QueryResult::Solutions { .. } => {
            let (_, body) = results::serialize(&owned);
            if body.len() > limit {
                Err("oversized_bytes")
            } else {
                Ok(body.into_bytes())
            }
        }
        _ => Err("unexpected_result"),
    }
}

impl Burst {
    fn write(self, db: &impl Snapshot, limit: usize, out: &mut impl Write) -> io::Result<()> {
        let n: usize = self.clients.iter().map(Vec::len).sum();
        writeln!(out, "burst {n} {}", self.elapsed.as_nanos())?;
        for (client, calls) in self.clients.into_iter().enumerate() {
            for (iteration, sample) in calls.into_iter().enumerate() {
                let (status, body) =
                    match sample.answer.and_then(|answer| encode(answer, db, limit)) {
                        Ok(bytes) => ("ok", bytes),
                        Err(status) => (status, Vec::new()),
                    };
                let count = if status == "storage_error" {
                    0
                } else {
                    sample.count
                };
                writeln!(
                    out,
                    "{client} {iteration} {status} {} {count} {}",
                    sample.elapsed.as_nanos(),
                    body.len()
                )?;
                out.write_all(&body)?;
            }
        }
        out.flush()
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let (base, cache, plan) = Plan::parse(&args)?;
    disk_index::set_cache_budget_mb(cache)?;
    let snapshot = DiskSnapshot::open(base)?;
    let mut out = io::stdout().lock();
    writeln!(out, "ready {}", snapshot.count(Perm::Spo, &[])?)?;
    out.flush()?;
    for line in io::stdin().lock().lines() {
        plan.run(&snapshot, &line?)?
            .write(&snapshot, plan.max_bytes, &mut out)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Read;
    use triplelight::storage::MemorySnapshot;

    const COUNT: &str = "SELECT (COUNT(*) AS ?c) WHERE { ?s <urn:p> ?o }";

    fn snapshot() -> MemorySnapshot {
        MemorySnapshot::from_ntriples(
            b"<urn:a> <urn:p> <urn:b> .\n<urn:c> <urn:p> <urn:b> .\n".as_slice(),
        )
        .unwrap()
    }

    fn plan(clients: usize, raw_ids: bool) -> Plan {
        Plan {
            raw_ids,
            clients,
            iterations: 3,
            timeout: Duration::from_secs(15),
            memory: 8 << 20,
            spill: false,
            max_rows: 8,
            max_bytes: 4096,
        }
    }

    fn frames(
        db: &MemorySnapshot,
        p: &Plan,
        query: &str,
        status: &str,
        count: usize,
    ) -> Vec<Vec<u8>> {
        let burst = p.run(db, query).unwrap();
        let elapsed = burst.elapsed;
        assert_eq!(burst.clients.len(), p.clients);
        for series in &burst.clients {
            assert_eq!(series.len(), p.iterations);
            assert!(series.iter().map(|s| s.elapsed).sum::<Duration>() <= elapsed);
            assert!(series.windows(2).all(|pair| pair[0].end <= pair[1].end));
        }
        let mut bytes = Vec::new();
        burst.write(db, p.max_bytes, &mut bytes).unwrap();
        let mut wire = bytes.as_slice();
        let mut line = String::new();
        wire.read_line(&mut line).unwrap();
        assert_eq!(
            line,
            format!(
                "burst {} {}\n",
                p.clients * p.iterations,
                elapsed.as_nanos()
            )
        );
        let mut replies = Vec::new();
        for client in 0..p.clients {
            for iteration in 0..p.iterations {
                line.clear();
                wire.read_line(&mut line).unwrap();
                let columns: Vec<_> = line.split_ascii_whitespace().collect();
                assert_eq!(columns.len(), 6);
                assert_eq!(columns[0], client.to_string());
                assert_eq!(columns[1], iteration.to_string());
                assert_eq!(columns[2], status);
                assert!(columns[3].parse::<u128>().unwrap() <= elapsed.as_nanos());
                assert_eq!(columns[4], count.to_string());
                let size: usize = columns[5].parse().unwrap();
                assert_eq!(size > 0, status == "ok");
                let mut body = vec![0; size];
                wire.read_exact(&mut body).unwrap();
                replies.push(body);
            }
        }
        assert!(wire.is_empty());
        replies
    }

    #[test]
    fn concurrent_count_retains_all_typed_scratch_terms_after_budget_drop() {
        let db = snapshot();
        let expected = query_with(&db, COUNT, &Options::default()).unwrap();
        let body = results::serialize(&expected).1;
        assert!(body.contains("#integer") && body.contains("\"2\""));
        for clients in [1, 4] {
            for raw in [false, true] {
                let mut p = plan(clients, raw);
                for spill in [false, true] {
                    p.spill = spill;
                    let replies = frames(&db, &p, COUNT, "ok", 1);
                    assert!(replies.iter().all(|b| b.as_slice() == body.as_bytes()));
                }
            }
        }
    }

    #[test]
    fn repeated_failures_do_not_publish_partial_answers_or_poison_a_worker() {
        let db = snapshot();
        for raw in [false, true] {
            let mut p = plan(4, raw);
            p.max_rows = 0;
            frames(&db, &p, COUNT, "oversized_rows", 1);
            p.max_rows = 1;
            p.max_bytes = 1;
            frames(&db, &p, COUNT, "oversized_bytes", 1);
            p.max_bytes = 4096;
            frames(&db, &p, "SELECT WHERE", "syntax", 0);
            frames(&db, &p, "ASK WHERE { ?s ?p ?o }", "unexpected_result", 0);
            frames(&db, &p, COUNT, "ok", 1);
        }
    }

    #[test]
    fn each_request_can_exhaust_its_budget_or_deadline_without_losing_a_frame() {
        let db = snapshot();
        let query = "SELECT ?s WHERE { ?s <urn:p> ?o } ORDER BY DESC(?s)";
        for raw in [false, true] {
            let mut p = plan(4, raw);
            p.memory = 0;
            frames(&db, &p, query, "memory_limit", 0);
            p.memory = 8 << 20;
            p.timeout = Duration::ZERO;
            frames(&db, &p, query, "timeout", 0);
            p.timeout = Duration::from_secs(15);
            frames(&db, &p, query, "ok", 2);
        }
    }

    #[test]
    fn startup_validates_protocol_limits_and_closed_loop_dimensions() {
        let valid: Vec<_> = "burst-v1 ids store 256 2.5 128 1 2048 4 10 spill"
            .split_whitespace()
            .map(str::to_owned)
            .collect();
        let (base, cache, args) = Plan::parse(&valid).unwrap();
        assert_eq!((base, cache), ("store", 256));
        assert_eq!(args.timeout, Duration::from_millis(2500));
        assert_eq!(
            (args.memory, args.max_rows, args.max_bytes),
            (128 << 20, 1, 2048)
        );
        assert!(args.raw_ids && args.spill);
        for (index, value) in [
            (0, "ids-v1"),
            (1, "json"),
            (4, "nan"),
            (5, "18446744073709551615"),
            (8, "0"),
            (8, "2"),
            (9, "0"),
            (9, "18446744073709551615"),
            (10, "on"),
        ] {
            let mut broken = valid.clone();
            broken[index] = value.to_owned();
            assert!(Plan::parse(&broken).is_err());
        }
        assert!(Plan::parse(&valid[..10]).is_err());
    }
}
