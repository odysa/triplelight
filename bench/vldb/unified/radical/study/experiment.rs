//! Standalone process for one graph and one index. In-memory diagnostics.
//! Sorted input construction and the independent oracle are outside timings.
#[path = "../../contract.rs"]
mod contract;
mod fixtures;
#[path = "../../permutations.rs"]
mod permutations;
#[path = "../mod.rs"]
pub mod radical;
#[path = "../selection.rs"]
mod selection;
use contract::{Index, Order, Triple, Work, ORDERS};
use permutations::Copies;
use radical::Relation;
use std::collections::BTreeMap;
use std::hint::black_box;
use std::io::{self, Read};
use std::time::Instant;

const QUERIES: usize = 127;
const NAMES: [&str; 6] = ["spo", "sop", "pso", "pos", "osp", "ops"];

fn synthetic(shape: &str, n: u64) -> Vec<Triple> {
    assert!(n > 0 && n % 16 == 0 && n <= 1 << 20);
    if let Some(case) = fixtures::Pattern::parse(shape) {
        return case.rows(n);
    }
    if shape == "cuts" {
        let m = n.isqrt();
        assert_eq!(m * m, n);
        let mut rows = Vec::with_capacity(n as usize);
        for s in 0..m {
            let begin = rows.len();
            for k in 0..m {
                rows.push([s, 1 + k % 4, 2 * k + u64::from(s >= k)]);
            }
            rows[begin..].sort_unstable();
        }
        return rows;
    }
    let m = n / 16;
    let mut rows = Vec::with_capacity(n as usize);
    for s in 0..m {
        let start = rows.len();
        for j in 0..16 {
            let private = 16 * (s + m) + j;
            let mixed = ((16 * s + j) * 1_000_003 + 97) % (1 << 20);
            let obj = match shape {
                "identical" => j,
                "cluster" if j < 14 => 16 * (s / 250) + j,
                "stripe" if j < 14 => 16 * (s % m.div_ceil(250)) + j,
                "cluster" | "stripe" => private,
                "five" => 16 * (s / 5) + j,
                "shift" => 16 * ((s + j) / 17) + j,
                "hub" if j < 2 => j,
                "hub" if j < 4 => 16 * (s % 128) + j,
                "hub" | "random" => mixed + 2048,
                "wide" => mixed + ((j % 2) << 63),
                _ => panic!("unknown synthetic graph"),
            };
            rows.push([s, 1 + j / 4, obj]);
        }
        rows[start..].sort_unstable();
    }
    rows
}

fn read_spo(path: &str) -> io::Result<Vec<Triple>> {
    let file = std::fs::File::open(path)?;
    let size = usize::try_from(file.metadata()?.len()).map_err(io::Error::other)?;
    if size % 24 != 0 {
        return Err(io::Error::other("bad SPO record size"));
    }
    let mut file = io::BufReader::new(file);
    let mut rows = Vec::with_capacity(size / 24);
    for _ in 0..size / 24 {
        let mut row = [0; 3];
        for id in &mut row {
            let mut item = [0; 8];
            file.read_exact(&mut item)?;
            *id = u64::from_le_bytes(item);
        }
        rows.push(row)
    }
    if !rows.is_sorted() {
        return Err(io::Error::other("unsorted SPO"));
    }
    Ok(rows)
}

fn row_count(rows: &[Triple], keys: [u64; 2]) -> u128 {
    rows.chunk_by(|a, b| a[0] == b[0])
        .map(|star| {
            keys.iter()
                .map(|&p| star.iter().filter(|r| r[1] == p).count() as u128)
                .product::<u128>()
        })
        .sum()
}

