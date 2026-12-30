#![forbid(unsafe_code)]
//! Trusted SEG margins. Emit no term or predicate IDs.
mod margins;
mod seg;

use std::{
    env,
    io::{self, Write},
    path::Path,
};

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

fn check(ok: bool, reason: &'static str) -> io::Result<()> {
    if ok { Ok(()) } else { Err(invalid(reason)) }
}

fn main() -> io::Result<()> {
    let argv = env::args_os().collect::<Vec<_>>();
    check(argv.len() == 2, "expected histogram SEG")?;
    let mut hist = io::BufWriter::new(io::stdout().lock());
    let mut audit = io::BufWriter::new(io::stderr().lock());
    writeln!(hist, "frame\tside\tdegree\tcount")?;
    writeln!(
        audit,
        "frame\tn\trows\tcols\tr_single\tc_single\tr_max\tc_max\tr_sq\tc_sq\tcursor_bytes"
    )?;
    seg::inspect(Path::new(&argv[1]), |frames, total| {
        let mut covered = 0;
        for (i, frame) in frames.iter().enumerate() {
            let (r, c, heap) = margins::extract(frame, |_| (), |_| ())?;
            for (letter, side) in [('R', &r), ('C', &c)] {
                for (d, v) in side.buckets() {
                    writeln!(hist, "{i}\t{letter}\t{d}\t{v}")?;
                }
            }
            writeln!(
                audit,
                "{i}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{heap}",
                frame.n,
                r.vertices,
                c.vertices,
                r.singles(),
                c.singles(),
                r.max,
                c.max,
                r.squares,
                c.squares
            )?;
            covered += frame.n;
        }
        check(covered == total, "row mass")
    })?;
    hist.flush()?;
    audit.flush()
}
