//! Reproducible, single-process diagnostic on RDF identifiers. Use the
//! common harness for cross-system measurements. No production dependencies.
#[path = "../contract.rs"]
mod contract;
#[path = "mod.rs"]
pub mod succinct;

use contract::{Index, Order, Triple, Work, ORDERS};
use std::{
    env,
    hint::black_box,
    time::{Duration, Instant},
};
use succinct::Relation;

fn scramble(mut x: u64) -> u64 {
    x ^= x >> 30;
    x = x.wrapping_mul(0xbf58_476d_1ce4_e5b9);
    x ^= x >> 27;
    x = x.wrapping_mul(0x94d0_49bb_1331_11eb);
    x ^ (x >> 31)
}

fn graph(kind: &str, n: u64) -> Vec<Triple> {
    let mut rows: Vec<_> = (0..n)
        .map(|i| {
            let h = scramble(i + 8089);
            match kind {
                // Many SP rows share a dense and exactly repeated object set.
                "repeated" => [i / 1024, 0, i % 1024],
                // A single very hot predicate and hot object, many rare labels.
                "skew" => [
                    i / 8,
                    if i % 8 < 6 { 0 } else { 17 + (h % 111) },
                    if i % 8 == 0 {
                        0
                    } else {
                        8 * (h % 8192) + i % 8
                    },
                ],
                // Five predicates per subject with independent four-object rows.
                "uniform" => [
                    i / 20,
                    (i / 4 % 5 + 5 * (scramble(i / 20) % 64)),
                    4 * (h % 16384) + i % 4,
                ],
                // High entropy and little repetition. i -> 2i+1 stays injective.
                "sparse" => [scramble(2 * i + 1), scramble(i % 253), scramble(2 * i + 2)],
                // Sparse tagged domains with dense interiors, 50% holes.
                "tagged" => [
                    0xe000_0000_0000_0000 + 2 * (i / 2),
                    i % 2,
                    0xc000_0000_0000_0000 + 2 * (scramble(i) % n),
                ],
                _ => panic!("unknown fixture {kind}"),
            }
        })
        .collect();
    rows.sort_unstable();
    assert!(rows.windows(2).all(|w| w[0] < w[1]));
    rows
}

/// One timing per query. Verification and the independently sorted
/// reference are outside point-operation timers.
#[derive(Default)]
struct Metric {
    ns: Vec<u128>,
    elapsed: Duration,
    rows: u64,
    work: Work,
}

impl Metric {
    fn query(&mut self, run: impl FnOnce(&mut Work) -> u64) -> u64 {
        let t = Instant::now();
        let n = black_box(run(&mut self.work));
        let elapsed = t.elapsed();
        self.ns.push(elapsed.as_nanos());
        self.elapsed += elapsed;
        self.rows += n;
        n
    }

    fn report(mut self, label: &str) {
        self.ns.sort_unstable();
        let count = self.ns.len();
        let pct = |p: usize| self.ns[(count * p).div_ceil(100) - 1];
        let w = self.work;
        println!(
            "{label},{count},{},{},{},{},{},{},{},{},{}",
            self.rows,
            self.elapsed.as_nanos(),
            pct(50),
            pct(95),
            pct(99),
            w.read_bytes,
            w.decoded,
            w.sorted,
            w.buffered
        );
    }
}

fn key(order: Order, t: Triple) -> Triple {
    order.map(|i| t[i])
}

fn band(rows: &[Triple], order: Order, p: [u64; 2]) -> &[Triple] {
    let pair = |t: Triple| [t[order[0]], t[order[1]]];
    &rows[rows.partition_point(|&t| pair(t) < p)..rows.partition_point(|&t| pair(t) <= p)]
}

fn shared(order: Order, left: &[Triple], right: &[Triple]) -> Vec<u64> {
    let tail = order[2];
    let mut i = 0;
    right
        .iter()
        .filter_map(|t| {
            while i < left.len() && left[i][tail] < t[tail] {
                i += 1;
            }
            (i < left.len() && left[i][tail] == t[tail]).then_some(t[tail])
        })
        .collect()
}

fn probes(index: &Relation, rows: &[Triple], order: Order, label: &str, n: usize) {
    let mut adjacency = Metric::default();
    let mut seek = Metric::default();
    let mut count = Metric::default();
    let mut members = Metric::default();
    let mut intersection = Metric::default();
    let mut common = Metric::default();
    let pick = |seed: u64| key(order, rows[scramble(seed) as usize % rows.len()]);
    for j in 0..n as u64 {
        let [s, p, x] = pick(j + 971);
        let [a, b, _] = pick(j + 1063);
        let left = [s, p];
        let right = [a, b];
        let r = band(rows, order, left);
        let t = band(rows, order, right);
        let mut i = 0;
        adjacency.query(|w| {
            index.visit(order, &left, 0, None, w, &mut |triple| {
                assert_eq!(triple, r[i]);
                i += 1;
                true
            });
            i as u64
        });
        assert_eq!(i, r.len());
        assert_eq!(
            count.query(|w| index.count(order, &left, w)),
            r.len() as u64
        );
        let mut result = None;
        seek.query(|w| {
            result = index.seek(order, &left, x, w);
            result.is_some() as u64
        });
        assert_eq!(result.map(|row| key(order, row)), Some([s, p, x]));
        assert_eq!(members.query(|w| index.count(order, &[s, p, x], w)), 1);
        let expected = shared(order, r, t);
        let mut k = 0;
        let inputs = ((order, left), (order, right));
        intersection.query(|w| {
            index.intersect(inputs.0, inputs.1, w, &mut |v| {
                assert_eq!(v, expected[k]);
                k += 1;
                true
            });
            k as u64
        });
        assert_eq!(k, expected.len());
        assert_eq!(
            common.query(|w| index.intersect_count(inputs.0, inputs.1, w)),
            expected.len() as u64
        );
    }
    adjacency.report(&format!("adjacency_{label}"));
    seek.report(&format!("seek_{label}"));
    count.report(&format!("count_{label}"));
    members.report(&format!("contains_{label}"));
    intersection.report(&format!("intersect_{label}"));
    common.report(&format!("common_{label}"));
}

