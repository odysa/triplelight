//! Deterministic structural diagnostics on SPO IDs. Views are checked
//! against independently ordered rows and integer set intersections.
use crate::{
    contract::{Index, Size, Triple, Work, ORDERS},
    operations::{forward, reverse, Posting},
    radical::{
        stair::{Method, Navigation, Staircase},
        PredicateMode, Relation, Routing, Shape, Validation,
    },
};
use std::{collections::BTreeSet, fs};

fn source(args: &[String]) -> Vec<Triple> {
    let mut rows = Vec::new();
    match args[0].as_str() {
        "identity" => rows.extend((0..32768).map(|i| [i, 7, i])),
        "falling" => rows.extend((0..32768).map(|i| [i, 7, 32767 - i])),
        "coupled" => {
            for i in 0..4096 {
                let j = i * 2;
                for [x, y] in [[0, 0], [0, 1], [1, 1], [1, 0], [2, 1], [3, 1]] {
                    rows.push([j + x, 7, j + y]);
                }
            }
        }
        "square" => rows.extend((0..128).flat_map(|i| (0..128).map(move |j| [i, 7, j]))),
        "strip" => rows.extend((0..4096).flat_map(|i| (0..8).map(move |j| [i, 7, i + j]))),
        "repeated" => {
            rows.extend((0..4096).flat_map(|i| (0..8).map(move |j| [i, 7, i / 64 * 8 + j])))
        }
        "shuffled" => rows.extend((0..32768).map(|i| [i, 7, (8191 * i + 911) % 32768])),
        "file" => {
            let bytes = fs::read(&args[1]).unwrap();
            assert_eq!(bytes.len() % 24, 0);
            for row in bytes.chunks_exact(24) {
                rows.push(std::array::from_fn(|k| {
                    u64::from_le_bytes(row[k * 8..k * 8 + 8].try_into().unwrap())
                }));
            }
            assert!(rows.windows(2).all(|r| r[0] < r[1]));
            return rows;
        }
        _ => panic!("unknown input"),
    }
    rows.sort_unstable();
    assert!(rows.windows(2).all(|r| r[0] < r[1]));
    rows
}

fn labels(rows: &[Triple]) -> usize {
    let mut pairs: Vec<_> = rows.iter().map(|r| [r[1], r[2]]).collect();
    pairs.sort_unstable();
    pairs.dedup();
    pairs.len()
}

struct Probe {
    present: Triple,
    nearby: Triple,
    nearby_hits: u64,
    left: Posting,
    right: Posting,
    size: u64,
    common: u64,
}
fn registry(rows: &[Triple]) -> Vec<Probe> {
    let n = rows.len();
    let mut probes = Vec::new();
    for i in 0..9 {
        let row = rows[(2 * i + 1) * n / 18];
        let [s, p, o] = row;
        let [x, _, y] = rows[((i + 1) % 9 * 2 + 1) * n / 18];
        let nearby = [s, p, o ^ 1];
        let nearby_hits = u64::from(rows.binary_search(&nearby).is_ok());
        for (left, right) in [
            (forward(s, p), forward(x, p)),
            (reverse(o, p), reverse(y, p)),
        ] {
            let exact = |(order, [a, b]): Posting| -> BTreeSet<u64> {
                rows.iter()
                    .filter(|r| r[order[0]] == a && r[order[1]] == b)
                    .map(|r| r[order[2]])
                    .collect()
            };
            let expected = exact(left);
            let size = expected.len() as u64;
            let common = expected.intersection(&exact(right)).count() as u64;
            probes.push(Probe {
                present: row,
                nearby,
                nearby_hits,
                left,
                right,
                size,
                common,
            });
        }
    }
    probes
}

fn issue<I: Index>(db: &I, probes: &[Probe], w: &mut Work) {
    for (i, p) in probes.iter().enumerate() {
        if i % 2 == 0 {
            assert_eq!(db.count(ORDERS[0], &p.present, w), 1);
            assert_eq!(db.count(ORDERS[0], &p.nearby, w), p.nearby_hits);
        }
        let (order, head) = p.left;
        assert_eq!(db.count(order, &head, w), p.size);
        assert_eq!(
            db.seek(order, &head, p.present[order[2]], w),
            Some(p.present)
        );
        assert_eq!(db.intersect_count(p.left, p.left, w), p.size);
        assert_eq!(db.intersect_count(p.left, p.right, w), p.common);
    }
}

fn fields(name: &str, s: Size) {
    println!(
        "{name} payload={} navigation={} replicas={} framing={}",
        s.payload, s.navigation, s.replicas, s.framing
    );
}

fn work(name: &str, w: Work) {
    println!(
        "{name} reads={} decoded={} buffered={} sorted={}",
        w.read_bytes, w.decoded, w.buffered, w.sorted
    );
}
fn wire<I: Index>(db: &I, terms: Size) -> Vec<u8> {
    let mut bytes = Vec::new();
    db.write(&mut bytes).unwrap();
    let s = db.size();
    assert_eq!(
        bytes.len() as u64,
        s.payload + s.navigation + s.replicas + s.framing
    );
    fields("image", s);
    fields("terms", terms);
    bytes
}

