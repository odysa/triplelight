//! Paired ID-level references. The engine's adapter supplies A/B files,
//! ordered scans, checked tail counts and their usual fallbacks.
use production::{
    Independent, Production,
    contract::{Index, ORDERS, Order, Triple, Work},
};
use serde_json::json;
use std::{
    env,
    fs::{self, File},
    hint::black_box,
    io::{self, BufReader, BufWriter, Read, Write},
    path::Path,
    time::Instant,
};

mod pair;

const PSO: Order = ORDERS[2];
const POS: Order = ORDERS[3];

fn invalid(s: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, s)
}

fn read_spo(path: &Path) -> io::Result<Vec<Triple>> {
    let file = File::open(path)?;
    let len = file.metadata()?.len();
    if len % 24 != 0 {
        return Err(invalid("partial triple"));
    }
    let mut src = BufReader::with_capacity(1 << 20, file);
    let mut rows = Vec::with_capacity(usize::try_from(len / 24).map_err(|_| invalid("size"))?);
    let mut buf = [0; 24];
    for _ in 0..len / 24 {
        src.read_exact(&mut buf)?;
        let row: Triple = std::array::from_fn(|i| {
            u64::from_le_bytes(buf[(8 * i)..(8 * i + 8)].try_into().unwrap())
        });
        if rows.last().is_some_and(|last| last >= &row) {
            return Err(invalid("input must be distinct and ascending SPO"));
        }
        rows.push(row);
    }
    if src.read(&mut buf)? != 0 {
        return Err(invalid("input grew"));
    }
    Ok(rows)
}

fn build<T: Index>(input: &Path, output: &Path) -> io::Result<()> {
    let total = Instant::now();
    let rows = read_spo(input)?;
    let n = rows.len();
    let load_ns = total.elapsed().as_nanos();
    let start = Instant::now();
    let index = T::build(&rows);
    let build_ns = start.elapsed().as_nanos();
    drop(rows);
    let start = Instant::now();
    let mut writer = BufWriter::with_capacity(1 << 20, File::create_new(output)?);
    index.write(&mut writer)?;
    writer.flush()?;
    writer.get_ref().sync_all()?;
    let persist_ns = start.elapsed().as_nanos();
    let total_ns = total.elapsed().as_nanos();
    let bytes = writer.get_ref().metadata()?.len();
    let s = index.size();
    if bytes != s.payload + s.navigation + s.replicas + s.framing {
        return Err(invalid("inventory and image size disagree"));
    }
    println!(
        "{}",
        json!({"stage":"build", "engine":T::NAME,"input_rows":n,
        "load_ns":load_ns,"build_ns":build_ns,"persist_ns":persist_ns,
        "load_through_sync_ns":total_ns,"bytes":bytes,"payload":s.payload,
        "navigation":s.navigation,"replicas":s.replicas,"framing":s.framing})
    );
    Ok(())
}

/// Check exact agreement, not just a checksum. Strict order and n members
/// of the n-row distinct reference imply a permutation of the entire input.
fn verify<T: Index>(index: &T, input: &Path) -> io::Result<()> {
    let rows = read_spo(input)?;
    for (rank, order) in ORDERS.into_iter().enumerate() {
        let mut prior = None;
        let mut count = 0;
        let mut good = true;
        index.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
            let key = order.map(|i| row[i]);
            good = prior.is_none_or(|old| old < key) && rows.binary_search(&row).is_ok();
            prior = Some(key);
            count += 1;
            good
        });
        if !good || count != rows.len() {
            return Err(invalid("scan order or membership mismatch"));
        }
        println!("{}", json!({"stage":"verified", "rank":rank,"rows":count}));
    }
    Ok(())
}

/// Group one ordered predicate slab. The source is already in key order.
#[derive(Default)]
struct Slab {
    offsets: Vec<(u64, usize)>,
    values: Vec<u64>,
}

