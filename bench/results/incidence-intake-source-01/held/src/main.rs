//! Direct PSO -> TLHELD01 writer for the hdt-pso 29-bit tagged feed.
//! The surrounding supervisor authenticates the feed and pair of files.
#![forbid(unsafe_code)]
mod labels;
mod packet;
mod profile;
mod publish;
#[cfg(test)]
mod tests;
use labels::{compact, expand};
use packet::Packet;
use profile::Plan;
use std::io::{self, BufReader, BufWriter, Read, Write};

const MAX_ROWS: usize = 1_300_000_000;
const MAX_PREDICATES: usize = 100_000;
const MAX_FRAME: usize = 300_000_000;
const MAX_BYTES: usize = 10_000_000_000;

// Capacity bound for one writer, including exact reservations for both
// roles, object ranking, five Auto profiles, events and the largest cut.
// Every term is monotone in n,g,c. The compile-time gate covers all frames.
const fn workspace(n: usize, g: usize, c: usize) -> usize {
    let blocks = n.div_ceil(64);
    let domains = g.div_ceil(64);
    let common = 8 * c + 4 * n + 4 * g + 12 * blocks + 64 * domains;
    let choose = common + 96 * blocks;
    // Release the subject role before allocating a cold lane or fallback.
    let emit = common - 4 * c + 64 * blocks + 4 * n + 16 * n.div_ceil(256);
    let frame = if choose > emit { choose } else { emit };
    let growth = 12 * c;
    (16 << 20) + if frame > growth { frame } else { growth }
}
const _: () = assert!(workspace(MAX_FRAME, MAX_FRAME, MAX_FRAME) < 5632 << 20);

fn ensure(ok: bool, reason: &str) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::new(io::ErrorKind::InvalidData, reason))
    }
}

fn reserve<T>(n: usize) -> io::Result<Vec<T>> {
    let mut data = Vec::new();
    data.try_reserve_exact(n).map_err(io::Error::other)?;
    ensure(data.capacity() == n, "excess capacity")?;
    Ok(data)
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

#[derive(Default)]
struct Frame {
    s: Vec<u32>,
    o: Vec<u32>,
}

impl Frame {
    fn push(&mut self, s: u64, o: u64) -> io::Result<()> {
        let (s, o) = (compact(s, 2)?, compact(o, 3)?);
        let n = self.s.len();
        ensure(n < MAX_FRAME, "predicate too large")?;
        ensure(
            n == 0 || (self.s[n - 1], self.o[n - 1]) < (s, o),
            "expected strict PSO",
        )?;
        if n == self.s.capacity() {
            let size = (2 * n).clamp(64, MAX_FRAME);
            for v in [&mut self.s, &mut self.o] {
                v.try_reserve_exact(size - n).map_err(io::Error::other)?;
                ensure(v.capacity() == size, "excess role capacity")?;
            }
        }
        self.s.push(s);
        self.o.push(o);
        Ok(())
    }
}

fn ids(data: &[u32]) -> impl ExactSizeIterator<Item = u64> + '_ {
    data.iter().copied().map(expand)
}
fn nums(data: &[u32]) -> impl ExactSizeIterator<Item = u64> + '_ {
    data.iter().copied().map(u64::from)
}

struct Outcome {
    groups: usize,
    axes: usize,
    fwd: usize,
    inv: usize,
    wire: usize,
    bytes: usize,
    slots: usize,
}

impl Outcome {
    fn decision(&self) -> &'static str {
        use std::cmp::Ordering;
        match self.wire.cmp(&(self.fwd + self.inv)) {
            Ordering::Less => "adopt",
            Ordering::Equal => "tie",
            Ordering::Greater => "loss",
        }
    }
}

fn emit(p: u64, frame: Frame, budget: usize, out: &mut impl Write) -> io::Result<Outcome> {
    let Frame { s, mut o } = frame;
    let n = s.len();
    let keys = labels::rank(&mut o)?;
    let g = keys.len();
    let mut ends = fill(g, 0u32)?;
    for &v in &o {
        ends[v as usize] += 1;
    }
    for j in 1..g {
        let previous = ends[j - 1];
        ends[j] += previous;
    }

    let packet = Packet::plan(&s, &o, &ends)?;
    let subjects = Plan::analyze(ids(&s))?;
    let groups = Plan::analyze(ids(&keys))?;
    let directory = Plan::analyze(nums(&ends))?;
    let labels = Plan::analyze(nums(&o))?;
    let order = Plan::inverse(&o, &mut ends)?;
    let (fwd, inv, wire) = (labels.bytes(), order.bytes(), packet.bytes());
    let axes = subjects.bytes() + groups.bytes() + directory.bytes();
    let bytes = 128 + axes + wire.min(fwd + inv);
    let adopt = wire < fwd + inv;
    ensure(bytes <= budget && bytes <= 3 << 30, "frame extent")?;
    let mode = if adopt {
        ((wire as u64) << 8) | 0xa7
    } else {
        3
    };
    let mut body = Bounded { out, left: bytes };
    for x in [
        u64::from_le_bytes(*b"TLRECT02"),
        1,
        n as u64,
        p,
        n as u64,
        g as u64,
        mode,
    ] {
        word(&mut body, x)?;
    }
    subjects.write(ids(&s), &mut body)?;
    drop(subjects);
    drop(s);
    let slots = if !adopt && order.needs_slots() { n } else { 0 };
    if adopt {
        drop(labels);
        drop(order);
        packet.write(o, &mut body)?;
        directory.write(nums(&ends), &mut body)?;
    } else {
        drop(packet);
        labels.write(nums(&o), &mut body)?;
        directory.write(nums(&ends), &mut body)?;
        let mut positions = fill(slots, 0u32)?;
        if slots != 0 {
            profile::scatter(&o, &mut ends, |j, x| positions[j] = x as u32);
        }
        order.write(nums(&positions), &mut body)?;
    }
    groups.write(ids(&keys), &mut body)?;
    // The object side's label and end runs are canonical singletons.
    let count = g as u64;
    let unit = if g >= 2 { 65 } else { 0 };
    for x in [count, 0, unit, count, 1, unit, 0, 0, 0] {
        word(&mut body, x)?;
    }
    ensure(body.left == 0, "short frame")?;
    Ok(Outcome {
        groups: g,
        axes,
        fwd,
        inv,
        wire,
        bytes,
        slots,
    })
}

