#![forbid(unsafe_code)]
//! Standalone experiment, with no dependency on engine query or storage crates.
mod audit;
mod base;
mod pack;

use std::{
    io::{self, Write},
    path::Path,
};

const FOOTER: u64 = u64::from_le_bytes(*b"TLCRS001");
const FORMAT: u64 = u64::from_le_bytes(*b"COARSE01");
const MARK: u64 = u64::from_le_bytes(*b"TLBLK001");
const RESERVE: usize = 192 << 20;
const LIMIT: usize = 2560 << 20;

fn require(ok: bool, why: &'static str) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::new(io::ErrorKind::InvalidData, why))
    }
}
fn words(out: &mut impl Write, values: &[u64]) -> io::Result<()> {
    for value in values {
        out.write_all(&value.to_le_bytes())?;
    }
    Ok(())
}
fn main() -> io::Result<()> {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    match args.as_slice() {
        [op, input, plan, out] if op == "pack" => {
            pack::run(Path::new(input), Path::new(plan), Path::new(out))
        }
        [op, input] if op == "audit" => audit::run(Path::new(input)),
        _ => require(
            false,
            "use pack GRAPH.SEG PLAN.TSV NEW_IMAGE or audit IMAGE",
        ),
    }
}
