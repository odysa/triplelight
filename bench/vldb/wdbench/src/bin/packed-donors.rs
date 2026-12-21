//! Serial diagnostic for one POS prefix per line. The caller must consume
//! the announced body before reading another header. Term spellings are
//! only for constructing private SPARQL inputs and must not enter receipts.
use std::cell::Cell;
use std::error::Error;
use std::io::{self, BufRead, Write};
use std::time::Instant;

use triplelight::model::{Perm, TermId};
use triplelight::storage::{Dictionary, DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

const ROWS: usize = 1 << 20;

fn process(
    snapshot: &DiskSnapshot,
    mode: &str,
    key: [TermId; 2],
    body: &mut Vec<u8>,
    output: &mut impl Write,
) -> io::Result<()> {
    body.clear();
    let polls = Cell::new(0u64);
    let check = || polls.set(polls.get() + 1);
    let mut seen = 0u64;
    let mut push = |id: TermId| {
        if seen < ROWS as u64 {
            body.extend_from_slice(&id.0.to_le_bytes());
        }
        seen += 1;
    };
    let before = disk_index::cache_trace_snapshot();
    let start = Instant::now();
    let count = match mode {
        "cursor" => {
            for batch in snapshot.scan(Perm::Pos, &key) {
                for &id in &batch?.cols[2] {
                    push(id);
                }
            }
            Some(seen)
        }
        "count" => snapshot.intersect_tails(&[(Perm::Pos, key)], &check, None)?,
        "stream" => snapshot.intersect_tails(&[(Perm::Pos, key)], &check, Some(&mut push))?,
        _ => return Err(io::Error::other("unknown probe")),
    };
    let ns = start.elapsed().as_nanos();
    let after = disk_index::cache_trace_snapshot();
    if (mode != "count" && count.unwrap_or_default() != seen) || seen > ROWS as u64 {
        return Err(io::Error::other("invalid or oversized probe"));
    }
    let status = if count.is_some() { "ok" } else { "declined" };
    let delta = |slot: usize, metric: usize| after[slot][metric] - before[slot][metric];
    let all = |metric| {
        (0..disk_index::TRACE_SLOTS)
            .map(|slot| delta(slot, metric))
            .sum::<u64>()
    };
    writeln!(
        output,
        "{status} {ns} {} {} {} {} {} {} {} {} {}",
        count.unwrap_or_default(),
        body.len(),
        polls.get(),
        delta(3, 2),
        delta(3, 3),
        delta(4, 2),
        delta(4, 3),
        all(2),
        all(3)
    )?;
    output.write_all(body)
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, dir, cache] = args.as_slice() else {
        return Err("usage: packed-donors BASE CACHE_MIB".into());
    };
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    let snapshot = DiskSnapshot::open(dir)?;
    let mut output = io::stdout().lock();
    let mut body = Vec::with_capacity(ROWS * 8);
    writeln!(output, "ready {}", snapshot.count(Perm::Spo, &[])?)?;
    output.flush()?;
    for line in io::stdin().lock().lines() {
        let input = line?;
        let mut fields = input.split_ascii_whitespace();
        let mode = fields.next().ok_or("missing probe")?;
        let mut next = || -> Result<TermId, Box<dyn Error>> {
            Ok(TermId(fields.next().ok_or("missing key")?.parse()?))
        };
        let key = [next()?, next()?];
        if fields.next().is_some() {
            return Err("extra key".into());
        }
        if mode == "terms" {
            let text = format!(
                "{} {}",
                snapshot.resolve(key[0])?,
                snapshot.resolve(key[1])?
            );
            writeln!(output, "terms {}", text.len())?;
            output.write_all(text.as_bytes())?;
        } else {
            process(&snapshot, mode, key, &mut body, &mut output)?;
        }
        output.flush()?;
    }
    Ok(())
}
