//! Structural diagnostics on fixed synthetic PO-run shapes. Compile
//! with --cfg 'feature="footprint"'. No service clock is consulted.
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../mod.rs"]
pub mod radical;
use contract::{Index, Triple, Work, ORDERS};
use radical::{PredicateMode, Relation, Routing, Shape, Validation};
use std::collections::BTreeMap;

const N: usize = 1 << 14;
const Q: usize = 257;

fn input(case: &str) -> Vec<Triple> {
    let mut start = 0;
    let mut last = 0;
    let mut rows = Vec::with_capacity(N);
    for i in 0..N {
        let ordinal = match case {
            "one" => 0,
            "balanced" | "wide" => i / 1024,
            "uneven" => i.saturating_sub(N - 1024),
            "mixed" => i / 2,
            "aligned" => i / 512,
            "split" => 2 * (i / 512) + usize::from(i % 512 > 0),
            "distinct" => i,
            _ => unreachable!(),
        };
        if ordinal != last {
            start = i;
            last = ordinal;
        }
        let p = if case == "wide" {
            (u64::MAX / 15) * ordinal as u64
        } else {
            ordinal as u64
        };
        let s = ((i * 2053 + 47) % N) as u64;
        let o = (1u64 << 40) + 2 * (i - start) as u64;
        rows.push([s, p, o]);
    }
    rows.sort_unstable();
    rows
}

fn bundle(
    db: &Relation,
    kind: &str,
    rows: &[Triple],
    counts: &BTreeMap<u64, usize>,
    stride: usize,
    w: &mut Work,
) {
    for i in 0..Q {
        let [s, p, o] = rows[(i * stride + 193) % N];
        match kind {
            "select_p" => assert_eq!(db.count(ORDERS[3], &[p], w), counts[&p] as u64),
            "select_po" => assert_eq!(
                db.count(ORDERS[3], &[p, o + (i % 2) as u64], w),
                u64::from(i % 2 == 0)
            ),
            "subject" => assert_eq!(db.seek(ORDERS[0], &[s], 0, w), Some([s, p, o])),
            "object" => assert_eq!(db.seek(ORDERS[5], &[o], p, w), Some([s, p, o])),
            _ => unreachable!(),
        }
    }
}

fn main() {
    let stride = match std::env::args().nth(1).as_deref() {
        None | Some("periodic") => 8191,
        Some("spread") => 6353,
        _ => panic!("expected periodic or spread"),
    };
    println!("case\trequest\tphysical\tlabels\tpredicates\trange\tcatalog\timage\tdecode\tvalidate\tbundle\tqueries\tread\tdecoded\tsorted\tbuffered\trefs\tmiss32k\tmiss2m");
    for case in [
        "one", "balanced", "wide", "uneven", "mixed", "aligned", "split", "distinct",
    ] {
        let rows = input(case);
        let mut counts = BTreeMap::new();
        for &[_, p, _] in &rows {
            *counts.entry(p).or_default() += 1;
        }
        let k = counts.len();
        let y = counts.last_key_value().unwrap().0 - counts.first_key_value().unwrap().0;
        let mut outside = None;
        for requested in [
            PredicateMode::Flat,
            PredicateMode::Cuts,
            PredicateMode::Sampled,
            PredicateMode::Guarded,
        ] {
            let built = Relation::catalogued(&rows, Shape::Runs, Routing::Reverse, requested);
            let mut image = vec![];
            built.write(&mut image).unwrap();
            drop(built);
            let (db, receipt) = Relation::open_checked(&image, Validation::Ready).unwrap();
            let (layout, catalog) = requested.quote(N, k, y).unwrap();
            assert_eq!(layout, db.predicate_mode());
            assert_eq!(db.incidence_dimensions()[1], N);
            let common = image.len() as u64 - catalog;
            assert_eq!(*outside.get_or_insert(common), common);
            for kind in ["select_p", "select_po", "subject", "object"] {
                let (_, work, tables) =
                    db.cache_model(|w| bundle(&db, kind, &rows, &counts, stride, w));
                let cache = &tables[0];
                println!("{case}\t{requested:?}\t{layout:?}\t{N}\t{k}\t{y}\t{catalog}\t{}\t{}\t{}\t{kind}\t{Q}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
                    image.len(),receipt.decode_bytes,receipt.check_bytes,
                    work.read_bytes,work.decoded,work.sorted,work.buffered,cache.references,cache.misses_32k,cache.misses_2m);
            }
        }
    }
}
