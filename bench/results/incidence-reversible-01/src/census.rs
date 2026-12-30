//! One admitted predicate at a time. The original Table::once performs
//! the source validation. Encoding and a fresh-file audit are separate.
use crate::{
    base::{
        Axes, Table,
        whole::{Frame, HELD},
    },
    radix::Matrix,
};
use std::{
    fs::File,
    io::{self, BufWriter, Write},
    path::Path,
};

const MIB: usize = 1 << 20;
const RESERVE: usize = 160 * MIB;
const MAX_ROWS: usize = 300_000_000;
const LEGACY: usize = 1 << 25;
fn ensure(ok: bool, msg: &'static str) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::other(msg))
    }
}
fn param(s: &str, min: usize, max: usize) -> io::Result<usize> {
    s.parse()
        .ok()
        .filter(|n| (min..=max).contains(n))
        .ok_or_else(|| io::Error::other("parameter out of range"))
}
pub(crate) fn run(args: &[String]) -> io::Result<()> {
    match args {
        [cmd, input, output, max, mem] if cmd == "encode" => encode(
            Path::new(input),
            Path::new(output),
            param(max, 0, MAX_ROWS)?,
            param(mem, 161, 7168)? * MIB,
        ),
        [cmd, input, order, mem]
            if cmd == "emit" && matches!(order.as_str(), "both" | "PSO" | "POS") =>
        {
            emit(Path::new(input), order, param(mem, 161, 7168)? * MIB)
        }
        _ => Err(io::Error::other(
            "census encode STOCK FRESH MAX_ROWS MiB | census emit HELD both|PSO|POS MiB",
        )),
    }
}
fn estimate(n: usize, g: usize, bytes: usize) -> usize {
    // Upper bound each level by an n-row two-bit split with wide cuts.
    // Both halves of the audit share the same reconstructed coordinates.
    let bits = crate::lanes::width(g.saturating_sub(3));
    let levels = 1 + bits.div_ceil(2);
    let wire = 16 + levels * (16 * n.div_ceil(64) + 16 * n.div_ceil(256));
    let events = 12 * n.div_ceil(64) + 64;
    let build = 10 * n + wire + 3 * events;
    let serialize = 2 * wire + 4 * events;
    let reconstruct = 8 * n + 4 * g;
    // Fixed Matrix and 16 Level descriptors, root labels and vector headers.
    RESERVE + bytes + 4096 + build.max(serialize).max(reconstruct)
}

fn record(out: &mut impl Write, values: &[u64]) -> io::Result<()> {
    for &x in values {
        out.write_all(&x.to_le_bytes())?;
    }
    Ok(())
}
fn encode(input: &Path, target: &Path, max: usize, limit: usize) -> io::Result<()> {
    let table = Table::open(input)?;
    ensure(table.len() > 0, "empty source")?;
    let mut buf = vec![0u8; MIB];
    let mut directory: Vec<[u64; 4]> = Vec::with_capacity(table.len());
    let mut out = BufWriter::with_capacity(MIB, File::create_new(target)?);
    let mut at = 0u64;
    println!(
        "i\tp\tn\tg\toriginal\taxes\tfwd\tinv\theader\troot\trank\tevents\ttail\thot\tactive\tdepth\tedge_levels\tmatrix_ram\twire\tdecision\toutput\tbound\tcharged\tlegacy"
    );
    for i in 0..table.len() {
        let p = table.predicate(i);
        let (n, bytes) = table.dimensions(i);
        ensure(RESERVE + bytes <= limit, "stock frame exceeds workspace")?;
        let r = table.once(i)?;
        let g = r.axes.groups();
        let axes = r.axes.bytes();
        let [fwd, inv] = r.columns_size();
        let bound = estimate(n, g, bytes);
        let mut chunks = [0usize; 5];
        let mut properties = [0usize; 5];
        let mut packet = Vec::new();
        let mut charged = RESERVE + bytes;
        let decision = if n > max {
            "row_cap"
        } else if bound > limit {
            "workspace"
        } else {
            charged = bound;
            let m = Matrix::build(&r, 2);
            chunks = m.stats();
            properties = [
                m.root_count(),
                m.enrolled(),
                m.depth(),
                m.edge_levels(),
                m.resident(),
            ];
            let wire = chunks.iter().sum::<usize>();
            ensure(
                RESERVE + bytes + m.resident() + wire <= bound,
                "bad capacity envelope",
            )?;
            match wire.cmp(&(fwd + inv)) {
                std::cmp::Ordering::Less => {
                    packet = m.encode();
                    ensure(packet.len() == wire, "wire size")?;
                    "adopt"
                }
                std::cmp::Ordering::Equal => "tie",
                std::cmp::Ordering::Greater => "loss",
            }
        };
        let output = table.splice(i, &r, &packet, &mut out, &mut buf)?;
        ensure(output <= bytes && output % 8 == 0, "byte regression")?;
        directory.push([p, n as u64, at, output as u64]);
        at += output as u64;
        let [head, root, rank, events, tail] = chunks;
        let [hot, active, depth, levels, ram] = properties;
        let wire = chunks.iter().sum::<usize>();
        let legacy = usize::from(n < LEGACY);
        println!(
            "{i}\t{p}\t{n}\t{g}\t{bytes}\t{axes}\t{fwd}\t{inv}\t{head}\t{root}\t{rank}\t{events}\t{tail}\t{hot}\t{active}\t{depth}\t{levels}\t{ram}\t{wire}\t{decision}\t{output}\t{bound}\t{charged}\t{legacy}"
        );
    }
    for e in &directory {
        record(&mut out, e)?;
    }
    record(&mut out, &[HELD, table.len() as u64, table.rows(), at])?;
    out.flush()?;
    out.get_ref().sync_all()?;
    let size = out.get_ref().metadata()?.len();
    ensure(
        size == at + 32 * (1 + table.len() as u64) && size <= table.bytes(),
        "final extent",
    )
}

