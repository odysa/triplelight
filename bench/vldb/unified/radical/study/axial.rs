//! Local structural checks. Every traversal output is compared to
//! independently sorted SPO input. Only integer counters are emitted.
#[path = "../grammar/axial/mod.rs"]
pub mod axial;
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../flow.rs"]
mod flow;
#[path = "../../operations.rs"]
pub mod operations;
#[path = "../../verify.rs"]
pub mod verify;

use axial::{Policy, Relation};
use contract::{Index, Order, Triple, Work, ORDERS};
use std::fs::{read, File};
use std::io::{self, BufWriter, Write};

fn source(path: &str) -> io::Result<Vec<Triple>> {
    let data = read(path)?;
    assert_eq!(data.len() % 24, 0);
    let rows: Vec<Triple> = data
        .chunks_exact(24)
        .map(|record| {
            std::array::from_fn(|i| {
                u64::from_le_bytes(record[i * 8..i * 8 + 8].try_into().unwrap())
            })
        })
        .collect();
    assert!(rows.windows(2).all(|w| w[0] < w[1]));
    Ok(rows)
}

fn size(index: &Relation) -> u64 {
    index.describe();
    let s = index.size();
    println!(
        "size payload={} navigation={} framing={} replicas={}",
        s.payload, s.navigation, s.framing, s.replicas
    );
    s.payload + s.navigation + s.framing + s.replicas
}

fn build(mode: &str, raw: &str, image: &str) -> io::Result<()> {
    let policy = match mode {
        "literal" => Policy::Literal,
        "posting" => Policy::Posting,
        "single" => Policy::Single,
        "universal" => Policy::Universal,
        "scheduled" => Policy::Scheduled,
        _ => panic!("unknown grammar policy"),
    };
    let rows = source(raw)?;
    let (index, stats) = Relation::construct(&rows, policy);
    stats.report();
    let expected = size(&index);
    let mut out = BufWriter::new(File::create_new(image)?);
    index.write(&mut out)?;
    out.flush()?;
    out.get_ref().sync_all()?;
    assert_eq!(out.get_ref().metadata()?.len(), expected);
    Ok(())
}

fn reopen(path: &str, check_bytes: bool) -> io::Result<Relation> {
    let image = read(path)?;
    let index = Relation::open(&image)?;
    assert_eq!(size(&index), image.len() as u64);
    if check_bytes {
        let mut copy = Vec::with_capacity(image.len());
        index.write(&mut copy)?;
        assert!(image == copy);
    }
    Ok(index)
}

fn work(label: &str, number: usize, n: usize, w: Work) {
    println!(
        "{label}{number} rows={n} read_bytes={} decoded={} sorted={} buffered={}",
        w.read_bytes, w.decoded, w.sorted, w.buffered
    );
}

fn verify_order(index: &Relation, rows: &mut [Triple], order: Order, number: usize) {
    rows.sort_unstable_by_key(|t| order.map(|role| t[role]));
    let mut bill = Work::default();
    let mut emitted = 0;
    index.visit(order, &[], 0, None, &mut bill, &mut |next| {
        assert_eq!(next, rows[emitted]);
        emitted += 1;
        true
    });
    assert_eq!(emitted, rows.len());
    work("order", number, emitted, bill);

    let pair = |t: &Triple| [t[order[0]], t[order[1]]];
    let mut largest: &[Triple] = &[];
    for group in rows.chunk_by(|a, b| pair(a) == pair(b)) {
        if group.len() > largest.len() {
            largest = group;
        }
    }
    if largest.is_empty() {
        return;
    }
    let prefix = pair(&largest[0]);
    let mut tail_work = Work::default();
    let mut i = 0;
    index.visit(order, &prefix, 0, None, &mut tail_work, &mut |next| {
        assert_eq!(next, largest[i]);
        i += 1;
        true
    });
    assert_eq!(i, largest.len());
    work("tail", number, i, tail_work);

    let mut probes = Work::default();
    assert_eq!(index.count(order, &prefix, &mut probes), i as u64);
    for k in [0, i / 2, i - 1] {
        let row = largest[k];
        assert_eq!(
            index.seek(order, &prefix, row[order[2]], &mut probes),
            Some(row)
        );
        assert_eq!(index.count(order, &order.map(|r| row[r]), &mut probes), 1);
    }
    let key = (order, prefix);
    assert_eq!(index.intersect_count(key, key, &mut probes), i as u64);
    work("probe", number, i, probes);
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [] => println!("{}", verify::verify::<Relation>()),
        [cmd, mode, raw, image] if cmd == "build" => build(mode, raw, image)?,
        [cmd, image] if cmd == "open" => {
            reopen(image, false)?;
        }
        [cmd, raw, image] if cmd == "check" => {
            let check = reopen(image, true)?;
            let mut rows = source(raw)?;
            for (i, order) in ORDERS.into_iter().enumerate() {
                verify_order(&check, &mut rows, order, i);
            }
        }
        _ => panic!("expected no arguments, build MODE SPO IMAGE, open IMAGE or check SPO IMAGE"),
    }
    Ok(())
}
