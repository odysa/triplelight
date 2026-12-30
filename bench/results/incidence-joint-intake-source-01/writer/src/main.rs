//! Strict known-cohort PSO pipe -> one TLCRS001 image.
//! Physical decisions are compiled in. Actual histogram values come only from the pipe.
#![forbid(unsafe_code)]
mod census;
mod counts;
mod labels;
mod profile;
mod publish;
mod residual;

use labels::{compact, expand};
use profile::Plan;
use std::io::{self, BufReader, BufWriter, Read, Seek, SeekFrom, Write};

const META: &str =
    "i\tp\tn\tg\tsource\taxes\thot\tmode\tb\tR\thist_max\tanchors\tresidual\tframe_max";
const MAX_BYTES: usize = 10_000_000_000;
const MAX_ROWS: usize = 1_300_000_000;
const MAX_FRAME: usize = 300_000_000;
const MAX_PREDICATES: usize = 100_000;
const PLAN: &str = include_str!("plan.tsv");

fn ensure(ok: bool, reason: &'static str) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::new(io::ErrorKind::InvalidData, reason))
    }
}
fn reserve<T>(n: usize) -> io::Result<Vec<T>> {
    let mut v = Vec::new();
    v.try_reserve_exact(n).map_err(io::Error::other)?;
    ensure(v.capacity() == n, "excess capacity")?;
    Ok(v)
}
fn fill<T: Clone>(n: usize, value: T) -> io::Result<Vec<T>> {
    let mut data = reserve(n)?;
    data.resize(n, value);
    Ok(data)
}
#[inline]
fn word(out: &mut impl Write, x: u64) -> io::Result<()> {
    out.write_all(&x.to_le_bytes())
}
fn bytes(bits: usize) -> usize {
    bits.div_ceil(64) * 8
}
fn width(x: usize) -> usize {
    (usize::BITS - x.leading_zeros()) as usize
}
fn ids(v: &[u32]) -> impl ExactSizeIterator<Item = u64> + Clone + '_ {
    v.iter().copied().map(expand)
}
fn column(
    values: impl ExactSizeIterator<Item = u64> + Clone,
    out: &mut impl Write,
    remaining: usize,
) -> io::Result<usize> {
    let plan = Plan::analyze(values.clone())?;
    ensure(plan.bytes() <= remaining, "Auto column exceeds axis budget")?;
    plan.write(values, out)?;
    Ok(plan.bytes())
}

#[derive(Clone, Copy)]
struct Spec {
    p: u64,
    n: usize,
    g: usize,
    axes: usize,
    hot: usize,
    mode: u8,
    b: usize,
    r: usize,
    q: usize,
    hist_max: usize,
    walk: usize,
    sample: usize,
    main: usize,
    tail: usize,
}
impl Spec {
    fn read(line: &str, i: usize) -> io::Result<Self> {
        let v = line.split('\t').collect::<Vec<_>>();
        ensure(v.len() == 14 && v[7].len() == 1, "invalid plan")?;
        let num = |k: usize| v[k].parse::<usize>().map_err(io::Error::other);
        let (p, n, g, axes, hot) = (num(1)? as u64, num(2)?, num(3)?, num(5)?, num(6)?);
        let (mode, b, r, hist_max) = (v[7].as_bytes()[0], num(8)?, num(9)?, num(10)?);
        compact(p, 1)?;
        ensure(
            num(0)? == i
                && (1..=MAX_FRAME).contains(&n)
                && (1..=n).contains(&g)
                && hot <= n
                && matches!(mode, b'F' | b'H' | b'I')
                && (g > 3 || mode != b'H')
                && (9..=19).contains(&b)
                && (64..=4096).contains(&r)
                && r.is_power_of_two()
                && (r == 64 || mode == b'I')
                && hist_max <= u32::MAX as usize / 8,
            "invalid plan geometry",
        )?;
        let q = n.div_ceil(1 << b);
        ensure(q <= 1024 && (q > 1 || b == 9), "invalid block count")?;
        let groups = (g - 1) / r;
        let walk = 8 * groups;
        let (sample, main, tail) = match mode {
            b'F' => (0, n * width(g - 1), 0),
            b'H' => (32 * (q - 1), 2 * n, (n - hot) * width(g - 4)),
            _ => ((b + 1) * groups * q, b * n, 0),
        };
        ensure(
            num(11)? == walk + bytes(sample)
                && num(12)? == bytes(main) + bytes(tail)
                && num(13)? == 192 + axes + hist_max + num(11)? + num(12)?
                && num(13)? <= 3 << 30,
            "column budgets",
        )?;
        Ok(Self {
            p,
            n,
            g,
            axes,
            hot,
            mode,
            b,
            r,
            q,
            hist_max,
            walk,
            sample,
            main,
            tail,
        })
    }
    // 32 MiB includes the bounded directory, I/O buffers and immutable plan.
    // Only a block-local sort is ever resident, never a predicate-wide inverse.
    fn workspace(self) -> usize {
        let (n, g) = (self.n, self.g);
        let subject = 8 * n + 32 * n.div_ceil(64);
        let axes = 8 * n + 4 * g + 32 * g.div_ceil(64);
        let setup = 4 * n + 20 * g;
        let local = if self.mode == b'I' {
            8 * (1usize << self.b).min(n) + 4 * (1 << 15)
        } else {
            0
        };
        let navigation = 4 * n + 16 * g + self.hist_max + bytes(self.sample) + local;
        (32 << 20) + subject.max(axes).max(setup).max(navigation)
    }
}

