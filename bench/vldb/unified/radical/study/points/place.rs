//! One priced, ordered probe interval. Independently supplied target
//! positions check every request and never participate in optimization.
use super::{invalid, limits, number, turns};
use crate::radical::placement::{Batch, Mode, Probe, Workload};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read},
};

fn read(count: usize) -> io::Result<Vec<Probe>> {
    let mut source = BufReader::new(io::stdin().lock());
    let mut trace = Vec::with_capacity(count);
    for _ in 0..count {
        let mut raw = [0; 9];
        source.read_exact(&mut raw)?;
        let backward = match raw[8] {
            0 => false,
            1 => true,
            _ => return Err(invalid("unknown probe direction")),
        };
        trace.push(Probe {
            source: u32::from_le_bytes(raw[0..4].try_into().unwrap()),
            expected: u32::from_le_bytes(raw[4..8].try_into().unwrap()),
            backward,
        });
    }
    if !source.fill_buf()?.is_empty() {
        return Err(invalid("extra trace bytes"));
    }
    Ok(trace)
}

pub(super) fn run(args: &[String]) -> io::Result<()> {
    let [path, n, s, p, q, repeats, limit, policy] = args else {
        return Err(invalid(
            "place IMAGE N S P Q REPEATS LIMIT posting|subject|tagged|independent|best|window|single|stay|answers|cache",
        ));
    };
    let plan = limits(n, s, p)?;
    let mode = match policy.as_str() {
        "posting" => Mode::Posting,
        "subject" => Mode::Subject,
        "tagged" => Mode::Tagged,
        "independent" => Mode::Independent,
        "best" => Mode::Best,
        "window" => Mode::Window,
        "single" => Mode::Single,
        "stay" => Mode::Stay,
        "answers" => Mode::Answers,
        "cache" => Mode::Cache,
        _ => return Err(invalid("unknown placement policy")),
    };
    let count: usize = number(q)?;
    let repeats: u32 = number(repeats)?;
    if repeats == 0 || count > u32::MAX as usize / repeats as usize {
        return Err(invalid("unsupported trace size"));
    }
    let file = File::open(path)?;
    let bytes = file.metadata()?.len();
    let ceiling = plan.placement_limit(bytes, count, Workload::Trace { repeats, mode })?;
    let budget = number(limit)?;
    if budget < ceiling {
        return Err(invalid("insufficient placement allowance"));
    }
    let (mut db, _) = plan.open(&mut BufReader::with_capacity(1 << 20, file), bytes, budget)?;
    let trace = read(count)?;
    let out = db.exercise(Batch {
        trace: &trace,
        repeats,
        mode,
    })?;
    let [n, _, _] = db.dimensions();
    println!(
        "bytes={bytes} rows={n} vectors={ceiling} trace={} replay={}",
        size_of_val(trace.as_slice()),
        size_of::<Probe>() as u64 * out.probes
    );
    #[cfg(feature = "footprint")]
    println!("check_reads={}", db.check_reads());
    let c = &out.cost;
    if mode.memoized() {
        println!("memo={}", out.memo);
    } else if mode == Mode::Stay {
        println!("posting={}", c.posting);
    } else if mode.sparse() {
        println!(
            "posting={} window={} independent={}",
            c.posting, c.tagged, c.independent
        );
    } else {
        println!(
            "posting={} subject={} tagged={} independent={}",
            c.posting, c.subject, c.tagged, c.independent
        );
    }
    let stats = &out.planning;
    println!(
        "groups={} positive={} forced={} selected={} arcs={} searches={} visits={}",
        stats.groups,
        stats.positive,
        stats.forced,
        stats.selected,
        stats.arcs,
        stats.searches,
        stats.visits
    );
    println!(
        "planner_reads={} planner_vectors={} planner_peak={} data_peak={}",
        stats.packed, stats.vectors, stats.peak, out.peak
    );
    println!(
        "order={} probes={} selector={} reads={} applied={}",
        out.mode as usize, out.probes, out.selector, out.reads, out.applied
    );
    for (i, cost) in out.moves.into_iter().enumerate() {
        turns::bill(i, cost);
    }
    turns::compare(&db, path, bytes)
}