struct Bounded<'a, W> {
    out: &'a mut W,
    left: usize,
}
impl<W: Write> Write for Bounded<'_, W> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        ensure(buf.len() <= self.left, "frame overrun")?;
        let n = self.out.write(buf)?;
        self.left -= n;
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.out.flush()
    }
}

#[derive(Default)]
struct Summary {
    frames: usize,
    bytes: usize,
    slots: usize,
    adopted: usize,
}

fn build(
    input: &mut impl Read,
    out: &mut impl Write,
    ledger: &mut impl Write,
    n: usize,
    cap: usize,
) -> io::Result<Summary> {
    ensure(
        usize::BITS == 64 && (1..=MAX_ROWS).contains(&n) && (32..=MAX_BYTES).contains(&cap),
        "limits",
    )?;
    let mut directory = reserve(MAX_PREDICATES)?;
    let mut result = Summary::default();
    let mut total = 0usize;
    let mut source = (0..n).map(|_| {
        let mut triple = [[0u8; 8]; 3];
        input.read_exact(triple.as_flattened_mut())?;
        Ok::<_, io::Error>(triple.map(u64::from_le_bytes))
    });
    let mut pending = source.next().transpose()?;
    while let Some([p, s, o]) = pending.take() {
        compact(p, 1)?;
        let i = directory.len();
        ensure(i < MAX_PREDICATES, "predicate count")?;
        let mut frame = Frame::default();
        frame.push(s, o)?;
        for item in source.by_ref() {
            let [q, a, b] = item?;
            if q != p {
                ensure(q > p, "predicate order")?;
                pending = Some([q, a, b]);
                break;
            }
            frame.push(a, b)?;
        }
        let rows = frame.s.len();
        let capacity = frame.s.capacity();
        assert_eq!(capacity, frame.o.capacity());
        let used = result.bytes + 32 * (i + 2);
        ensure(used <= cap, "no directory space")?;
        let r = emit(p, frame, cap - used, out)?;
        writeln!(
            ledger,
            "{i}\t{rows}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            r.groups,
            r.axes,
            r.fwd,
            r.inv,
            r.wire,
            r.decision(),
            r.bytes,
            r.slots,
            workspace(rows, r.groups, capacity)
        )?;
        directory.push([p, rows as u64, result.bytes as u64, r.bytes as u64]);
        total += rows;
        result.bytes += r.bytes;
        result.slots += r.slots;
        result.adopted += usize::from(r.decision() == "adopt");
    }
    ensure(
        total == n && input.read(&mut [0])? == 0,
        "length or trailing data",
    )?;
    result.frames = directory.len();
    for row in directory {
        for x in row {
            word(out, x)?;
        }
    }
    for x in [
        u64::from_le_bytes(*b"TLHELD01"),
        result.frames as u64,
        n as u64,
        result.bytes as u64,
    ] {
        word(out, x)?;
    }
    result.bytes += 32 * (1 + result.frames);
    ledger.flush()?;
    Ok(result)
}

fn main() -> io::Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    let [_, count, target, cap] = args.as_slice() else {
        return Err(io::Error::other("held ROWS FRESH CAP_BYTES"));
    };
    let n = count.parse().map_err(io::Error::other)?;
    let cap = cap.parse().map_err(io::Error::other)?;
    let mut input = BufReader::with_capacity(1 << 20, io::stdin().lock());
    let mut ledger = BufWriter::new(io::stdout().lock());
    let r = publish::synced(target, |out| build(&mut input, out, &mut ledger, n, cap))?;
    eprintln!(
        "{{\"rows\":{n},\"bytes\":{},\"frames\":{},\"adopted\":{},\"slots\":{}}}",
        r.bytes, r.frames, r.adopted, r.slots
    );
    Ok(())
}
