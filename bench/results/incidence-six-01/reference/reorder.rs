//! Independent physical-order oracle. Only one leading-key group is live.
#![forbid(unsafe_code)]

mod spill;
#[cfg(test)]
mod tests;

use std::io::{self, Read, Write};
use std::process::ExitCode;
use std::time::Instant;

type Pair = [u64; 2];
type Row = [u64; 3];
const MAX_PAIRS: usize = 1 << 25; // 512 MiB
const BLOCK: usize = 32_768 * size_of::<Row>();

fn invalid(why: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, why)
}

#[derive(Clone, Copy)]
enum Order {
    Spo,
    Osp,
}

impl Order {
    fn labels(self) -> (&'static str, &'static str) {
        match self {
            Self::Spo => ("SPO", "SOP"),
            Self::Osp => ("OSP", "OPS"),
        }
    }

    fn source(self, [a, b, c]: Row) -> Row {
        match self {
            Self::Spo => [a, b, c],
            Self::Osp => [b, c, a],
        }
    }

    fn target(self, [a, b, c]: Row) -> Row {
        match self {
            Self::Spo => [a, c, b],
            Self::Osp => [c, b, a],
        }
    }
}

#[derive(Default, PartialEq)]
struct Check {
    sum: u64,
    xor: u64,
}

impl Check {
    // Canonical SPO diagnostic shared with fullfeed. Exact order-specific
    // byte comparisons remain the responsibility of the downstream check.
    fn add(&mut self, [s, p, o]: Row) {
        let mut x = s.wrapping_mul(0x9e3779b97f4a7c15) ^ p.rotate_left(21) ^ o.rotate_left(42);
        x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
        x ^= x >> 31;
        self.sum = self.sum.wrapping_add(x);
        self.xor ^= x;
    }
}

#[derive(Default)]
struct Report {
    rows: u64,
    groups: u64,
    largest: u64,
    ordered: u64,
    peak: usize,
    spilled: u64,
    writes: u128,
    disk: u128,
    check: Check,
}

impl Report {
    fn json(&self, order: Order, elapsed: u128) -> String {
        let (source, target) = order.labels();
        format!(
            concat!(
                "{{\"ok\":true,\"version\":\"reorder-01\",\"source_order\":\"{}\",",
                "\"order\":\"{}\",\"rows\":{},\"bytes\":{},\"groups\":{},",
                "\"max_degree\":{},\"ordered_groups\":{},\"peak_buffer_bytes\":{},",
                "\"spilled_groups\":{},\"spill_bytes\":{},\"peak_spill_bytes\":{},",
                "\"checksum_rows\":{},\"sum64\":\"{:016x}\",\"xor64\":\"{:016x}\",",
                "\"elapsed_ns\":{}}}"
            ),
            source,
            target,
            self.rows,
            self.rows * 24,
            self.groups,
            self.largest,
            self.ordered,
            self.peak,
            self.spilled,
            self.writes,
            self.disk,
            self.rows,
            self.check.sum,
            self.check.xor,
            elapsed
        )
    }
}

struct Sink<W> {
    out: W,
    order: Order,
    previous: Row,
    count: u64,
    check: Check,
    data: Vec<u8>,
}

impl<W: Write> Sink<W> {
    fn put(&mut self, row: Row) -> io::Result<()> {
        if row <= self.previous || row.contains(&0) {
            return Err(invalid("non-increasing or zero target key"));
        }
        self.previous = row;
        self.check.add(self.order.target(row));
        self.count += 1;
        for id in row {
            self.data.extend_from_slice(&id.to_le_bytes());
        }
        if self.data.len() == BLOCK {
            self.out.write_all(&self.data)?;
            self.data.clear();
        }
        Ok(())
    }

    fn finish(mut self, stats: &Report) -> io::Result<()> {
        if self.count != stats.rows || self.check != stats.check {
            return Err(invalid("target count or canonical checksum mismatch"));
        }
        self.out.write_all(&self.data)?;
        self.out.flush()
    }
}

struct Group {
    pairs: Vec<Pair>,
    cap: usize,
    sorted_chunk: bool,
    sorted_group: bool,
    length: u64,
    runs: spill::Runs,
}

impl Group {
    fn new(cap: usize) -> Self {
        Self {
            pairs: Vec::new(),
            cap,
            sorted_chunk: true,
            sorted_group: true,
            length: 0,
            runs: spill::Runs::default(),
        }
    }

    fn sort_chunk(&mut self) {
        if !self.sorted_chunk {
            self.pairs.sort_unstable();
            self.sorted_chunk = true;
        }
    }

    #[cold]
    fn spill(&mut self, stats: &mut Report) -> io::Result<()> {
        self.sort_chunk();
        self.runs.push(&self.pairs, stats)?;
        self.pairs.clear();
        Ok(())
    }

