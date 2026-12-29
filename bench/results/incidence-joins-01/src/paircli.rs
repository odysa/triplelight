//! Test interface. Pages use local ID order (center, left, right).
use super::{
    Image, Result, ensure, integer, invalid, open,
    pair::{Question, Shape, Statistics},
};
use std::{io::Write, time::Instant};

fn report(name: &str, trial: u64, s: &Statistics, live: usize, bytes: usize, ns: u128) {
    println!(
        concat!(
            "pair\tstrategy={}\ttrial={}\tanswer={}\tcenters={}\tsteps={}",
            "\tcovered={}\tlargest={}\tused={}\tallocated={}\ttotal_ns={}"
        ),
        name, trial, s.answer, s.centers, s.steps, s.covered, s.largest, live, bytes, ns
    );
}

fn prepare(img: &Image, shape: Shape, p: [u64; 2], mode: &str, calls: u64) -> Result<()> {
    ensure(calls > 0, "at least one call required")?;
    for i in 0..calls {
        let start = Instant::now();
        let q = Question::new(img, shape, p);
        match mode {
            "scan" | "jump" => {
                let s = q.count(mode == "jump");
                report(mode, i, &s, 0, 0, start.elapsed().as_nanos());
            }
            "view" => {
                let view = q.view()?;
                report(
                    mode,
                    i,
                    view.stats(),
                    view.used(),
                    view.allocated(),
                    start.elapsed().as_nanos(),
                );
            }
            _ => return Err(invalid("unknown paired reader")),
        }
    }
    Ok(())
}

pub fn execute(
    limits: crate::Limits,
    path: &str,
    shape: &str,
    p: [u64; 2],
    args: &[String],
) -> Result<()> {
    let role = Shape::parse(shape)?;
    let img = open(path, limits)?;
    if let [mode, calls] = args {
        if mode != "cert" {
            return prepare(&img, role, p, mode, integer(calls)?);
        }
    }
    let at = Instant::now();
    let view = Question::new(&img, role, p).view()?;
    report(
        "view",
        0,
        view.stats(),
        view.used(),
        view.allocated(),
        at.elapsed().as_nanos(),
    );
    match args {
        [mode, file] if mode == "cert" => {
            let start = Instant::now();
            let peak = crate::publish::commit(file, |out| {
                view.certificate(|n| out.write_all(&n.to_le_bytes()))
            })?;
            println!("cert\tscratch={peak}\tns={}", start.elapsed().as_nanos());
        }
        [mode, target, len, offsets @ ..] if mode == "pages" && !offsets.is_empty() => {
            let width = integer(len)?;
            ensure(width <= 65536, "page limit")?;
            for (i, n) in offsets.iter().enumerate() {
                let offset = integer(n)?;
                let mut buf = Vec::with_capacity(width as usize * 24);
                let start = Instant::now();
                let (rows, peak) = view.page(offset, width, |row| {
                    for x in row {
                        buf.extend_from_slice(&x.to_le_bytes())
                    }
                    Ok(())
                })?;
                let ns = start.elapsed().as_nanos();
                crate::publish::commit(&format!("{target}/{i}.le"), |file| file.write_all(&buf))?;
                println!(
                    "page\tindex={i}\toffset={offset}\tlimit={width}\trows={rows}\tscratch={peak}\tns={ns}"
                );
            }
        }
        _ => {
            return Err(invalid(
                "expected scan|jump|view CALLS, cert FILE, or pages DIR LIMIT OFFSETS...",
            ));
        }
    }
    Ok(())
}
