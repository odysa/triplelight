//! Install a histogram-selected directory before opening the query
//! stream. Profiles contain neither expected slots nor query order.
use super::{contract::Work, invalid, limits, number, turns};
use crate::radical::placement::Workload;
use crate::radical::{
    placement::directory::{Forecast, Format, Mass},
    stair::PointIndex,
    Orientation,
};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read, Write},
};

fn word(raw: &[u8]) -> u32 {
    u32::from_le_bytes(raw[..4].try_into().unwrap())
}

fn profile(path: &str, count: usize) -> io::Result<Vec<Mass>> {
    let mut file = BufReader::new(File::open(path)?);
    let mut data = Vec::with_capacity(count);
    for _ in 0..count {
        let mut raw = [0; 12];
        file.read_exact(&mut raw)?;
        data.push(Mass {
            slot: word(&raw),
            forward: word(&raw[4..]),
            inverse: word(&raw[8..]),
        });
    }
    if !file.fill_buf()?.is_empty() {
        return Err(invalid("extra histogram bytes"));
    }
    Ok(data)
}

fn serve(db: &PointIndex) -> io::Result<(u32, u64)> {
    let mut stream = io::stdin().lock();
    let mut w = Work::default();
    let mut count = 0u32;
    while !stream.fill_buf()?.is_empty() {
        count = count
            .checked_add(1)
            .ok_or_else(|| invalid("too many requests"))?;
        let mut raw = [0; 9];
        stream.read_exact(&mut raw)?;
        let backward = match raw[8] {
            0 => false,
            1 => true,
            _ => return Err(invalid("unknown probe direction")),
        };
        let found = db.mapping(word(&raw) as usize, backward, &mut w)?;
        if found != word(&raw[4..]) as usize {
            return Err(invalid("wrong answer"));
        }
    }
    Ok((count, w.read_bytes))
}

pub(super) fn run(args: &[String]) -> io::Result<()> {
    let [path, n, s, p, k, training, vectors, mode, rent] = args else {
        return Err(invalid(
            "forecast IMAGE N S P K PROFILE LIMIT posting|subject|dense|forest-0..3 RENT",
        ));
    };
    let format = match mode.as_str() {
        "posting" => Format::Posting,
        "subject" => Format::Subject,
        "dense" => Format::Dense,
        other => Format::Forest(number(
            other
                .strip_prefix("forest-")
                .ok_or_else(|| invalid("unknown directory format"))?,
        )?),
    };
    let plan = limits(n, s, p)?;
    let file = File::open(path)?;
    let size = file.metadata()?.len();
    let count = number(k)?;
    let ceiling = plan.placement_limit(size, count, Workload::Forecast(format))?;
    let limit = number(vectors)?;
    if limit < ceiling {
        return Err(invalid("insufficient forecast allowance"));
    }
    let (mut db, _) = plan.open(&mut BufReader::with_capacity(1 << 20, file), size, limit)?;
    let rent = number(rent)?;
    let data = profile(training, count)?;
    let receipt = db.install(Forecast {
        format,
        rent,
        profile: &data,
    })?;
    drop(data);
    let [n, _, _] = db.dimensions();
    println!(
        "ready=1 bytes={size} rows={n} vectors={ceiling} peak={} resident={} demand={}",
        receipt.peak, receipt.resident, receipt.demand
    );
    io::stdout().flush()?;
    let served = serve(&db);
    let last = db.orient(Orientation::Posting)?;
    turns::compare(&db, path, size)?;
    let (requests, reads) = served?;
    let total = receipt.price(reads, &last);
    #[cfg(feature = "footprint")]
    println!("check_reads={}", db.check_reads());
    if let Some(price) = receipt.predicted {
        println!("forecast={price}");
    }
    let stats = &receipt.planning;
    println!(
        "groups={} positive={} selected={} arcs={} searches={} visits={}",
        stats.groups, stats.positive, stats.selected, stats.arcs, stats.searches, stats.visits
    );
    println!(
        "planner_reads={} planner_vectors={} planner_peak={}",
        stats.packed, stats.vectors, stats.peak
    );
    let c = &receipt.conversion;
    println!(
        "nodes={} records={} words={} conversion={} compact_peak={}",
        c.visits, c.records, c.words, c.traffic, c.peak
    );
    println!(
        "requests={requests} reads={reads} selector={} rent={} applied={total}",
        receipt.selector,
        usize::from(rent) * receipt.resident
    );
    turns::bill(0, receipt.first);
    turns::bill(1, last);
    Ok(())
}