// Stream the three canonical axes before spending any space on navigation.
fn read_axes(
    joint: &mut census::Census<'_>,
    inp: &mut impl Read,
    s: Spec,
    out: &mut impl Write,
) -> io::Result<(Vec<u32>, Vec<u32>)> {
    let mut subjects = reserve::<u32>(s.n)?;
    let mut objects = reserve::<u32>(s.n)?;
    for j in 0..s.n {
        let mut raw = [[0u8; 8]; 3];
        inp.read_exact(raw.as_flattened_mut())?;
        let [p, a, b] = raw.map(u64::from_le_bytes);
        ensure(p == s.p, "wrong predicate or run boundary")?;
        let (subj, obj) = (compact(a, 2)?, compact(b, 3)?);
        ensure(
            j == 0 || (subjects[j - 1], objects[j - 1]) < (subj, obj),
            "expected strict PSO",
        )?;
        subjects.push(subj);
        objects.push(obj);
    }
    let mut size = column(ids(&subjects), out, s.axes)?;
    let runs = census::Rows::capture(&subjects)?;
    drop(subjects);
    let keys = labels::rank(&mut objects, s.g)?;
    ensure(keys.len() == s.g, "wrong distinct object count")?;
    let mut ends = fill(s.g, 0u32)?;
    for &x in &objects {
        ends[x as usize] += 1;
    }
    joint.record(s, runs, &objects, &ends)?;
    for x in 1..s.g {
        ends[x] += ends[x - 1];
    }
    ensure(ends[s.g - 1] as usize == s.n, "incomplete object counts")?;
    size += column(ends.iter().copied().map(u64::from), out, s.axes - size)?;
    size += column(ids(&keys), out, s.axes - size)?;
    ensure(size == s.axes, "different Auto axes")?;
    let g = s.g as u64;
    let unit = if g > 1 { 65 } else { 0 };
    for v in [g, 0, unit, g, 1, unit, 0, 0, 0] {
        word(out, v)?;
    }
    Ok((objects, ends))
}

fn emit(
    joint: &mut census::Census<'_>,
    inp: &mut impl Read,
    out: &mut (impl Write + Seek),
    s: Spec,
    at: usize,
    budget: usize,
) -> io::Result<(usize, usize)> {
    // Leave room for the descriptor. Its exact length fields and roster
    // are derived only after the input frame has been consumed.
    ensure(192 + s.axes <= budget, "short output quota")?;
    out.seek(SeekFrom::Start((at + 120) as u64))?;
    let (labels, ends) = read_axes(joint, inp, s, out)?;
    let nav = at + 192 + s.axes;
    ensure(out.stream_position()? == nav as u64, "axis extent")?;
    let mut counts = counts::Counts::new(s, ends)?;
    let hist = counts.bits();
    let main = nav + bytes(hist) + s.walk + bytes(s.sample);
    let end = main + bytes(s.main) + bytes(s.tail);
    ensure(end - at <= budget, "frame exceeds output quota")?;
    out.seek(SeekFrom::Start(at as u64))?;
    for value in [
        u64::from_le_bytes(*b"TLRECT02"),
        1,
        s.n as u64,
        s.p,
        s.n as u64,
        s.g as u64,
        u64::from_le_bytes(*b"COARSE01"),
        u64::from_le_bytes(*b"TLBLK001"),
        s.mode as u64,
        s.b as u64,
        s.r as u64,
    ] {
        word(out, value)?;
    }
    for x in counts.hot() {
        word(out, x as u64)?;
    }
    word(out, hist as u64)?;
    out.seek(SeekFrom::Start(main as u64))?;
    let samples = residual::write(s, labels, &mut counts, out)?;
    ensure(out.stream_position()? == end as u64, "residual extent")?;
    out.seek(SeekFrom::Start(nav as u64))?;
    counts.finish(s, out)?;
    for x in samples {
        word(out, x)?;
    }
    ensure(out.stream_position()? == main as u64, "navigation extent")?;
    out.seek(SeekFrom::Start(end as u64))?;
    Ok((end - at, hist))
}

