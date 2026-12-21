//! Stage preflight and independently verify one canonical reverse image
//! per invocation. No heap copy of the entire input stream is taken.
#[path = "replay/budget.rs"]
mod budget;
#[path = "replay/compare.rs"]
mod compare;
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../mod.rs"]
pub mod radical;

use budget::Plan;
use compare::OrderCheck;
use contract::{Index, ORDERS};
use radical::{CycleCheck, Relation, ScanMethod, Validation};
use std::fs::File;
use std::io::{self, BufReader, Read};

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

fn reopen(file: &mut File, bytes: u64) -> io::Result<Relation> {
    let mut input = BufReader::with_capacity(65536, file);
    let (db, proof) =
        Relation::open_reader_with(&mut input, bytes, Validation::Ready, CycleCheck::Walk)?;
    let samples = proof
        .samples
        .ok_or_else(|| invalid("missing global cycle samples"))?;
    println!(
        "walk_workspace={} check_workspace={} check_probes={} check_bytes={}",
        samples.workspace, proof.workspace, proof.owner_checks, proof.incidence_bytes
    );
    Ok(db)
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [mode, path, cap, vectors, scan, rest @ ..] = args.as_slice() else {
        return Err(invalid(
            "gate|spo|pos|ops|native-pos|native-ops IMAGE CAP VECTOR_BYTES SWEEP_BYTES [SOURCE]",
        ));
    };
    let mut file = File::open(path)?;
    let plan = Plan::inspect(
        &mut file,
        vectors.parse().map_err(io::Error::other)?,
        scan.parse().map_err(io::Error::other)?,
        cap.parse().map_err(io::Error::other)?,
    )?;
    plan.announce();
    if mode == "gate" && rest.is_empty() {
        return Ok(());
    }
    let [source] = rest else {
        return Err(invalid("verification needs exactly one input"));
    };
    let route = OrderCheck::parse(mode)?;
    let (bytes, n, budget) = plan.admit(route.spo())?;
    let db = reopen(&mut file, bytes)?;
    let reader: Box<dyn Read> = if source == "-" {
        Box::new(io::stdin().lock())
    } else {
        Box::new(File::open(source)?)
    };
    route.verify(&db, BufReader::with_capacity(24 * 4096, reader), n, budget)
}

#[cfg(test)]
#[path = "replay/tests.rs"]
mod tests;