    fn push(&mut self, pair: Pair, stats: &mut Report) -> io::Result<()> {
        let inversion = self.pairs.last().is_some_and(|prev| *prev > pair);
        self.sorted_group &= !inversion;
        if self.pairs.len() == self.cap {
            self.spill(stats)?;
        } else {
            self.sorted_chunk &= !inversion;
            if self.pairs.len() == self.pairs.capacity() {
                let target = (self.pairs.len().max(32) * 2).min(self.cap);
                self.pairs
                    .try_reserve_exact(target - self.pairs.len())
                    .map_err(io::Error::other)?;
                if self.pairs.capacity() > self.cap {
                    return Err(invalid("group buffer exceeds cap"));
                }
                stats.peak = stats.peak.max(self.pairs.capacity() * size_of::<Pair>());
            }
        }
        self.pairs.push(pair);
        self.length += 1;
        Ok(())
    }

    fn finish<W: Write>(
        &mut self,
        first: u64,
        dst: &mut Sink<W>,
        stats: &mut Report,
    ) -> io::Result<()> {
        let before = dst.count;
        let mut emit = |[b, c]: Pair| dst.put([first, b, c]);
        if self.runs.is_empty() {
            self.sort_chunk();
            for &pair in &self.pairs {
                emit(pair)?;
            }
            self.pairs.clear();
        } else {
            self.spill(stats)?;
            self.runs.drain(self.sorted_group, emit)?;
            stats.spilled += 1;
        }
        if dst.count - before != self.length {
            return Err(invalid("changed leading-key multiplicity"));
        }
        stats.groups += 1;
        stats.ordered += u64::from(self.sorted_group);
        stats.largest = stats.largest.max(self.length);
        self.length = 0;
        self.sorted_group = true;
        Ok(())
    }
}

fn reorder(
    mut input: impl Read,
    out: impl Write,
    order: Order,
    expected: u64,
    cap: usize,
) -> io::Result<Report> {
    if !(1..=MAX_PAIRS).contains(&cap) || expected > u64::MAX / 24 {
        return Err(invalid("unsupported size"));
    }
    let mut sink = Sink {
        out,
        order,
        previous: [0; 3],
        count: 0,
        check: Check::default(),
        data: Vec::with_capacity(BLOCK),
    };
    let mut stats = Report::default();
    let mut group = Group::new(cap);
    let mut previous = [0; 3];
    let mut data = vec![0; BLOCK];
    loop {
        let mut n = 0;
        while n < BLOCK {
            match input.read(&mut data[n..]) {
                Ok(0) => break,
                Ok(k) => n += k,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            }
        }
        if n % 24 != 0 {
            return Err(invalid("partial input triple"));
        }
        for bytes in data[..n].chunks_exact(24) {
            let row = std::array::from_fn(|i| {
                u64::from_le_bytes(bytes[i * 8..i * 8 + 8].try_into().unwrap())
            });
            if row <= previous || row.contains(&0) || stats.rows == expected {
                return Err(invalid("non-increasing, zero or excess source key"));
            }
            if previous[0] != 0 && row[0] != previous[0] {
                group.finish(previous[0], &mut sink, &mut stats)?;
            }
            group.push([row[2], row[1]], &mut stats)?;
            stats.rows += 1;
            stats.check.add(order.source(row));
            previous = row;
        }
        if n < BLOCK {
            break;
        }
    }
    if stats.rows != expected {
        return Err(invalid("too few input triples"));
    }
    if stats.rows > 0 {
        group.finish(previous[0], &mut sink, &mut stats)?;
    }
    sink.finish(&stats)?;
    Ok(stats)
}

fn run() -> io::Result<()> {
    let start = Instant::now();
    let mut args = std::env::args_os().skip(1);
    let usage = || invalid("usage: reorder SPO|OSP EXPECTED_N");
    let order = match args.next().as_deref().and_then(|s| s.to_str()) {
        Some("SPO") => Order::Spo,
        Some("OSP") => Order::Osp,
        _ => return Err(usage()),
    };
    let count = args.next().ok_or_else(usage)?;
    let n = count
        .to_str()
        .filter(|v| v.bytes().all(|b| b.is_ascii_digit()))
        .and_then(|v| v.parse().ok())
        .ok_or_else(usage)?;
    if args.next().is_some() {
        return Err(usage());
    }
    let result = reorder(io::stdin().lock(), io::stdout().lock(), order, n, MAX_PAIRS)?;
    writeln!(
        io::stderr().lock(),
        "{}",
        result.json(order, start.elapsed().as_nanos())
    )
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("reorder rejected stream: {e}");
            ExitCode::from(2)
        }
    }
}