#[inline(always)]
fn triple(out: &mut impl Write, p: u64, a: u64, b: u64) -> io::Result<()> {
    out.write_all([p.to_le_bytes(), a.to_le_bytes(), b.to_le_bytes()].as_flattened())
}
fn orders(
    out: &mut impl Write,
    order: &str,
    p: u64,
    a: &Axes,
    label: impl Fn(usize) -> usize,
    slot: impl Fn(usize) -> usize,
) -> io::Result<()> {
    let n = a.len();
    if order != "POS" {
        if order == "both" {
            record(out, &[p, n as u64, 0])?;
        }
        let mut prev = None;
        for x in 0..n {
            let row = (a.s(x), a.o(label(x)));
            ensure(prev.is_none_or(|v| v < row), "PSO disorder")?;
            triple(out, p, row.0, row.1)?;
            prev = Some(row);
        }
    }
    if order != "PSO" {
        if order == "both" {
            record(out, &[p, n as u64, 1])?;
        }
        let mut count = 0;
        for g in 0..a.groups() {
            let o = a.o(g);
            let mut prev = None;
            for j in a.offset(g)..a.offset(g + 1) {
                let s = a.s(slot(j));
                ensure(prev.is_none_or(|v| v < s), "POS disorder")?;
                triple(out, p, o, s)?;
                prev = Some(s);
                count += 1;
            }
        }
        ensure(count == n, "POS coverage")?;
    }
    Ok(())
}
fn emit(input: &Path, order: &str, limit: usize) -> io::Result<()> {
    let table = Table::alternate(input)?;
    ensure(table.len() > 0, "empty alternate")?;
    let mut out = BufWriter::with_capacity(MIB, io::stdout().lock());
    for i in 0..table.len() {
        let p = table.predicate(i);
        let (n, bytes) = table.dimensions(i);
        ensure(RESERVE + bytes <= limit, "read workspace exceeded")?;
        match table.read_frame(i)? {
            Frame::Stock(r) => orders(&mut out, order, p, &r.axes, |x| r.label(x), |j| r.slot(j))?,
            Frame::Radix(a, packet) => {
                let g = a.groups();
                ensure(
                    RESERVE + bytes + packet.len().max(8 * n + 4 * g) <= limit,
                    "decode workspace exceeded",
                )?;
                let m = Matrix::reload(&a, &packet);
                assert_eq!(m.stats().iter().sum::<usize>(), packet.len());
                drop(packet);
                let (labels, inverse) = m.verified_rows();
                drop(m);
                orders(
                    &mut out,
                    order,
                    p,
                    &a,
                    |x| labels[x] as usize,
                    |j| inverse[j] as usize,
                )?;
            }
        }
    }
    out.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn arithmetic_limits() {
        let n = 300_000_000usize;
        assert!(n <= u32::MAX as usize);
        assert!((n.div_ceil(64) << 3) < u32::MAX as usize);
        assert!(estimate(n, n, 3 << 30) > 7168 * MIB);
        assert!(estimate(252_406_041, 252_406_041, 3 << 30) < 7168 * MIB);
        assert!(estimate(LEGACY, LEGACY, LEGACY * 8) < 1024 * MIB);
    }
}