impl Slab {
    fn read<T: Index>(index: &T, order: Order, p: u64, w: &mut Work) -> Self {
        let mut slab = Self::default();
        index.visit(order, &[p], 0, None, w, &mut |row| {
            let key = row[order[1]];
            if slab.offsets.last().is_none_or(|entry| entry.0 != key) {
                slab.offsets.push((key, slab.values.len()));
            }
            slab.values.push(row[order[2]]);
            true
        });
        slab
    }

    fn tail(&self, key: u64) -> &[u64] {
        let Ok(i) = self.offsets.binary_search_by_key(&key, |p| p.0) else {
            return &[];
        };
        let start = self.offsets[i].1;
        let end = self.offsets.get(i + 1).map_or(self.values.len(), |p| p.1);
        &self.values[start..end]
    }
}

/// At large length ratios avoid a full linear scan for a short posting.
fn meet(a: &[u64], b: &[u64]) -> usize {
    let (mut short, mut long) = if a.len() <= b.len() { (a, b) } else { (b, a) };
    if short.len().saturating_mul(8) < long.len() {
        return short
            .iter()
            .filter(|x| long.binary_search(x).is_ok())
            .count();
    }
    let mut n = 0;
    while !short.is_empty() && !long.is_empty() {
        let (x, y) = (short[0], long[0]);
        if x <= y {
            short = &short[1..];
        }
        if y <= x {
            long = &long[1..];
        }
        n += (x == y) as usize;
    }
    n
}

fn count<T: Index>(
    index: &T,
    mut predicates: Triple,
    bulk: bool,
    pass: usize,
    counters: fn(&T) -> (u64, u64),
) -> u128 {
    let (d0, f0) = counters(index);
    let mut outer = Work::default();
    let mut inner = Work::default();
    let start = Instant::now();
    let sizes = predicates.map(|p| index.count(PSO, &[p], &mut outer));
    let rotation = (0..3).min_by_key(|&i| sizes[i]).unwrap();
    predicates.rotate_left(rotation);
    let [p, q, r] = predicates;
    let mut n = 0_u128;
    let mut driver = 0_u64;
    let mut slab_ids = 0;
    if sizes[rotation] != 0 {
        // Preparation and destruction of both slabs are inside the call.
        let slabs = bulk.then(|| {
            let a = Slab::read(index, PSO, q, &mut inner);
            let b = Slab::read(index, POS, r, &mut inner);
            slab_ids = a.values.len() + b.values.len();
            (a, b)
        });
        index.visit(PSO, &[p], 0, None, &mut outer, &mut |[x, _, y]| {
            let tail_count = match &slabs {
                Some((a, b)) => meet(a.tail(y), b.tail(x)) as u64,
                None => index.intersect_count((PSO, [q, y]), (POS, [r, x]), &mut inner),
            };
            n = n
                .checked_add(u128::from(tail_count))
                .expect("triangle count overflow");
            driver += 1;
            true
        });
    }
    let result = black_box(n);
    let ns = start.elapsed().as_nanos();
    assert_eq!(driver, sizes[rotation]);
    let (d, f) = counters(index);
    println!(
        "{}",
        json!({"stage":"count","pass":pass,"ns":ns,
        "rotation":rotation,"driver":driver,"slab_ids":slab_ids,
        "packed":d-d0,"fallback":f-f0,"answer":result.to_string(),
        "outer_batch_rows":outer.decoded,"inner_batch_rows":inner.decoded})
    );
    result
}

fn parse(s: &str) -> io::Result<u64> {
    s.parse().map_err(|_| invalid("expected u64"))
}

