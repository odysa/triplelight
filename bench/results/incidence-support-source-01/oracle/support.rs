#![forbid(unsafe_code)]
//! Distinct role supports over one trusted TLSEG001 image.
//! One heap element per predicate, independent of allocator layout or ID range.
mod seg;

use seg::{Column, Cursor, Frame};
use std::{
    cmp::Reverse,
    collections::{BinaryHeap, binary_heap::PeekMut},
    env,
    io::{self, BufWriter, Write},
    path::Path,
};

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}
fn check(ok: bool, reason: &'static str) -> io::Result<()> {
    if ok { Ok(()) } else { Err(invalid(reason)) }
}

#[derive(Clone, Copy)]
enum Mode {
    S,
    O,
    Dual,
}
impl Mode {
    fn subjects(self) -> bool {
        !matches!(self, Self::O)
    }
    fn objects(self) -> bool {
        !matches!(self, Self::S)
    }
    fn name(self) -> &'static str {
        match self {
            Self::S => "s",
            Self::O => "o",
            Self::Dual => "dual",
        }
    }
    fn record_bytes(self) -> usize {
        if matches!(self, Self::Dual) { 24 } else { 16 }
    }
}

// S runs encode multiplicity by repetition. O has one distinct ID
// per positive difference on the independent E axis.
struct Chain<'a> {
    keys: Cursor<'a>,
    ends: Option<Cursor<'a>>,
    next: Option<u64>,
    remaining: u64,
    mass: u64,
    limit: u64,
}

impl<'a> Chain<'a> {
    fn start(column: Column<'a>, ends: Option<Column<'a>>, keys: u64, n: u64) -> io::Result<Self> {
        let mut column = column.cursor();
        let first = column.value()?;
        Ok(Self {
            keys: column,
            ends: ends.map(Column::cursor),
            next: Some(first),
            remaining: keys - 1,
            mass: 0,
            limit: n,
        })
    }
    fn heap(&self) -> usize {
        self.keys.heap() + self.ends.as_ref().map_or(0, Cursor::heap)
    }
    #[inline]
    fn take(&mut self, key: u64) -> io::Result<u32> {
        if self.next != Some(key) {
            return Ok(0);
        }
        let mut count = 1;
        self.next = None;
        while self.remaining != 0 {
            let value = self.keys.value()?;
            self.remaining -= 1;
            if value == key && self.ends.is_none() {
                count += 1;
            } else {
                check(value > key, "non-increasing role keys")?;
                self.next = Some(value);
                break;
            }
        }
        if let Some(ends) = &mut self.ends {
            let stop = ends.value()?;
            check(self.mass < stop && stop <= self.limit, "invalid E extent")?;
            count = stop - self.mass;
        }
        self.mass += count;
        // Frame rows are capped at 300 million.
        Ok(count as u32)
    }
    fn finish(self) -> io::Result<()> {
        check(
            self.next.is_none() && self.remaining == 0 && self.mass == self.limit,
            "incomplete role",
        )?;
        self.keys.close()?;
        if let Some(ends) = self.ends {
            ends.close()?
        }
        Ok(())
    }
}

struct Predicate<'a> {
    id: u64,
    subjects: Option<Chain<'a>>,
    objects: Option<Chain<'a>>,
}
impl<'a> Predicate<'a> {
    fn start(frame: Frame<'a>, mode: Mode) -> io::Result<Self> {
        let subjects = if mode.subjects() {
            Some(Chain::start(frame.subjects, None, frame.n, frame.n)?)
        } else {
            None
        };
        let objects = if mode.objects() {
            Some(Chain::start(
                frame.objects,
                Some(frame.ends),
                frame.g,
                frame.n,
            )?)
        } else {
            None
        };
        Ok(Self {
            id: frame.predicate,
            subjects,
            objects,
        })
    }
    fn heap(&self) -> usize {
        self.subjects.as_ref().map_or(0, Chain::heap) + self.objects.as_ref().map_or(0, Chain::heap)
    }
    #[inline]
    fn minimum(&self) -> Option<u64> {
        match (
            self.subjects.as_ref().and_then(|c| c.next),
            self.objects.as_ref().and_then(|c| c.next),
        ) {
            (Some(x), Some(y)) => Some(x.min(y)),
            (x, None) | (None, x) => x,
        }
    }
    #[inline]
    fn advance(&mut self, key: u64) -> io::Result<(u32, u32)> {
        let mut d = 0;
        let mut e = 0;
        if let Some(c) = &mut self.subjects {
            d = c.take(key)?
        }
        if let Some(c) = &mut self.objects {
            e = c.take(key)?
        }
        check(d > 0 || e > 0, "empty record")?;
        Ok((d, e))
    }
    fn finish(self) -> io::Result<()> {
        if let Some(c) = self.subjects {
            c.finish()?
        }
        if let Some(c) = self.objects {
            c.finish()?
        }
        Ok(())
    }
}

