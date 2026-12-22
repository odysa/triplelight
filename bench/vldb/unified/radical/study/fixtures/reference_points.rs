//! Independent, in-memory construction of the all-point reference.
//! This is an oracle for small, strictly sorted transfer inputs only.
#[path = "../../../contract.rs"]
pub mod contract;
#[path = "../../mod.rs"]
pub mod radical;
use contract::{Index, Triple};
use radical::stair::{Navigation, Staircase};
use std::io::{self, BufWriter, Write};

fn main() -> io::Result<()> {
    let raw = std::fs::read(std::env::args().nth(1).unwrap())?;
    assert_eq!(raw.len() % 24, 0);
    let rows = raw
        .chunks_exact(24)
        .map(|bytes| [0, 8, 16].map(|k| u64::from_le_bytes(bytes[k..k + 8].try_into().unwrap())))
        .collect::<Vec<Triple>>();
    assert!(rows.windows(2).all(|a| a[0] < a[1]));
    let index = Staircase::points(&rows, Navigation::Sweep);
    let mut output = BufWriter::with_capacity(1 << 20, io::stdout().lock());
    index.write(&mut output)?;
    output.flush()
}