fn fold<T: Index>(db: &T, keys: [u64; 2], w: &mut Work) -> u128 {
    let mut degree = [0u128; 2];
    let mut sum = 0;
    let mut previous = None;
    db.visit(ORDERS[0], &[], 0, None, w, &mut |[s, p, _]| {
        if previous != Some(s) {
            sum += degree[0] * degree[1];
            degree = [0; 2];
            previous = Some(s);
        }
        degree[0] += u128::from(p == keys[0]);
        degree[1] += u128::from(p == keys[1]);
        true
    });
    sum + degree[0] * degree[1]
}

fn measure<F: FnMut(usize, &mut Work) -> u128>(name: &str, n: usize, mut f: F) -> u128 {
    let mut total = 0;
    let mut work = Work::default();
    let mut times = Vec::with_capacity(n);
    for i in 0..n {
        let start = Instant::now();
        let value = black_box(f(i, &mut work));
        times.push(start.elapsed().as_nanos());
        total += value;
    }
    println!(
        "op={name} sum={total} read={} decoded={} sorted={} buffered={} ns={}",
        work.read_bytes,
        work.decoded,
        work.sorted,
        work.buffered,
        times
            .iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>()
            .join(",")
    );
    total
}

fn query<T: Index>(
    db: &T,
    rows: &[Triple],
    keys: [u64; 2],
    aggregate: fn(&T, [u64; 2], &mut Work) -> u128,
) {
    let samples: Vec<_> = (0..QUERIES)
        .map(|i| {
            let pick = (i * 19937 + 257) % rows.len();
            let [s, p, o] = rows[pick];
            let first = rows.partition_point(|r| r[0] < s);
            (s, p, o, rows[first])
        })
        .collect();
    measure("member", QUERIES, |i, w| {
        let (s, p, o, _) = samples[i];
        let tuple = [s, if i % 2 == 0 { p } else { !p }, o];
        u128::from(db.seek(ORDERS[0], &tuple, 0, w).is_some())
    });
    let take = |order: Order, prefix: [u64; 2], w: &mut Work| {
        let mut count = 0;
        db.visit(order, &prefix, 0, None, w, &mut |row| {
            black_box(row);
            count += 1;
            true
        });
        count
    };
    measure("forward", QUERIES, |i, w| {
        let (s, p, _, _) = samples[i];
        take(ORDERS[0], [s, p], w)
    });
    let prefix_count = measure("prefix_count", QUERIES, |i, w| {
        let (_, p, o, _) = samples[i];
        db.count(ORDERS[3], &[p, o], w) as u128
    });
    let reverse = measure("reverse", QUERIES, |i, w| {
        let (_, p, o, _) = samples[i];
        take(ORDERS[3], [p, o], w)
    });
    assert_eq!(prefix_count, reverse);
    measure("predicates", QUERIES, |i, w| {
        let (s, _, o, _) = samples[i];
        take(ORDERS[1], [s, o], w)
    });
    let common = measure("common", QUERIES, |i, w| {
        let (_, p, o, [_, q, r]) = samples[i];
        db.intersect_count((ORDERS[3], [p, o]), (ORDERS[3], [q, r]), w) as u128
    });
    let enumerated = measure("intersection", QUERIES, |i, w| {
        let (_, p, o, [_, q, r]) = samples[i];
        let mut count = 0;
        db.intersect((ORDERS[3], [p, o]), (ORDERS[3], [q, r]), w, &mut |id| {
            black_box(id);
            count += 1;
            true
        });
        count
    });
    assert_eq!(common, enumerated);
    let count = measure("star", 3, |_, w| aggregate(db, keys, w));
    assert_eq!(count, row_count(rows, keys) * 3);
    for (name, order) in NAMES.into_iter().zip(ORDERS) {
        let total = measure(name, 1, |_, w| {
            let mut n = 0;
            db.visit(order, &[], 0, None, w, &mut |row| {
                black_box(row);
                n += 1;
                true
            });
            n
        });
        assert_eq!(total, rows.len() as u128)
    }
}