fn full<I: Index>(db: &I, rows: &mut [Triple]) {
    for (j, order) in ORDERS.into_iter().enumerate() {
        if j != 0 {
            rows.sort_unstable_by_key(|r| order.map(|k| r[k]));
        }
        let mut ix = 0;
        let mut w = Work::default();
        db.visit(order, &[], 0, None, &mut w, &mut |r| {
            assert_eq!(rows[ix], r);
            ix += 1;
            true
        });
        assert_eq!(ix, rows.len());
        assert_eq!(ix as u64, w.decoded);
        work(["spo", "sop", "pso", "pos", "osp", "ops"][j], w);
    }
}
fn control(rows: &mut [Triple], probes: &[Probe], name: &str) {
    let route = if name == "mirror" {
        Routing::Mirrored
    } else {
        Routing::Reverse
    };
    let mode = if name == "original" {
        PredicateMode::Flat
    } else {
        PredicateMode::Guarded
    };
    let db = Relation::catalogued(rows, Shape::Runs, route, mode);
    let bytes = wire(&db, db.term_size());
    drop(db);
    let (copy, receipt) = Relation::open_checked(&bytes, Validation::Ready).unwrap();
    drop(bytes);
    println!(
        "opening reads={}",
        receipt.decode_bytes + receipt.check_bytes
    );
    let (_, w, c) = copy.cache_model(|w| issue(&copy, probes, w));
    work("probe", w);
    println!(
        "cache refs={} small={} large={}",
        c[0].references, c[0].misses_32k, c[0].misses_2m
    );
    full(&copy, rows);
}

fn priced(rows: &[Triple], toll: u8) -> Staircase {
    let (db, b) = Staircase::priced(rows, toll, Navigation::Sweep);
    let [routing, directory] = db.residual_size();
    fields("routing", routing);
    fields("directory", directory);
    println!(
        "split toll={toll} chains={} points={} phases={}",
        b.chains, b.points, b.phases
    );
    print!("costs");
    for (i, v) in b.costs.iter().enumerate() {
        print!(" h{}={v}", i + 1);
    }
    println!();
    db
}
fn build(rows: &[Triple], name: &str) -> Staircase {
    if name == "points" {
        let db = Staircase::points(rows, Navigation::Sweep);
        let [routing, directory] = db.residual_size();
        fields("routing", routing);
        fields("directory", directory);
        println!("split toll=0 chains=0 points={} phases=0", rows.len());
        return db;
    }
    if let Some(x) = name.strip_prefix("mixed-") {
        return priced(rows, x.parse().unwrap());
    }
    let (method, nav) = match name {
        "pair-scan" => (Method::Pair, Navigation::Scan),
        "pair-sweep" => (Method::Pair, Navigation::Sweep),
        "exact-scan" => (Method::Exact, Navigation::Scan),
        "exact-sweep" => (Method::Exact, Navigation::Sweep),
        _ => panic!("unknown arm"),
    };
    let (db, b) = Staircase::assemble(rows, method, nav);
    let [right, down, across] = b.candidates;
    let [a, b2, c] = b.pair_savings;
    println!("cover right={right} down={down} across={across} omit_right={a} omit_down={b2} omit_across={c} filled={} phases={} chains={} constraints={}",b.filled,b.phases,b.chains,b.constraints);
    db
}

pub fn run(args: Vec<String>) {
    let [name, input @ ..] = args.as_slice() else {
        panic!("missing method")
    };
    let mut rows = source(input);
    let probes = registry(&rows);
    let s = 1 + rows.windows(2).filter(|z| z[0][0] != z[1][0]).count();
    let d = labels(&rows);
    println!(
        "input rows={} subjects={} labels={} nearby={} tails={} joins={}",
        rows.len(),
        s,
        d,
        probes.iter().map(|p| p.nearby_hits).sum::<u64>() / 2,
        probes.iter().map(|p| p.size).sum::<u64>(),
        probes.iter().map(|p| p.common).sum::<u64>()
    );
    if matches!(name.as_str(), "original" | "guarded" | "mirror") {
        return control(&mut rows, &probes, name);
    }
    let code = name.strip_prefix("direct-");
    let db = build(&rows, code.unwrap_or(name));
    let bytes = wire(&db, db.term_size());
    drop(db);
    let (copy, reads) = Staircase::open_measured(&bytes).unwrap();
    let copy = if code.is_some() {
        drop(copy);
        let (db, b, words) = Staircase::direct_measured(&bytes).unwrap();
        println!(
            "slots reads={} row={} label={} bonds={}",
            words, b.row, b.label, b.bonds
        );
        let mut restored = Vec::new();
        db.write(&mut restored).unwrap();
        assert_eq!(restored, bytes);
        db
    } else {
        copy
    };
    drop(bytes);
    println!("opening reads={reads}");
    let scan = copy.navigation() == Navigation::Scan;
    if scan && copy.chains() > 65536 {
        let mut w = Work::default();
        issue(&copy, &probes, &mut w);
        work("probe", w);
        println!("cache omitted=1");
    } else {
        let (_, w, c) = copy.cache_model(|w| issue(&copy, &probes, w));
        work("probe", w);
        println!(
            "cache refs={} small={} large={}",
            c[0].references, c[0].misses_32k, c[0].misses_2m
        );
    }
    if scan && 3 * copy.chains() * (s + d) > 1 << 24 {
        println!("orders omitted=1");
    } else {
        full(&copy, &mut rows);
    }
}
