//! Single-worker timing of externally specified, independently answered
//! SPO and POS probes on reopened immutable training images.
#[path = "../contract.rs"]
pub mod contract;
#[path = "mod.rs"]
pub mod succinct;
use contract::{Index, Work, ORDERS};
use std::io::{BufWriter, Write};
use std::time::Instant;

struct Probe {
    id: usize,
    family: String,
    op: String,
    order: usize,
    a: [u64; 2],
    b: [u64; 2],
    expected: [u64; 2],
}

impl Probe {
    fn parse(id: usize, line: &str) -> Self {
        let mut fields = line.split_whitespace();
        let family = fields.next().unwrap().to_owned();
        let op = fields.next().unwrap().to_owned();
        let order = fields.next().unwrap().parse().unwrap();
        let mut pair = || std::array::from_fn(|_| fields.next().unwrap().parse().unwrap());
        let query = Self {
            id,
            family,
            op,
            order,
            a: pair(),
            b: pair(),
            expected: pair(),
        };
        assert!(fields.next().is_none());
        query
    }

    fn execute(&self, index: &succinct::Relation, w: &mut Work) -> [u64; 2] {
        let order = ORDERS[self.order];
        let mut n = 0;
        let mut hash = 0u64;
        let mut add = |x: u64| {
            hash = hash.rotate_left(7).wrapping_add(x);
            n += 1;
            true
        };
        match self.op.as_str() {
            "count" => {
                return [
                    index.intersect_count((order, self.a), (order, self.b), w),
                    0,
                ]
            }
            "join" => index.intersect((order, self.a), (order, self.b), w, &mut add),
            "scan" => index.visit(order, &self.a, 0, None, w, &mut |r| add(r[order[2]])),
            "seek" => {
                if let Some(row) = index.seek(order, &self.a, self.b[0], w) {
                    add(row[order[2]]);
                }
            }
            _ => panic!("unknown query"),
        }
        [n, hash]
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let input = std::fs::read(args.next().unwrap()).unwrap();
    let index = succinct::Relation::open(&input)
        .unwrap()
        .with_alignment("fork-merge");
    drop(input);
    let cases = std::fs::read_to_string(args.next().unwrap()).unwrap();
    let probes = cases
        .lines()
        .enumerate()
        .map(|(i, line)| Probe::parse(i, line))
        .collect::<Vec<_>>();
    let mut out = BufWriter::new(std::io::stdout().lock());
    writeln!(
        out,
        "id,family,op,order,cycle,n,fold,ns,reads,decoded,sorted,buffered"
    )
    .unwrap();
    for cycle in 0..=3 {
        for j in 0..probes.len() {
            let q = &probes[(j + cycle * 137) % probes.len()];
            let mut work = Work::default();
            let start = Instant::now();
            let [n, fold] = std::hint::black_box(q.execute(&index, &mut work));
            let ns = start.elapsed().as_nanos();
            assert_eq!([n, fold], q.expected, "probe {} {}", q.id, q.family);
            writeln!(
                out,
                "{},{},{},{},{cycle},{n},{fold},{ns},{},{},{},{}",
                q.id,
                q.family,
                q.op,
                q.order,
                work.read_bytes,
                work.decoded,
                work.sorted,
                work.buffered
            )
            .unwrap();
        }
    }
    out.flush().unwrap();
}
