//! Independent native point-only image and strict replay. The two
//! ordered feeds can be named pipes. Compare against trusted SPO
//! before use even if both construction feeds report the same counts.
#[path = "../../contract.rs"]
pub mod contract;
#[cfg(feature = "directory")]
#[path = "points/directory.rs"]
mod directory;
#[cfg(all(test, feature = "directory"))]
#[path = "points/directory_tests.rs"]
mod directory_tests;
#[cfg(feature = "placement")]
#[path = "points/place.rs"]
mod place;
#[path = "../mod.rs"]
pub mod radical;
#[path = "points/source.rs"]
mod source;
#[cfg(test)]
#[path = "points/tests.rs"]
mod tests;
#[cfg(all(test, feature = "orientation"))]
#[path = "points/turn_tests.rs"]
mod turn_tests;
#[cfg(feature = "orientation")]
#[path = "points/turns.rs"]
mod turns;
use contract::{Order, ORDERS};
use radical::stream::PointPlan;
use source::Source;
use std::{
    fs::{File, OpenOptions},
    io::{self, BufReader},
};

const NAMES: [&str; 6] = ["spo", "sop", "pso", "pos", "osp", "ops"];

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}
fn usage() -> io::Error {
    invalid(concat!(
        "plan N S P | native|pair SPO POS IMAGE N S P VECTORS DISK | ",
        "gate|open IMAGE N S P VECTORS | ",
        "[native-]spo|sop[-sweep]|pso[-sweep]|pos|osp[-sweep]|ops IMAGE N S P VECTORS SOURCE"
    ))
}
fn number<T: std::str::FromStr>(text: &str) -> io::Result<T> {
    text.parse().map_err(|_| invalid("invalid bound"))
}
fn limits(n: &str, s: &str, p: &str) -> io::Result<PointPlan> {
    PointPlan::new(number(n)?, number(s)?, number(p)?)
}

fn report(plan: PointPlan, bytes: u64) -> io::Result<()> {
    let open = plan.read_limit(bytes, None)?;
    let mut charges = [0; 6];
    for (i, key) in ORDERS.into_iter().enumerate() {
        charges[i] = plan.read_limit(bytes, Some(key))?;
    }
    print!("bytes={bytes} open_vectors={open}");
    for (name, cap) in NAMES.into_iter().zip(charges) {
        print!(" {name}_vectors={cap}");
    }
    println!();
    Ok(())
}

fn build(args: &[String], native: bool) -> io::Result<()> {
    let [one, two, path, n, s, p, v, d] = args else {
        return Err(usage());
    };
    let plan = limits(n, s, p)?;
    let available = [number(v)?, number(d)?];
    let [vectors, disk] = plan.required();
    if available[0] < vectors || available[1] < disk {
        return Err(invalid("insufficient build allowance"));
    }
    if one == "-" && two == "-" {
        return Err(invalid("cannot share stdin"));
    }
    let mut out = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .open(path)?;
    let spo = Source::open(one, ORDERS[0])?;
    let pos = Source::open(two, if native { ORDERS[3] } else { ORDERS[0] })?;
    let bill = plan.migrate(spo, pos, &mut out, available)?;
    out.sync_data()?;
    let b = &bill.build;
    let c = &b.counts;
    println!("source={} pos_source={} rows={} subjects={} labels={} predicates={} vector_ceiling={vectors} image_ceiling={disk}",c.source,b.pos_source,c.distinct,c.subjects,c.labels,c.predicates);
    println!(
        "rank_bytes={} lookup_bytes={} moved={} object_reads={} refills={}",
        b.rank_bytes, b.lookup_bytes, bill.moved, bill.object_reads, bill.refills
    );
    report(plan, bill.bytes)
}

fn scan_order(mode: &str) -> io::Result<Option<Order>> {
    if matches!(mode, "gate" | "open") {
        return Ok(None);
    }
    let name = mode.strip_prefix("native-").unwrap_or(mode);
    let name = match name {
        "sop-sweep" => "sop",
        "pso-sweep" => "pso",
        "osp-sweep" => "osp",
        _ => name,
    };
    let i = NAMES.iter().position(|&t| t == name).ok_or_else(usage)?;
    Ok(Some(ORDERS[i]))
}
fn read(mode: &str, args: &[String]) -> io::Result<()> {
    let [path, n, s, p, v, rest @ ..] = args else {
        return Err(usage());
    };
    let order = scan_order(mode)?;
    if rest.len() != usize::from(order.is_some()) {
        return Err(usage());
    }
    let plan = limits(n, s, p)?;
    let vectors = number(v)?;
    let file = File::open(path)?;
    let bytes = file.metadata()?.len();
    report(plan, bytes)?;
    let sweep = mode.ends_with("-sweep");
    if plan.read_limit(bytes, if sweep { None } else { order })? > vectors {
        return Err(invalid("insufficient read allowance"));
    }
    if mode == "gate" {
        return Ok(());
    }
    let mut reader = BufReader::with_capacity(1 << 20, file);
    let (db, breaks) = plan.open(&mut reader, bytes, vectors)?;
    let [rows, subjects, labels] = db.dimensions();
    println!("rows={rows} subjects={subjects} labels={labels} mandatory_row={} mandatory_label={} bonds={}",breaks.row,breaks.label,breaks.bonds);
    #[cfg(feature = "footprint")]
    println!("check_reads={}", db.check_reads());
    if let Some(key) = order {
        let layout = if mode.starts_with("native-") {
            key
        } else {
            ORDERS[0]
        };
        let mut source = Source::open(&rest[0], layout)?;
        let work = if sweep {
            let (work, b) = source.sweep(&db, key)?;
            println!("sweep_vectors={} scratch={} loads={} stores={} comparisons={} staged={} peak_runs={}",plan.read_limit(bytes,None)?,b.scratch,b.loads,b.stores,b.comparisons,b.staged,b.peak_runs);
            println!("inline_keys={} inline_rows={} local_rows={} heap_keys={} heap_rows={} bitmap_keys={} bitmap_rows={}",b.inline_keys,b.inline_rows,b.local_rows,b.heap_keys,b.heap_rows,b.bitmap_keys,b.bitmap_rows);
            work
        } else {
            source.compare(&db, key)?
        };
        println!(
            "verified=1 distinct={} reads={} buffered={} sorted={}",
            work.decoded, work.read_bytes, work.buffered, work.sorted
        );
    }
    Ok(())
}

fn run(args: &[String]) -> io::Result<()> {
    let [mode, rest @ ..] = args else {
        return Err(usage());
    };
    match mode.as_str() {
        #[cfg(feature = "orientation")]
        "orient" => turns::run(rest),
        #[cfg(feature = "placement")]
        "place" => place::run(rest),
        #[cfg(feature = "directory")]
        "forecast" => directory::run(rest),
        "plan" => {
            let [n, s, p] = rest else {
                return Err(usage());
            };
            let plan = limits(n, s, p)?;
            let [vectors, bytes] = plan.required();
            println!("vector_ceiling={vectors} image_ceiling={bytes}");
            report(plan, bytes)
        }
        "native" | "pair" => build(rest, mode == "native"),
        _ => read(mode, rest),
    }
}

fn main() -> io::Result<()> {
    run(&std::env::args().skip(1).collect::<Vec<_>>())
}