#[derive(Default)]
struct Role {
    previous: Option<u64>,
    current_pairs: u64,
    current_mass: u64,
    keys: u64,
    pairs: u64,
    triples: u64,
    shared: u64,
    max_fanout: u64,
}
impl Role {
    fn seal(&mut self) {
        if self.current_pairs > 1 {
            self.shared += self.current_mass
        }
        self.max_fanout = self.max_fanout.max(self.current_pairs);
        self.current_pairs = 0;
        self.current_mass = 0;
    }
    fn add(&mut self, key: u64, degree: u32) {
        if degree == 0 {
            return;
        }
        if self.previous != Some(key) {
            self.seal();
            self.previous = Some(key);
            self.keys += 1;
        }
        self.pairs += 1;
        self.current_pairs += 1;
        self.current_mass += u64::from(degree);
        self.triples += u64::from(degree);
    }
    fn emit(&self, side: &str, n: usize, out: &mut impl Write) -> io::Result<()> {
        writeln!(
            out,
            "role\t{side}\t{n}\t{}\t{}\t{}\t{}\t{}",
            self.triples, self.keys, self.pairs, self.shared, self.max_fanout
        )
    }
}

#[derive(Default)]
struct Summary {
    s: Role,
    o: Role,
    records: u64,
    predicates: usize,
    heap: usize,
}

impl Summary {
    fn emit(self, mode: Mode) -> io::Result<()> {
        let mut output = io::stderr().lock();
        let n = self.predicates;
        if mode.subjects() {
            self.s.emit("s", n, &mut output)?
        }
        if mode.objects() {
            self.o.emit("o", n, &mut output)?
        }
        writeln!(
            output,
            "wire\t{}\t{}\t{}",
            mode.name(),
            self.records,
            self.records * mode.record_bytes() as u64
        )?;
        writeln!(
            output,
            "heap\t{n}\t{n}\t{}\t{}\t{}\t{}",
            self.heap, self.s.triples, self.o.pairs, self.o.pairs
        )?;
        output.flush()
    }
}

fn run(frames: Vec<Frame<'_>>, total: u64, mode: Mode) -> io::Result<Summary> {
    let n = frames.len();
    let mut writer = BufWriter::with_capacity(256 << 10, io::stdout().lock());
    let mut summary = Summary {
        predicates: n,
        ..Summary::default()
    };
    let mut streams = Vec::new();
    streams.try_reserve_exact(n).map_err(io::Error::other)?;
    let mut heap = BinaryHeap::new();
    heap.try_reserve_exact(n).map_err(io::Error::other)?;
    // Conservative overlap includes the header vector until every leaf
    // and the last heap entry have been initialized.
    summary.heap = frames.capacity() * size_of::<Frame<'_>>()
        + streams.capacity() * size_of::<Predicate<'_>>()
        + heap.capacity() * size_of::<Reverse<(u64, usize)>>()
        + writer.capacity();
    for frame in frames {
        let leaf = Predicate::start(frame, mode)?;
        summary.heap += leaf.heap();
        let k = leaf.minimum().ok_or_else(|| invalid("empty predicate"))?;
        heap.push(Reverse((k, streams.len())));
        streams.push(leaf);
    }

    // The directory is strictly increasing in predicate ID, so the
    // directory ordinal is an exact secondary sort key. The two roles
    // are merged inside each leaf before competing in the binary heap.
    let mut previous = None;
    let mut bytes = [0u8; 24];
    while let Some(mut root) = heap.peek_mut() {
        let Reverse((key, i)) = *root;
        let leaf = &mut streams[i];
        let pair = (key, leaf.id);
        check(
            previous.is_none_or(|past| past < pair),
            "unordered pair output",
        )?;
        previous = Some(pair);
        let (d, e) = leaf.advance(key)?;
        summary.s.add(key, d);
        summary.o.add(key, e);
        bytes[..8].copy_from_slice(&key.to_le_bytes());
        bytes[8..16].copy_from_slice(&leaf.id.to_le_bytes());
        if matches!(mode, Mode::Dual) {
            bytes[16..20].copy_from_slice(&d.to_le_bytes());
            bytes[20..].copy_from_slice(&e.to_le_bytes());
        }
        writer.write_all(&bytes[..mode.record_bytes()])?;
        summary.records += 1;
        if let Some(next) = leaf.minimum() {
            *root = Reverse((next, i));
        } else {
            PeekMut::pop(root);
        }
    }
    for source in streams {
        source.finish()?
    }
    summary.s.seal();
    summary.o.seal();
    check(
        summary.s.triples == if mode.subjects() { total } else { 0 },
        "subject totals",
    )?;
    check(
        summary.o.triples == if mode.objects() { total } else { 0 },
        "object totals",
    )?;
    writer.flush()?;
    Ok(summary)
}

fn execute() -> io::Result<()> {
    let mut args = env::args_os().skip(1);
    let image = args
        .next()
        .ok_or_else(|| invalid("usage: support IMAGE s|o|dual"))?;
    let mode = match args.next().and_then(|s| s.into_string().ok()).as_deref() {
        Some("s") => Mode::S,
        Some("o") => Mode::O,
        Some("dual") => Mode::Dual,
        _ => return Err(invalid("expected s, o, or dual")),
    };
    check(args.next().is_none(), "trailing arguments")?;
    let report = seg::inspect(Path::new(&image), |frames, n| run(frames, n, mode))?;
    report.emit(mode)
}

fn main() {
    if let Err(err) = execute() {
        eprintln!("Error: {:?}", err.to_string());
        std::process::exit(1);
    }
}
