//! Disposable point-image orientation. Five concatenated, separately
//! bounded native-order references must match. Never publish a turned
//! image or open the source for writing.
use super::{invalid, limits, number, usage, Source, NAMES, ORDERS};
use crate::radical::{Orientation, Transition};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read, Write},
};

struct Same<R>(R);
impl<R: BufRead> Write for Same<R> {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        let expected = self.0.fill_buf()?;
        let take = b.len().min(expected.len());
        if take == 0 && !b.is_empty() || b[..take] != expected[..take] {
            return Err(invalid("restored image mismatch"));
        }
        self.0.consume(take);
        Ok(take)
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

pub(super) fn bill(i: usize, t: Transition) {
    println!(
        "gaps{i}={} cycles{i}={} eligible{i}={} switched{i}={} fields{i}={}",
        t.gaps, t.cycles, t.eligible, t.switched, t.fields
    );
    println!("turn_reads{i}={} writes{i}={} lines{i}={} tag_reads{i}={} tag_writes{i}={} tag_lines{i}={}",
        t.reads, t.writes, t.lines, t.tag_reads, t.tag_writes, t.tag_lines);
    println!(
        "scratch_reads{i}={} scratch_writes{i}={} temp{i}={} resident{i}={} peak{i}={}",
        t.scratch_reads, t.scratch_writes, t.scratch, t.resident, t.peak
    );
}

pub(super) fn run(args: &[String]) -> io::Result<()> {
    let [path, n, s, p, budget, key] = args else {
        return Err(usage());
    };
    let order = ORDERS[NAMES
        .iter()
        .position(|&name| name == key)
        .ok_or_else(usage)?];
    let sweep = matches!(key.as_str(), "sop" | "pso" | "osp");
    let plan = limits(n, s, p)?;
    let file = File::open(path)?;
    let bytes = file.metadata()?.len();
    let bound = plan.orientation_limit(bytes)?;
    let budget: u64 = number(budget)?;
    if budget < bound {
        return Err(invalid("insufficient orientation allowance"));
    }
    let (mut db, _) = plan.open(&mut BufReader::with_capacity(1 << 20, file), bytes, budget)?;
    let [n, _, _] = db.dimensions();
    println!("rows={n} bytes={bytes} vectors={bound}");
    #[cfg(feature = "footprint")]
    println!("check_reads={}", db.check_reads());
    use Orientation::*;
    for (i, goal) in [Posting, Subject, Even, Subject, Posting]
        .into_iter()
        .enumerate()
    {
        bill(i, db.orient(goal)?);
        let stream = io::stdin().lock().take(24 * n as u64);
        let mut data = Source::new(Box::new(stream), order);
        let (work, extra) = if sweep {
            data.sweep(&db, order)?
        } else {
            (data.compare(&db, order)?, Default::default())
        };
        println!(
            "reads{i}={} distinct{i}={} scratch{i}={} loads{i}={} stores{i}={} comparisons{i}={}",
            work.read_bytes,
            work.decoded,
            extra.scratch,
            extra.loads,
            extra.stores,
            extra.comparisons
        );
    }
    if !io::stdin().lock().fill_buf()?.is_empty() {
        return Err(invalid("excess reference bytes"));
    }
    compare(&db, path, bytes)
}

pub(super) fn compare(
    db: &crate::radical::stair::PointIndex,
    path: &str,
    bytes: u64,
) -> io::Result<()> {
    let mut compare = Same(BufReader::with_capacity(1 << 20, File::open(path)?));
    db.restored(&mut compare)?;
    if !compare.0.fill_buf()?.is_empty() {
        return Err(invalid("short restoration"));
    }
    println!("restored={bytes} verified=1");
    Ok(())
}
