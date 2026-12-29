//! Two-atom joins over the native ordered PSO and POS indexes.
//! The only persistent view is a sorted prefix sum over nonempty products.
use super::{Index, Order, POS, PSO, Work, invalid, parse};
use serde_json::json;
use std::{
    cmp::Ordering,
    fs::File,
    hint::black_box,
    io::{self, BufWriter, Write},
    time::Instant,
};

#[derive(Clone, Copy, Eq, PartialEq)]
struct Role {
    order: Order,
    pred: u64,
}

fn roles(shape: &str, [p, q]: [u64; 2]) -> io::Result<[Role; 2]> {
    let [l, r] = match shape {
        "out_star" => [PSO, PSO],
        "in_star" => [POS, POS],
        "path" => [POS, PSO],
        _ => return Err(invalid("unknown pair shape")),
    };
    Ok([Role { order: l, pred: p }, Role { order: r, pred: q }])
}

#[derive(Clone, Copy)]
struct Group {
    key: u64,
    degree: u32,
}

impl Role {
    // Consume whole groups. When the window fills, stop on the first
    // row of the next center and remember that center, including MAX.
    fn groups<T: Index>(
        self,
        index: &T,
        lo: u64,
        work: &mut Work,
        mut push: impl FnMut(Group) -> bool,
    ) -> Option<u64> {
        let mut next = None;
        let mut group = Group { key: lo, degree: 0 };
        index.visit(self.order, &[self.pred], lo, None, work, &mut |row| {
            let key = row[self.order[1]];
            if key != group.key {
                if group.degree != 0 && !push(group) {
                    next = Some(key);
                    return false;
                }
                group = Group { key, degree: 0 };
            }
            group.degree += 1;
            true
        });
        if next.is_none() && group.degree != 0 {
            push(group);
        }
        next
    }
}

const WINDOW: usize = if cfg!(test) { 2 } else { 8192 };

struct Cursor {
    role: Role,
    next: Option<u64>,
    groups: Vec<Group>,
    at: usize,
}

impl Cursor {
    fn new(role: Role, count: u64) -> Self {
        Self {
            role,
            next: Some(0),
            at: 0,
            groups: Vec::with_capacity(WINDOW.min(count as usize)),
        }
    }
    fn peek<T: Index>(&mut self, index: &T, floor: u64, w: &mut Work) -> Option<Group> {
        if self.at == self.groups.len() {
            let lo = self.next?.max(floor);
            self.groups.clear();
            self.at = 0;
            self.next = self.role.groups(index, lo, w, |g| {
                self.groups.push(g);
                self.groups.len() < WINDOW
            });
        }
        self.groups.get(self.at).copied()
    }
    fn advance(&mut self, target: u64, jump: bool) {
        self.at += 1;
        let tail = &self.groups[self.at..];
        if jump && tail.first().is_some_and(|g| g.key < target) {
            self.at += tail.partition_point(|g| g.key < target);
        }
    }
}

#[derive(Clone, Copy)]
struct Block {
    center: u64,
    degree: [u32; 2],
    end: u64,
}

impl Block {
    fn start(self) -> u64 {
        self.end - u64::from(self.degree[0]) * u64::from(self.degree[1])
    }
    fn words(self) -> usize {
        4 + self.degree[0] as usize + self.degree[1] as usize
    }
}

#[derive(Default)]
struct Stats {
    answer: u64,
    largest: u64,
    centers: u64,
    covered: u64,
    steps: u64,
    probes: u64,
    scratch: usize,
    work: Work,
}

#[derive(Default)]
struct Answer {
    stats: Stats,
    blocks: Vec<Block>,
}

impl Answer {
    fn add<const KEEP: bool>(&mut self, center: u64, degree: [u32; 2]) {
        // Each input role was checked to have at most u32::MAX triples.
        // The sum over centers is at most the product of the two role sizes.
        let [x, y] = degree.map(u64::from);
        let n = x * y;
        let s = &mut self.stats;
        s.centers += 1;
        s.covered += x + y;
        s.answer += n;
        s.largest = s.largest.max(n);
        if KEEP {
            self.blocks.push(Block {
                center,
                degree,
                end: s.answer,
            });
        }
    }
}