fn build(
    input: &mut impl Read,
    out: &mut (impl Write + Seek),
    ledger: &mut impl Write,
    n: usize,
    cap: usize,
    reports: (&mut dyn Write, &mut dyn Write),
) -> io::Result<(usize, usize)> {
    ensure(
        usize::BITS == 64 && (1..=MAX_ROWS).contains(&n) && (32..=MAX_BYTES).contains(&cap),
        "limits",
    )?;
    let mut lines = PLAN.lines();
    ensure(lines.next() == Some(META), "unsupported plan")?;
    let count = lines.clone().count();
    let header = (count + 1) * 32;
    ensure(
        count > 0 && count <= MAX_PREDICATES && header <= cap,
        "plan size",
    )?;
    let mut joint = census::Census::new(reports.0, reports.1, count)?;
    let mut directory = reserve::<[u64; 4]>(count)?;
    let mut at = 0;
    let mut total = 0;
    for (i, line) in lines.enumerate() {
        let s = Spec::read(line, i)?;
        let charge = s.workspace();
        ensure(charge <= 2304 << 20, "writer workspace gate")?;
        ensure(
            directory.last().is_none_or(|last| last[0] < s.p) && total + s.n <= n,
            "predicate order or total",
        )?;
        census::preflight(s)?;
        let (size, bits) = emit(&mut joint, input, out, s, at, cap - header - at)?;
        directory.push([s.p, s.n as u64, at as u64, size as u64]);
        total += s.n;
        at += size;
        writeln!(
            ledger,
            "{i}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{bits}\t{}\t{}\t{}\t{}\t{size}\t{charge}",
            s.p,
            s.n,
            s.g,
            s.axes,
            s.mode as char,
            s.b,
            s.r,
            s.walk,
            bytes(s.sample),
            bytes(s.main),
            bytes(s.tail)
        )?;
    }
    ensure(
        n == total && input.read(&mut [0])? == 0,
        "wrong length or trailing input",
    )?;
    for entry in directory {
        for x in entry {
            word(out, x)?;
        }
    }
    for x in [
        u64::from_le_bytes(*b"TLCRS001"),
        count as u64,
        n as u64,
        at as u64,
    ] {
        word(out, x)?;
    }
    ledger.flush()?;
    ensure(
        out.stream_position()? == (at + header) as u64,
        "file extent",
    )?;
    Ok((at + header, count))
}

fn main() -> io::Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    let [_, rows, path, cap] = args.as_slice() else {
        return Err(io::Error::other("coarse ROWS FRESH CAP_BYTES"));
    };
    let n = rows.parse().map_err(io::Error::other)?;
    let limit = cap.parse().map_err(io::Error::other)?;
    let mut source = BufReader::with_capacity(1 << 20, io::stdin().lock());
    let mut ledger = BufWriter::new(io::stdout().lock());
    let (size, count) = publish::synced(path, 0, |out| {
        publish::synced(&format!("{path}.joint"), 1, |cells| {
            publish::synced(&format!("{path}.stats"), 2, |stats| {
                build(&mut source, out, &mut ledger, n, limit, (cells, stats))
            })
        })
    })?;
    eprintln!("{{\"rows\":{n},\"bytes\":{size},\"frames\":{count},\"slots\":0}}");
    Ok(())
}
