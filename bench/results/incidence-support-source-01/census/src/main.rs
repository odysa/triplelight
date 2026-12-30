//! Bounded census of two transposed support relations on an authenticated
//! immutable TLCRS001 generation. The supervisor owns the input commitment.
mod image;
mod mapping;
mod merge;
mod profile;
mod sizes;

use std::{
    error::Error,
    io::{self, BufWriter, Write},
    path::Path,
};

type Result<T> = std::result::Result<T, Box<dyn Error>>;

fn ensure(test: bool, reason: &'static str) -> Result<()> {
    if test { Ok(()) } else { Err(reason.into()) }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    S,
    O,
    Dual,
}

impl Mode {
    fn name(self) -> &'static str {
        match self {
            Self::S => "s",
            Self::O => "o",
            Self::Dual => "dual",
        }
    }
}

#[derive(Clone, Copy)]
struct Predicate {
    id: u64,
    rows: u32,
    objects: u32,
}

#[derive(Clone, Copy)]
struct Pair {
    ordinal: u32,
    s: u32,
    o: u32,
}

struct Output<W> {
    destination: W,
    mode: Mode,
    records: u64,
}

impl<W: Write> Output<W> {
    fn write(&mut self, key: u64, roster: &[Predicate], pairs: &[Pair]) -> Result<()> {
        let mut row = [0u8; 24];
        row[..8].copy_from_slice(&key.to_le_bytes());
        for pair in pairs {
            let p = roster[pair.ordinal as usize].id;
            row[8..16].copy_from_slice(&p.to_le_bytes());
            if self.mode == Mode::Dual {
                row[16..20].copy_from_slice(&pair.s.to_le_bytes());
                row[20..].copy_from_slice(&pair.o.to_le_bytes());
                self.destination.write_all(&row)?;
            } else {
                self.destination.write_all(&row[..16])?;
            }
        }
        self.records += pairs.len() as u64;
        Ok(())
    }

    fn report(&self, out: &mut impl Write) -> Result<()> {
        let size = if self.mode == Mode::Dual { 24 } else { 16 };
        writeln!(
            out,
            "wire\t{}\t{}\t{}",
            self.mode.name(),
            self.records,
            self.records * size
        )?;
        Ok(())
    }
}

fn run(file: &mapping::Image<'_>, mode: Mode) -> Result<()> {
    file.check()?;
    let (inputs, roster, total) = image::open(file.words(), mode)?;
    let mut stats = profile::Census::new(&roster, mode)?;
    let mut output = Output {
        destination: BufWriter::with_capacity(256 << 10, io::stdout().lock()),
        mode,
        records: 0,
    };
    merge::walk(inputs, |key, pairs| {
        stats.observe(key, pairs);
        output.write(key, &roster, pairs)
    })?;
    output.destination.flush()?;
    file.check()?;
    stats.verify(total, output.records)?;
    let mut report = BufWriter::new(io::stderr().lock());
    stats.summary(&mut report)?;
    output.report(&mut report)?;
    stats.details(&mut report)?;
    report.flush()?;
    file.check()
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().collect();
    ensure(args.len() == 3, "expected IMAGE s|o|dual")?;
    let mode = match args[2].to_str() {
        Some("s") => Mode::S,
        Some("o") => Mode::O,
        Some("dual") => Mode::Dual,
        _ => return Err("unknown role".into()),
    };
    // SAFETY: caller holds the supervisor lock and guarantees the mapped
    // generation cannot change via this pathname or any other alias.
    let file = unsafe { mapping::Image::open(Path::new(&args[1]))? };
    run(&file, mode)
}