// KEEP=false specializes to a scalar aggregate. It allocates no blocks.
fn aggregate<T: Index, const KEEP: bool>(
    index: &T,
    roles: [Role; 2],
    mode: &str,
) -> io::Result<Answer> {
    let mut out = Answer::default();
    let mut work = Work::default();
    let sizes = roles.map(|r| index.count(r.order, &[r.pred], &mut work));
    if sizes.iter().any(|&n| n > u32::MAX as u64) {
        return Err(invalid("more than u32::MAX triples in an input role"));
    }
    if sizes.contains(&0) {
        out.stats.work = work;
        return Ok(out);
    }
    if roles[0] == roles[1] {
        roles[0].groups(index, 0, &mut work, |g| {
            out.stats.steps += 1;
            out.add::<KEEP>(g.key, [g.degree; 2]);
            true
        });
    } else if mode == "probe" {
        // One range count per distinct center on the smaller side.
        let i = usize::from(sizes[1] < sizes[0]);
        let other = roles[1 - i];
        let mut inner = Work::default();
        roles[i].groups(index, 0, &mut work, |g| {
            out.stats.steps += 1;
            out.stats.probes += 1;
            let n = index.count(other.order, &[other.pred, g.key], &mut inner);
            if n != 0 {
                let mut degree = [g.degree; 2];
                degree[1 - i] = n as u32;
                out.add::<KEEP>(g.key, degree);
            }
            true
        });
        work.decoded += inner.decoded;
    } else {
        let jump = mode != "scan";
        let mut a = Cursor::new(roles[0], sizes[0]);
        let mut b = Cursor::new(roles[1], sizes[1]);
        out.stats.scratch = (a.groups.capacity() + b.groups.capacity()) * size_of::<Group>();
        let (mut lo_a, mut lo_b) = (0, 0);
        while let Some(x) = a.peek(index, lo_a, &mut work) {
            let Some(y) = b.peek(index, lo_b, &mut work) else {
                break;
            };
            out.stats.steps += 1;
            match x.key.cmp(&y.key) {
                Ordering::Less => {
                    a.advance(y.key, jump);
                    if jump {
                        lo_a = y.key;
                    }
                }
                Ordering::Greater => {
                    b.advance(x.key, jump);
                    if jump {
                        lo_b = x.key;
                    }
                }
                Ordering::Equal => {
                    out.add::<KEEP>(x.key, [x.degree, y.degree]);
                    a.at += 1;
                    b.at += 1;
                }
            }
        }
    }
    out.stats.work = work;
    Ok(out)
}

// One ordered scan visits the relevant prefix of the last group and all
// earlier requested groups. The center sequence can omit unmatched keys.
fn leaves<T: Index>(
    index: &T,
    role: Role,
    side: usize,
    blocks: &[Block],
    final_take: u32,
    work: &mut Work,
    mut take: impl FnMut(Block, u32, u64) -> io::Result<()>,
) -> io::Result<()> {
    let mut pos = 0;
    let mut rank = 0;
    let mut result = Ok(());
    index.visit(
        role.order,
        &[role.pred],
        blocks[0].center,
        None,
        work,
        &mut |row| {
            let b = blocks[pos];
            match row[role.order[1]].cmp(&b.center) {
                Ordering::Less => return true,
                Ordering::Greater => return false,
                Ordering::Equal => (),
            }
            result = take(b, rank, row[role.order[2]]);
            if result.is_err() {
                return false;
            }
            rank += 1;
            let goal = if pos + 1 == blocks.len() {
                final_take
            } else {
                b.degree[side]
            };
            if rank == goal {
                rank = 0;
                pos += 1;
            }
            pos < blocks.len()
        },
    );
    result?;
    if pos != blocks.len() {
        return Err(invalid("truncated factor scan"));
    }
    Ok(())
}

const CERT_WORDS: usize = if cfg!(test) { 10 } else { 65_536 };

fn header(b: Block) -> [u64; 4] {
    [b.center, b.degree[0] as u64, b.degree[1] as u64, 0]
}

fn certificate<T: Index>(
    index: &T,
    roles: [Role; 2],
    mut blocks: &[Block],
    out: &mut impl Write,
    work: &mut Work,
) -> io::Result<usize> {
    let mut buffer = Vec::<u64>::new();
    while let Some(&b) = blocks.first() {
        if b.words() > CERT_WORDS {
            // Very large hubs bypass the buffer rather than increasing its bound.
            for v in header(b) {
                out.write_all(&v.to_le_bytes())?;
            }
            for (side, role) in roles.into_iter().enumerate() {
                leaves(
                    index,
                    role,
                    side,
                    &blocks[..1],
                    b.degree[side],
                    work,
                    |_, _, value| out.write_all(&value.to_le_bytes()),
                )?;
            }
            blocks = &blocks[1..];
            continue;
        }
        let (mut n, mut words) = (0, 0);
        while n < blocks.len() && words + blocks[n].words() <= CERT_WORDS {
            words += blocks[n].words();
            n += 1;
        }
        let (batch, rest) = blocks.split_at(n);
        buffer.clear();
        buffer.reserve_exact(words);
        buffer.resize(words, 0);
        let mut at = 0;
        for &b in batch {
            buffer[at..at + 4].copy_from_slice(&header(b));
            at += b.words();
        }
        for (side, role) in roles.into_iter().enumerate() {
            let mut start = 0;
            leaves(
                index,
                role,
                side,
                batch,
                batch[n - 1].degree[side],
                work,
                |b, rank, value| {
                    let skip = if side == 0 { 0 } else { b.degree[0] as usize };
                    buffer[start + 4 + skip + rank as usize] = value;
                    if rank + 1 == b.degree[side] {
                        start += b.words();
                    }
                    Ok(())
                },
            )?;
        }
        for v in &buffer {
            out.write_all(&v.to_le_bytes())?;
        }
        blocks = rest;
    }
    Ok(buffer.capacity() * size_of::<u64>())
}

