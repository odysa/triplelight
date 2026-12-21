//! One binary and one streaming result consumer for all experimental indexes.
//! The production adapters and research formats are only linked in this trial.
#[path = "../adaptive/mod.rs"]
pub mod adaptive;
#[path = "../operations.rs"]
mod operations;
#[path = "../permutations.rs"]
mod permutations;
mod query;
mod sparql;

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;
#[path = "../radical/mod.rs"]
pub mod radical;
#[path = "../succinct/mod.rs"]
pub mod succinct;

use contract::{Index, Triple};
use production::{contract, Independent, Production, Shared};
use serde_json::{json, Value};
use std::fs::{self, File};
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::path::Path;
use std::time::Instant;

fn invalid(msg: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, msg)
}

fn read_sorted(path: &Path) -> io::Result<Vec<Triple>> {
    let source = File::open(path)?;
    let len = source.metadata()?.len();
    if len % 24 != 0 {
        return Err(invalid("short input"));
    }
    let mut input = BufReader::with_capacity(1 << 20, source);
    let mut rows =
        Vec::with_capacity(usize::try_from(len / 24).map_err(|_| invalid("input size"))?);
    for _ in 0..len / 24 {
        let mut row = [0u64; 3];
        for id in &mut row {
            let mut value = [0; 8];
            input.read_exact(&mut value)?;
            *id = u64::from_le_bytes(value);
        }
        if rows.last().is_some_and(|last| last > &row) {
            return Err(invalid("expected ascending SPO"));
        }
        rows.push(row);
    }
    Ok(rows)
}

fn stats<T: Index>(index: &T) -> Value {
    let size = index.size();
    json!({"payload":size.payload,"navigation":size.navigation,"replicas":size.replicas,
           "framing":size.framing,"total":size.payload+size.navigation+size.replicas+size.framing})
}

fn build<T: Index>(input: &Path, image: &Path) -> io::Result<()> {
    let start = Instant::now();
    let rows = read_sorted(input)?;
    let count = rows.len();
    let input_ns = start.elapsed().as_nanos();
    let started = Instant::now();
    let index = T::build(&rows);
    let elapsed = started.elapsed().as_nanos();
    drop(rows);
    let packed = Instant::now();
    let mut target = BufWriter::with_capacity(1 << 20, File::create_new(image)?);
    index.write(&mut target)?;
    target.flush()?;
    target.get_ref().sync_all()?;
    let write_ns = packed.elapsed().as_nanos();
    let size = stats(&index);
    if size["total"] != target.get_ref().metadata()?.len() {
        return Err(invalid("wrong image accounting"));
    }
    println!(
        "{}",
        json!({"format":"unified-build-v1","engine":T::NAME,"input_rows":count,
        "load_ns":input_ns,"build_ns":elapsed,"persist_ns":write_ns,"size":size})
    );
    Ok(())
}

fn trace<T: Index>(_: &T) -> Value {
    Value::Null
}

macro_rules! native_diagnostics {
    ($i:expr) => {
        json!({"projection":$i.projection(),"packed_counts":$i.packed_counts(),
               "cache":$i.cache_trace(),"derived":$i.take_derived_trace()})
    };
}

fn run<T: Index + Send + Sync + 'static>(
    args: &[String],
    native: Option<fn(&Path) -> io::Result<T>>,
    diagnostics: fn(&T) -> Value,
) -> io::Result<()> {
    let input = Path::new(&args[2]);
    let output = Path::new(&args[3]);
    if args[1] == "build" {
        return build::<T>(input, output);
    }
    let proof = match args[1].as_str() {
        "sparql" => return sparql::start::<T>(input, output),
        "proof" => true,
        "time" => false,
        _ => return Err(invalid("action must be build, sparql, proof or time")),
    };
    let queries = query::load(&fs::read(output)?)?;
    let start = Instant::now();
    let attached = input.is_dir();
    let index = if attached {
        native.ok_or_else(|| invalid("cannot attach this backend"))?(input)?
    } else {
        let bytes = fs::read(input)?;
        T::open(&bytes)?
    };
    let open_ns = start.elapsed().as_nanos();
    let mut stream = BufWriter::new(io::stdout().lock());
    writeln!(
        stream,
        "{}",
        json!({"format":"unified-query-v1","engine":T::NAME,"open_ns":open_ns,
        "size":stats(&index),"native":attached,"proof":proof,"queries":queries.len()})
    )?;
    stream.flush()?;
    for (slot, q) in queries.iter().enumerate() {
        let mut result = if proof {
            query::measure::<T, true>(&index, q)
        } else {
            query::measure::<T, false>(&index, q)
        };
        result["slot"] = json!(slot);
        if proof {
            result["extra"] = diagnostics(&index);
        }
        writeln!(stream, "{result}")?;
        stream.flush()?;
    }
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    if args.len() != 4 {
        return Err(invalid(
            "relation-trial ARM build SPO IMAGE | ARM (proof|time) IMAGE-OR-STORE REQUESTS | ARM sparql IMAGE CONFIG",
        ));
    }
    production::set_cache_budget_mb(128)?;
    match args[0].as_str() {
        "A" => run::<Production>(&args, Some(|p| Production::attach(p)), |i| {
            native_diagnostics!(i)
        }),
        "B" => run::<Independent>(&args, Some(|p| Independent::attach(p)), |i| {
            native_diagnostics!(i)
        }),
        "C" => run::<Shared>(&args, Some(|p| Shared::attach(p)), |i| {
            native_diagnostics!(i)
        }),
        "D" => run::<succinct::Relation>(&args, None, trace),
        "E" => run::<adaptive::Relation>(&args, None, trace),
        "F" => run::<radical::Relation>(&args, None, trace),
        "one" => run::<permutations::Copies<1>>(&args, None, trace),
        "cyclic" => run::<permutations::Copies<3>>(&args, None, trace),
        "six" => run::<permutations::Copies<6>>(&args, None, trace),
        _ => Err(invalid("unknown relation arm")),
    }
}
