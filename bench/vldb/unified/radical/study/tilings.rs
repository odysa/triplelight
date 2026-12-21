//! Structural comparison without a timing-based selector. Each process
//! builds and opens one index, then verifies six complete sorted scans.
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../mod.rs"]
pub mod radical;
mod triples;
use contract::{Index, Triple, Work, ORDERS};
use radical::{Cover, Probe, Relation, Routing, Workload};
use std::io;

const PRICE: u32 = 3;

fn demand(rank: usize) -> u32 {
    if rank / 4 % 3 == 0 {
        5
    } else {
        1
    }
}

fn run(mut rows: Vec<Triple>, layout: &str) -> io::Result<()> {
    assert!(rows.is_sorted());
    rows.dedup();
    let mut subjects: Vec<_> = rows.iter().map(|r| r[0]).collect();
    subjects.dedup();
    let mut keys: Vec<_> = rows.iter().map(|r| [r[1], r[2]]).collect();
    keys.sort_unstable();
    keys.dedup();
    let outgoing: Vec<_> = subjects
        .into_iter()
        .enumerate()
        .map(|(i, key)| Probe {
            key,
            low: [0, 0],
            high: None,
            weight: demand(i),
        })
        .collect();
    let incoming: Vec<_> = keys
        .into_iter()
        .enumerate()
        .map(|(i, key)| Probe {
            key,
            low: 0,
            high: None,
            weight: demand(i),
        })
        .collect();
    let f = Workload::Subjects(&outgoing);
    let r = Workload::Labels(&incoming);
    let route = Routing::Reverse;
    let (db, g) = match layout {
        "vertical" => Relation::audited_rectangles(&rows, Cover::Vertical, route),
        "horizontal" => Relation::audited_rectangles(&rows, Cover::Horizontal, route),
        "minimum" => Relation::audited_rectangles(&rows, Cover::Minimum, route),
        "subject" => Relation::weighted_rectangles(&rows, route, PRICE, f),
        "label" => Relation::weighted_rectangles(&rows, route, PRICE, r),
        _ => return Err(io::Error::other("unknown layout")),
    };
    let mut image = Vec::new();
    db.write(&mut image)?;
    let size = db.size();
    assert_eq!(
        image.len() as u64,
        size.payload + size.navigation + size.replicas + size.framing
    );
    drop(db);
    let db = Relation::open(&image)?;
    assert_eq!(size, db.size());
    println!(
        "n={} subjects={} labels={} bytes={} payload={} nav={} replicas={} framing={}",
        rows.len(),
        outgoing.len(),
        incoming.len(),
        image.len(),
        size.payload,
        size.navigation,
        size.replicas,
        size.framing
    );
    drop(image);
    println!(
        "runs={} tiles={} v={} h={} conflicts={} nodes={} arcs={} flow={} phases={} savings={}",
        g.runs,
        g.incidences,
        g.vertical_chords,
        g.horizontal_chords,
        g.conflicts,
        g.nodes,
        g.links,
        g.flow,
        g.phases,
        g.savings
    );
    let mut forward = Work::default();
    let mut reverse = Work::default();
    let touches = db.weighted_touches(f, &mut forward).unwrap();
    let incoming_count = db.weighted_touches(r, &mut reverse).unwrap();
    assert_eq!(forward.decoded + reverse.decoded, 0);
    let overhead = u128::from(PRICE) * g.incidences as u128;
    println!("price={PRICE} outgoing={touches} incoming={incoming_count} f_cost={} r_cost={} f_read={} r_read={}",
        overhead+touches,overhead+incoming_count,forward.read_bytes,reverse.read_bytes);
    for order in ORDERS {
        rows.sort_unstable_by_key(|row| order.map(|i| row[i]));
        let mut oracle = rows.iter();
        let mut work = Work::default();
        db.visit(order, &[], 0, None, &mut work, &mut |row| {
            assert_eq!(oracle.next(), Some(&row));
            true
        });
        assert!(oracle.next().is_none());
        assert_eq!(work.decoded, rows.len() as u64);
    }
    println!("verified=6");
    Ok(())
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [layout, graph, input] = args.as_slice() else {
        return Err(io::Error::other("LAYOUT GRAPH N | LAYOUT file SPO.bin"));
    };
    run(triples::load(graph, input)?, layout)
}