fn field(bytes: &mut [u8], row: u64, column: usize, value: u64) {
    let pos = row as usize * 24 + column * 8;
    bytes[pos..pos + 8].copy_from_slice(&value.to_le_bytes());
}

fn page<T: Index>(
    index: &T,
    roles: [Role; 2],
    answer: &Answer,
    offset: u64,
    limit: u64,
    bytes: &mut Vec<u8>,
    work: &mut Work,
) -> io::Result<u64> {
    if limit > 65536 {
        return Err(invalid("page limit"));
    }
    let high = answer.stats.answer.min(offset.saturating_add(limit));
    let n = high.saturating_sub(offset);
    bytes.clear();
    if n == 0 {
        return Ok(0);
    }
    bytes.resize(n as usize * 24, 0);
    let first = answer.blocks.partition_point(|b| b.end <= offset);
    let last = answer.blocks.partition_point(|b| b.end < high);
    let batch = &answer.blocks[first..=last];
    let tail = answer.blocks[last];
    let width = u64::from(tail.degree[1]);
    let lo = offset.saturating_sub(tail.start());
    let hi = high - tail.start();
    let needs = [hi.div_ceil(width), width.min(lo % width + (hi - lo))];

    // No Cartesian prefix is materialized. Each left leaf fills a clipped
    // quotient interval. Each right leaf fills a residue class in that interval.
    for (side, role) in roles.into_iter().enumerate() {
        leaves(
            index,
            role,
            side,
            batch,
            needs[side] as u32,
            work,
            |b, i, value| {
                let width = u64::from(b.degree[1]);
                let begin = offset.max(b.start());
                let end = high.min(b.end);
                let leaf = u64::from(i);
                if side == 0 {
                    let base = b.start() + leaf * width;
                    for at in begin.max(base)..end.min(base + width) {
                        field(bytes, at - offset, 0, value);
                        field(bytes, at - offset, 1, b.center);
                    }
                } else {
                    let rem = (begin - b.start()) % width;
                    let delta = if leaf >= rem {
                        leaf - rem
                    } else {
                        leaf + width - rem
                    };
                    let mut at = begin + delta;
                    while at < end {
                        field(bytes, at - offset, 2, value);
                        at += width;
                    }
                }
                Ok(())
            },
        )?;
    }
    Ok(n)
}

fn timed<T: Index>(index: &T, roles: [Role; 2], mode: &str, trial: u64) -> io::Result<Answer> {
    let t = Instant::now();
    let own = mode == "view";
    let answer = if own {
        aggregate::<T, true>(index, roles, mode)?
    } else {
        aggregate::<T, false>(index, roles, mode)?
    };
    let s = black_box(&answer.stats);
    let used = std::mem::size_of_val(answer.blocks.as_slice());
    let allocated = if own {
        size_of::<Answer>() + answer.blocks.capacity() * size_of::<Block>()
    } else {
        0
    };
    let ns = t.elapsed().as_nanos();
    println!(
        "{}",
        json!({"stage":"pair","strategy":mode,"trial":trial,"answer":s.answer,
        "centers":s.centers,"steps":s.steps,"covered":s.covered,"largest":s.largest,
        "used":used,"allocated":allocated,"scratch":s.scratch,"probes":s.probes,
        "batch_rows":s.work.decoded,"total_ns":ns})
    );
    Ok(answer)
}