fn run<T: Index>(
    mut rows: Vec<Triple>,
    build: impl FnOnce(&[Triple]) -> T,
    restore: impl FnOnce(&[u8], &mut Option<Instant>) -> io::Result<T>,
    aggregate: fn(&T, [u64; 2], &mut Work) -> u128,
) -> io::Result<()> {
    let begin = Instant::now();
    let model = build(&rows);
    let build = begin.elapsed().as_nanos();
    let size = model.size();
    let mut image = Vec::new();
    let start = Instant::now();
    model.write(&mut image)?;
    let encode = start.elapsed().as_nanos();
    assert_eq!(
        image.len() as u64,
        size.payload + size.navigation + size.replicas + size.framing
    );
    if image.starts_with(b"TLRA") {
        let mut at = 16;
        let core = if matches!(image[7], b'1' | b'4') {
            11
        } else {
            13
        };
        let extra = if image[4] == b'D' { 0 } else { 3 };
        let mut columns = vec![0u64; core + extra];
        for length in &mut columns {
            *length = u64::from_le_bytes(image[at..at + 8].try_into().unwrap());
            let width = image[at + 16] as u64;
            at += 17 + 8 * (*length * width).div_ceil(64) as usize;
        }
        assert_eq!(at, image.len());
        println!(
            "subjects={} labels={} rules={} tokens={} version={} groups={} receiver={}",
            columns[0],
            columns[3],
            columns[9] - 1,
            columns[6],
            image[7] - b'0',
            columns[5] - 1,
            image[4] as char
        );
    }
    drop(model);
    let start = Instant::now();
    let mut validation = None;
    let db = restore(&image, &mut validation)?;
    let finish = Instant::now();
    let open = finish.duration_since(start).as_nanos();
    if let Some(at) = validation {
        println!("validate={}", finish.duration_since(at).as_nanos());
    }
    assert_eq!(size, db.size());
    drop(image);
    let source = rows.len();
    rows.dedup();
    let mut freq = BTreeMap::new();
    for &[_, p, _] in &rows {
        *freq.entry(p).or_insert(0usize) += 1;
    }
    let mut order: Vec<_> = freq.into_iter().collect();
    order.sort_unstable_by_key(|&(p, n)| (std::cmp::Reverse(n), p));
    let keys = [order[0].0, order.get(1).unwrap_or(&order[0]).0];
    println!("index={} metered={} source={} n={} predicates={} payload={} navigation={} replicas={} framing={} build={} encode={} open={}",
            T::NAME,T::METERED,source,rows.len(),order.len(),size.payload,size.navigation,size.replicas,size.framing,
            build,encode,open);
    query(&db, &rows, keys, aggregate);
    for order in ORDERS {
        rows.sort_unstable_by_key(|r| order.map(|j| r[j]));
        let mut oracle = rows.iter();
        db.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
            assert_eq!(oracle.next(), Some(&row));
            true
        });
        assert!(oracle.next().is_none())
    }
    println!("verified=6");
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [index, shape, input] = args.as_slice() else {
        return Err(io::Error::other("INDEX SHAPE SIZE | INDEX file SPO"));
    };
    let rows = if shape == "file" {
        read_spo(input)?
    } else {
        synthetic(shape, input.parse().map_err(io::Error::other)?)
    };
    match index.as_str() {
        "six" => run::<Copies<6>>(
            rows,
            Copies::<6>::build,
            |image, _| Copies::<6>::open(image),
            fold,
        ),
        "three" => run::<Copies<3>>(
            rows,
            Copies::<3>::build,
            |image, _| Copies::<3>::open(image),
            fold,
        ),
        other => {
            let build = selection::parse(other).ok_or_else(|| io::Error::other("unknown index"))?;
            run::<Relation>(
                rows,
                build,
                |image, at| Relation::open_observed(image, || *at = Some(Instant::now())),
                |db, keys, w| db.witness_count(&keys, w).unwrap(),
            )
        }
    }
}
