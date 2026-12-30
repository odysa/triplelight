#![forbid(unsafe_code)]
//! Exact weighted count from authenticated SEG margins and selected full lists.
mod lookup;
mod margins;
mod policy;
mod schedule;
mod seg;

use lookup::Lookup;
use schedule::{Arm, Schedule};
use seg::{
    Frame,
    blocks::Bank,
    sparse::{Access, Cost},
};
use std::{
    env,
    io::{self, Write},
    path::Path,
    time::Instant,
};

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}
fn check(ok: bool, reason: &'static str) -> io::Result<()> {
    if ok { Ok(()) } else { Err(invalid(reason)) }
}

fn forward<'a>(
    f: &Frame<'a>,
    bank: &mut Bank<'a>,
    map: &Lookup,
    plan: &mut Schedule,
) -> io::Result<Cost> {
    let mut fields = Access::new(f.labels, bank, 0);
    if plan.price(true) > 0 {
        map.rows.each(|start, d| {
            let id = plan.lookup(true, d);
            if id == 0 {
                return Ok(());
            }
            let mut previous = None;
            for i in start..start + d {
                let j = fields.at(u64::from(i))?;
                check(
                    j < f.g && previous.is_none_or(|p| p < j),
                    "forward label or order",
                )?;
                previous = Some(j);
                plan.observe(true, id, d, map.cols.degree(j as usize))?;
            }
            Ok(())
        })?;
    }
    let result = fields.cost();
    check(result.entries == plan.price(true), "row budget")?;
    Ok(result)
}

fn reverse<'a>(
    f: &Frame<'a>,
    bank: &mut Bank<'a>,
    map: &Lookup,
    plan: &mut Schedule,
) -> io::Result<Cost> {
    let mut fields = f.inverse.map(|c| Access::new(c, bank, 2));
    let mut implicit = 0;
    if plan.price(false) > 0 {
        let mut first = 0;
        for j in 0..f.g as usize {
            let d = map.cols.degree(j);
            let id = plan.lookup(false, d);
            let end = first + u64::from(d);
            if id != 0 {
                let mut previous = None;
                for i in first..end {
                    let slot = if let Some(source) = fields.as_mut() {
                        source.at(i)?
                    } else {
                        implicit += 1;
                        i
                    };
                    check(
                        slot < f.n && previous.is_none_or(|p| p < slot),
                        "inverse slot or order",
                    )?;
                    previous = Some(slot);
                    plan.observe(false, id, map.rows.degree(slot as u32), d)?;
                }
            }
            first = end;
        }
        check(first == f.n, "column extent")?;
    }
    let mut result = fields.as_ref().map_or_else(Cost::default, |p| p.cost());
    result.entries += implicit;
    result.identity = implicit;
    check(result.entries == plan.price(false), "column budget")?;
    Ok(result)
}

fn nanos(start: Instant, timed: bool) -> u128 {
    if timed { start.elapsed().as_nanos() } else { 0 }
}

fn main() -> io::Result<()> {
    let args = env::args_os().collect::<Vec<_>>();
    check(
        args.len() == 4,
        "expected margin SEG trace|time direct|uniform|local|mixed|rank|page",
    )?;
    let timed = match args[2].to_str() {
        Some("time") => true,
        Some("trace") => false,
        _ => return Err(invalid("measurement")),
    };
    let arm = match args[3].to_str() {
        Some("direct") => Arm::Direct,
        Some("rank") => Arm::Rank,
        Some("page") => Arm::Page,
        Some("uniform") => Arm::Uniform,
        Some("local") => Arm::Local,
        Some("mixed") => Arm::Mixed,
        _ => return Err(invalid("arm")),
    };
    let mut policy = policy::Plans::open(io::stdin().lock())?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    writeln!(
        out,
        "frame\tn\trows\tcols\tanswer\tr_single\tc_single\tr_sq\tc_sq\tuniform\tlocal\tr_read\tc_read\timplicit\tduplicates\tforced_seen\tforced_base\tresidual\tdefects\tr_desc\tr_data\tc_desc\tc_data\tpages\tbytes\tselected\tselected_bytes\tmetadata\tmetadata_bytes\tshared\tcross\tbank_bytes\tuniform_bytes\tlocal_bytes\tmixed_bytes\trank_bytes\tpage_bytes\tpredicted_bytes\tpredicted_entries\tchoice\trow\tcol\tactive\tstart\tstop\tclasses\tcorners\trow_bytes\tcol_bytes\tcursor_bytes\tmargin_ns\tsetup_ns\trow_ns\tcol_ns\tfinish_ns"
    )?;
    let eof = std::fs::metadata(Path::new(&args[1]))?.len();
    seg::inspect(Path::new(&args[1]), |frames, total| {
        let mut edges = 0;
        for (i, f) in frames.iter().enumerate() {
            let start = Instant::now();
            let map = Lookup::build(f)?;
            let margin_ns = nanos(start, timed);
            let start = Instant::now();
            let rules = policy.frame(i, map.outgoing.vertices)?;
            let mut bank = Bank::new(f, eof);
            let mut plan = Schedule::build(&map, &rules, arm, f, &mut bank)?;
            let setup_ns = nanos(start, timed);
            let start = Instant::now();
            let a = forward(f, &mut bank, &map, &mut plan)?;
            let row_ns = nanos(start, timed);
            let start = Instant::now();
            let b = reverse(f, &mut bank, &map, &mut plan)?;
            let col_ns = nanos(start, timed);
            let start = Instant::now();
            let (answer, residual, defects) = plan.finish(f.n)?;
            let (r, c) = (&map.outgoing, &map.incoming);
            check(
                answer >= u128::from(r.squares.max(c.squares))
                    && answer <= u128::from(f.n) * u128::from(f.n),
                "answer bound",
            )?;
            let bill = plan.forecast.settle(&bank, a.entries + b.entries)?;
            let finish_ns = nanos(start, timed);
            write!(
                out,
                "{i}\t{}\t{}\t{}\t{answer}",
                f.n, r.vertices, c.vertices
            )?;
            write!(
                out,
                "\t{}\t{}\t{}\t{}\t{}\t{}",
                r.singles(),
                c.singles(),
                r.squares,
                c.squares,
                plan.uniform,
                plan.local
            )?;
            write!(
                out,
                "\t{}\t{}\t{}\t{}\t{}\t{}\t{residual}\t{defects}",
                a.entries,
                b.entries,
                b.identity,
                plan.duplicates,
                plan.forced_encounters,
                plan.forced_mass
            )?;
            for meter in [a, b] {
                write!(out, "\t{}\t{}", meter.descriptor_words, meter.payload_words)?;
            }
            for v in [
                bill.pages,
                bill.bytes,
                bill.selected,
                bill.selected_bytes,
                bill.metadata,
                bill.metadata_bytes,
                bill.shared,
                bill.cross,
                bill.charged as u64,
            ] {
                write!(out, "\t{v}")?;
            }
            for v in plan.forecast.fields() {
                write!(out, "\t{v}")?;
            }
            writeln!(
                out,
                "\t{}\t{}\t{}\t{margin_ns}\t{setup_ns}\t{row_ns}\t{col_ns}\t{finish_ns}",
                map.rows.bytes(),
                map.cols.bytes(),
                map.cursor_bytes
            )?;
            edges += f.n;
        }
        check(edges == total, "coverage")
    })?;
    policy.finish()?;
    out.flush()
}