fn run<T: Index>(args: &[String], counters: fn(&T) -> (u64, u64)) -> io::Result<()> {
    if let [mode, input, image] = args
        && mode == "build"
    {
        return build::<T>(Path::new(input), Path::new(image));
    }
    let image = args.get(1).ok_or_else(|| invalid("missing image"))?;
    let started = Instant::now();
    let index = T::open(&fs::read(image)?)?;
    let open_ns = started.elapsed().as_nanos();
    println!(
        "{}",
        json!({"stage":"open","engine":T::NAME,"open_ns":open_ns})
    );
    match args {
        [mode, _, shape, p, q, rest @ ..] if mode == "pair" => {
            pair::run(&index, shape, [parse(p)?, parse(q)?], rest)
        }
        [mode, _, input] if mode == "verify" => verify(&index, Path::new(input)),
        [mode, _, p, q, r, passes] if mode == "direct" || mode == "bulk" => {
            let predicates = [parse(p)?, parse(q)?, parse(r)?];
            let n = usize::try_from(parse(passes)?).map_err(|_| invalid("passes"))?;
            if !(1..=128).contains(&n) {
                return Err(invalid("bad passes"));
            }
            for pass in 0..n {
                count(&index, predicates, mode == "bulk", pass, counters);
                io::stdout().flush()?;
            }
            Ok(())
        }
        _ => Err(invalid(
            "expected build SPO IMAGE | verify IMAGE SPO | (direct|bulk) IMAGE P Q R PASSES | pair IMAGE SHAPE P Q ARGS...",
        )),
    }
}

fn main() -> io::Result<()> {
    production::set_cache_budget_mb(128)?;
    let args = env::args().skip(1).collect::<Vec<_>>();
    match args.first().map(String::as_str) {
        Some("A") => run(&args[1..], Production::packed_counts),
        Some("B") => run(&args[1..], Independent::packed_counts),
        _ => Err(invalid("first argument A or B")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn oracle(rows: &[Triple], [p, q, r]: Triple) -> u128 {
        let mut count = 0;
        for &[x, a, y] in rows {
            if a != p {
                continue;
            }
            for &[b, c, z] in rows {
                if b == y && c == q && rows.contains(&[z, r, x]) {
                    count += 1
                }
            }
        }
        count
    }

    fn check<T: Index>(rows: &[Triple], counters: fn(&T) -> (u64, u64)) {
        let mut image = Vec::new();
        T::build(rows).write(&mut image).unwrap();
        let index = T::open(&image).unwrap();
        pair::check(&index, rows);
        for order in ORDERS {
            let mut expected = rows.to_vec();
            expected.sort_unstable_by_key(|row| order.map(|i| row[i]));
            let mut got = Vec::new();
            index.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
                got.push(row);
                true
            });
            assert_eq!(expected, got);
        }
        for p in [
            [1, 2, 3],
            [2, 3, 1],
            [3, 1, 2],
            [0, 0, 0],
            [1, 1, 1],
            [1, 3, 2],
            [8, 1, 2],
            [3, u64::MAX, 0],
        ] {
            for bulk in [false, true] {
                assert_eq!(count(&index, p, bulk, 0, counters), oracle(rows, p))
            }
        }
    }

    #[test]
    fn cycle_join() {
        production::set_cache_budget_mb(128).unwrap();
        let m = u64::MAX;
        let mut rows = vec![
            [0, 1, 8],
            [8, 2, 9],
            [8, 2, 10],
            [9, 3, 0],
            [10, 3, 0],
            [0, 3, 10],
            [9, 3, m],
            [m, 1, 8],
            [m, m, 0],
            [0, 0, 0],
            [8, 1, 8],
            [9, 1, 10],
            [10, 1, 0],
            [0, 1, 9],
            [10, 3, m],
            [8, 2, m],
            [m, 3, m],
        ];
        rows.sort_unstable();
        assert_eq!(oracle(&rows, [1, 2, 3]), 5);
        for v in [rows.as_slice(), &[]] {
            check::<Production>(v, Production::packed_counts);
            check::<Independent>(v, Independent::packed_counts);
        }
    }

    #[test]
    fn skewed_and_empty() {
        let long = (0..=8192).collect::<Vec<_>>();
        assert_eq!(meet(&[], &long), 0);
        assert_eq!(meet(&long, &[0, 80, 8192, u64::MAX]), 3);
        assert_eq!(meet(&[9, 13], &[0, 1, 2, 13, 45]), 1);
    }
}