fn main() {
    let args: Vec<_> = env::args().collect();
    assert!(
        (4..=6).contains(&args.len()),
        "usage: succinct <uniform|repeated|skew|sparse|tagged|@rows.bin> <triples> <probes> [build [new-image-file] | verify-pos existing-image]"
    );
    let n: u64 = args[2].parse().unwrap();
    let q: usize = args[3].parse().unwrap();
    assert!(n > 0 && q > 0);
    let (name, rows) = if let Some(filename) = args[1].strip_prefix('@') {
        let bytes = std::fs::read(filename).unwrap();
        assert_eq!(bytes.len() as u64, n * 24);
        let rows: Vec<Triple> = bytes
            .as_chunks::<24>()
            .0
            .iter()
            .map(|r| {
                std::array::from_fn(|i| u64::from_le_bytes(r[i * 8..i * 8 + 8].try_into().unwrap()))
            })
            .collect();
        assert!(
            rows.windows(2).all(|r| r[0] < r[1]),
            "expected distinct ascending SPO"
        );
        ("dump", rows)
    } else {
        (args[1].as_str(), graph(&args[1], n))
    };
    println!(
        "# index={} metered={} fixture={} n={n} probes={q}",
        Relation::NAME,
        Relation::METERED,
        name
    );
    if args.get(4).is_some_and(|part| part == "verify-pos") {
        let image = std::fs::read(&args[5]).unwrap();
        let index = Relation::open(&image).unwrap();
        let mut work = Work::default();
        assert_eq!(index.count([0, 1, 2], &[], &mut work), n);
        let start = Instant::now();
        for row in &rows {
            assert_eq!(index.count([0, 1, 2], row, &mut work), 1, "{row:?}");
        }
        println!(
            "membership n={n} ns={} read_bytes={} decoded={}",
            start.elapsed().as_nanos(),
            work.read_bytes,
            work.decoded
        );
        let mut oracle = rows;
        let pos = [1, 2, 0];
        oracle.sort_unstable_by_key(|&t| key(pos, t));
        let mut work = Work::default();
        let mut i = 0;
        let start = Instant::now();
        index.visit(pos, &[], 0, None, &mut work, &mut |t| {
            assert_eq!(t, oracle[i], "POS rank {i}");
            i += 1;
            true
        });
        assert_eq!(i, oracle.len());
        println!(
            "ordered_pos n={n} ns={} read_bytes={} decoded={} sorted={} buffered={}",
            start.elapsed().as_nanos(),
            work.read_bytes,
            work.decoded,
            work.sorted,
            work.buffered
        );
        return;
    }
    let start = Instant::now();
    let index = Relation::build(black_box(&rows));
    let build = start.elapsed();
    let size = index.size();
    let mut bytes = Vec::new();
    let start = Instant::now();
    index.write(&mut bytes).unwrap();
    let write = start.elapsed();
    drop(index);
    assert_eq!(
        bytes.len() as u64,
        size.payload + size.navigation + size.replicas + size.framing
    );
    let start = Instant::now();
    let index = Relation::open(black_box(&bytes)).unwrap();
    let open = start.elapsed();
    assert_eq!(index.size(), size);
    let shape = index.decomposition();
    println!("# image={} payload={} navigation={} replicas={} framing={} build_ns={} write_ns={} open_ns={} envelope_bytes={} exact_classes={} singletons={} band_mask={}",bytes.len(),size.payload,size.navigation,size.replicas,size.framing,build.as_nanos(),write.as_nanos(),open.as_nanos(),shape[7],shape[8],shape[9],index.band_mask());
    if let Some(mode) = args.get(4) {
        assert_eq!(mode, "build");
        if let Some(path) = args.get(5) {
            use std::io::Write;
            std::fs::File::create_new(path)
                .unwrap()
                .write_all(&bytes)
                .unwrap();
        }
        return;
    }
    drop(bytes);
    println!("operation,calls,matched,ns,p50_ns,p95_ns,p99_ns,read_bytes,decoded,sorted,buffered");
    for (order, name) in ORDERS
        .into_iter()
        .zip(["spo", "sop", "pso", "pos", "osp", "ops"])
    {
        let mut reference = rows.clone();
        reference.sort_unstable_by_key(|&t| key(order, t));
        let mut largest = 0;
        let mut pairs = 0;
        for group in
            reference.chunk_by(|l, r| l[order[0]] == r[order[0]] && l[order[1]] == r[order[1]])
        {
            pairs += 1;
            largest = largest.max(group.len());
        }
        let distinct = reference
            .chunk_by(|l, r| l[order[0]] == r[order[0]])
            .count();
        println!("# order={name} leading={distinct} pairs={pairs} max_degree={largest}");
        let mut scan = Metric::default();
        let mut i = 0;
        scan.query(|w| {
            index.visit(order, &[], 0, None, w, &mut |t| {
                assert_eq!(t, reference[i]);
                i += 1;
                true
            });
            i as u64
        });
        assert_eq!(i, rows.len());
        scan.report(&format!("scan_{name}"));
        if matches!(name, "spo" | "sop" | "pos") {
            probes(&index, &reference, order, &name[..2], q);
        }
    }
}
