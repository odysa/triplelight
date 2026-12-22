//! Same fold and ordered SHA-256 sink as unified/trial/query.rs. This
//! standalone driver accepts only unbounded scans and one-key prefixes.
//! sha2 is linked into the verifier only.
#[path = "../contract.rs"]
pub mod contract;
#[path = "mod.rs"]
pub mod succinct;

use contract::{Index, Work, ORDERS};
use sha2::{Digest, Sha256};
use std::time::Instant;

fn run<const PROOF: bool>(index: &succinct::Relation, spec: &str) {
    // The optional /N requests exactly the first N rows of this order.
    // Bounded observations are kept distinct from complete order proofs.
    let (spec, limit) = spec
        .split_once('/')
        .map_or((spec, u64::MAX), |(q, n)| (q, n.parse().unwrap()));
    assert!(limit > 0);
    let mut fields = spec.split(':');
    let slot = fields.next().unwrap();
    let order: usize = fields.next().unwrap().parse().unwrap();
    let prefix: Vec<u64> = fields.map(|s| s.parse().unwrap()).collect();
    assert!(prefix.len() <= 1);
    let mut work = Work::default();
    let mut hash = Sha256::new();
    let mut fold = 0u64;
    let mut rows = 0;
    let start = Instant::now();
    index.visit(ORDERS[order], &prefix, 0, None, &mut work, &mut |row| {
        rows += 1;
        for v in row {
            fold = fold.rotate_left(7).wrapping_add(v);
            if PROOF {
                hash.update(v.to_le_bytes());
            }
        }
        rows < limit
    });
    std::hint::black_box((&hash, fold, rows));
    let ns = start.elapsed().as_nanos();
    let sha = if PROOF {
        use std::fmt::Write;
        let mut text = String::new();
        for byte in hash.finalize() {
            write!(&mut text, "{byte:02x}").unwrap();
        }
        text
    } else {
        String::new()
    };
    #[cfg(feature = "frontier_trace")]
    let receipt = succinct::Relation::take_frontier()
        .into_iter()
        .map(|n| format!(",{n}"))
        .collect::<String>();
    #[cfg(not(feature = "frontier_trace"))]
    let receipt = "";
    println!(
        "{slot},{order},{rows},{fold},{sha},{ns},{},{},{},{}{receipt}",
        work.decoded, work.read_bytes, work.sorted, work.buffered
    );
}

fn main() {
    let mut args = std::env::args().skip(1);
    let index = succinct::Relation::open(&std::fs::read(args.next().unwrap()).unwrap()).unwrap();
    let proof = match args.next().as_deref() {
        Some("proof") => true,
        Some("timed") => false,
        _ => panic!("proof or timed"),
    };
    #[cfg(feature = "frontier_trace")]
    let fields = ",touched,scalar_groups,started,probed,seeded,direct,declined,peak_bytes,groups,support_bytes,board_subjects,residuals,board_bytes,window_plans,plan_reads,windows,loaded,consumed,retained,largest,denied,read_floor,deferred,load_reads,load_bound,recovered,refused,headroom";
    #[cfg(not(feature = "frontier_trace"))]
    let fields = "";
    println!("slot,order,rows,fold,sha256,ns,decoded,read_bytes,sorted,buffered{fields}");
    for spec in args {
        if proof {
            run::<true>(&index, &spec);
        } else {
            run::<false>(&index, &spec);
        }
    }
}