pub(super) fn run<T: Index>(
    index: &T,
    shape: &str,
    predicates: [u64; 2],
    args: &[String],
) -> io::Result<()> {
    let roles = roles(shape, predicates)?;
    match args {
        [mode, calls] if matches!(mode.as_str(), "scan" | "jump" | "probe" | "view") => {
            let n = parse(calls)?;
            if !(1..=128).contains(&n) {
                return Err(invalid("bad calls"));
            }
            for i in 0..n {
                timed(index, roles, mode, i)?;
                io::stdout().flush()?;
            }
        }
        [mode, file] if mode == "cert" => {
            let answer = timed(index, roles, "view", 0)?;
            let mut out = BufWriter::with_capacity(1 << 20, File::create_new(file)?);
            let mut work = Work::default();
            let t = Instant::now();
            let scratch = certificate(index, roles, &answer.blocks, &mut out, &mut work)?;
            out.flush()?;
            let ns = t.elapsed().as_nanos();
            println!(
                "{}",
                json!({"stage":"cert","scratch":scratch,"batch_rows":work.decoded,"ns":ns})
            );
        }
        [mode, folder, width, offsets @ ..] if mode == "pages" && !offsets.is_empty() => {
            let n = parse(width)?;
            if n > 65536 {
                return Err(invalid("page limit"));
            }
            let answer = timed(index, roles, "view", 0)?;
            for (i, s) in offsets.iter().enumerate() {
                let offset = parse(s)?;
                let mut buf = Vec::with_capacity(n as usize * 24);
                let mut work = Work::default();
                let t = Instant::now();
                let rows = page(index, roles, &answer, offset, n, &mut buf, &mut work)?;
                let ns = t.elapsed().as_nanos();
                let mut file = File::create_new(format!("{folder}/{i}.le"))?;
                file.write_all(&buf)?;
                file.flush()?;
                println!(
                    "{}",
                    json!({"stage":"page","index":i,"offset":offset,"limit":n,
                    "rows":rows,"scratch":0,"batch_rows":work.decoded,"ns":ns})
                );
            }
        }
        _ => {
            return Err(invalid(
                "expected scan|jump|probe|view CALLS, cert FILE, or pages DIR LIMIT OFFSETS...",
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
pub(super) fn check<T: Index>(index: &T, rows: &[super::Triple]) {
    use std::collections::BTreeMap;
    let m = u64::MAX;
    for shape in ["out_star", "in_star", "path"] {
        for p in [
            [0, 0],
            [1, 1],
            [1, 2],
            [2, 1],
            [2, 3],
            [3, 1],
            [1, 3],
            [0, m],
            [m, m],
            [m, 1],
            [9, 3],
        ] {
            let roles = roles(shape, p).unwrap();
            let mut groups = BTreeMap::<u64, [Vec<u64>; 2]>::new();
            for &[s, pred, o] in rows {
                for (i, r) in roles.iter().enumerate() {
                    if pred != r.pred {
                        continue;
                    }
                    let incoming = match shape {
                        "out_star" => false,
                        "in_star" => true,
                        "path" => i == 0,
                        _ => unreachable!(),
                    };
                    let (c, leaf) = if incoming { (o, s) } else { (s, o) };
                    groups.entry(c).or_default()[i].push(leaf);
                }
            }
            let mut cert = Vec::new();
            let mut flat = Vec::new();
            let mut centers = 0;
            for (c, [mut a, mut b]) in groups {
                a.sort_unstable();
                b.sort_unstable();
                if a.is_empty() || b.is_empty() {
                    continue;
                }
                centers += 1;
                for n in [c, a.len() as u64, b.len() as u64, 0]
                    .iter()
                    .chain(&a)
                    .chain(&b)
                {
                    cert.extend_from_slice(&n.to_le_bytes());
                }
                for &l in &a {
                    for &r in &b {
                        for n in [l, c, r] {
                            flat.extend_from_slice(&n.to_le_bytes());
                        }
                    }
                }
            }
            let count = (flat.len() / 24) as u64;
            let v = aggregate::<T, true>(index, roles, "view").unwrap();
            assert_eq!(v.stats.answer, count);
            assert_eq!(v.stats.centers, centers);
            for mode in ["scan", "jump", "probe"] {
                let z = aggregate::<T, false>(index, roles, mode).unwrap();
                assert_eq!(z.stats.answer, count);
                assert_eq!(z.stats.covered, v.stats.covered);
                assert_eq!(z.stats.largest, v.stats.largest);
                assert!(z.blocks.is_empty());
            }
            let mut got = Vec::new();
            let mut work = Work::default();
            let space = certificate(index, roles, &v.blocks, &mut got, &mut work).unwrap();
            assert_eq!(got, cert);
            assert!(space <= CERT_WORDS * 8);
            assert!(page(index, roles, &v, 0, 65537, &mut got, &mut work).is_err());
            for offset in (0..=count + 1).chain([u64::MAX]) {
                for limit in [0, 1, 2, 3, 7, 65536] {
                    let emitted =
                        page(index, roles, &v, offset, limit, &mut got, &mut work).unwrap();
                    let lo = offset.min(count);
                    let hi = offset.saturating_add(limit).min(count);
                    assert_eq!(emitted, hi - lo);
                    assert_eq!(
                        got,
                        flat[lo as usize * 24..hi as usize * 24],
                        "{shape} {p:?} {offset} {limit}"
                    );
                }
            }
        }
    }
}
