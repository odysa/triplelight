//! Standalone verification of simultaneous interval pages.
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../../operations.rs"]
pub mod operations;
#[path = "../grammar/separable/mod.rs"]
pub mod separable;
#[path = "../../verify.rs"]
pub mod verify;

use contract::{Index, Order, Triple, Work, ORDERS};
use separable::{Encoding, Policy, Relation};
use std::fs::{read, File};
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};

fn source(file: File) -> impl Iterator<Item = io::Result<Triple>> {
    let mut stream = BufReader::new(file);
    std::iter::from_fn(move || match stream.fill_buf() {
        Ok([]) => None,
        Err(e) => Some(Err(e)),
        Ok(_) => {
            let mut bytes = [0; 24];
            Some(stream.read_exact(&mut bytes).map(|()| {
                std::array::from_fn(|k| {
                    u64::from_le_bytes(bytes[8 * k..8 * k + 8].try_into().unwrap())
                })
            }))
        }
    })
}

fn build(policy: &str, path: &str, target: &str) -> io::Result<()> {
    let mode = match policy {
        "greedy" => Policy::Greedy,
        "pairs" => Policy::Pairs,
        "points" => Policy::Points,
        "anchors" => Policy::Projected(Encoding::Anchors),
        "optimal" => Policy::Projected(Encoding::Optimal),
        "leading" => Policy::Leading(Encoding::Frame),
        "leading-anchors" => Policy::Leading(Encoding::Anchors),
        "leading-optimal" => Policy::Leading(Encoding::Optimal),
        _ => panic!("unknown policy"),
    };
    let rows = source(File::open(path)?);
    let mut out = BufWriter::new(File::create_new(target)?);
    let report = separable::write_sorted(rows, mode, &mut out)?;
    out.flush()?;
    out.get_ref().sync_all()?;
    assert_eq!(out.get_ref().metadata()?.len(), report.bytes());
    report.describe();
    Ok(())
}

fn open(path: &str, verify_bytes: bool) -> io::Result<Relation> {
    let bytes = read(path)?;
    let (index, stats) = Relation::audited(&bytes)?;
    assert_eq!(stats.bytes(), bytes.len() as u64);
    if verify_bytes {
        let mut reissued = Vec::with_capacity(bytes.len());
        index.write(&mut reissued)?;
        assert_eq!(bytes, reissued);
    }
    stats.describe();
    Ok(index)
}

fn record(kind: &str, number: usize, n: usize, w: Work) {
    println!(
        "{kind}{number} rows={n} read_bytes={} decoded={} sorted={} buffered={}",
        w.read_bytes, w.decoded, w.sorted, w.buffered
    );
}

fn stream(index: &Relation, order: Order, head: &[u64], expected: &[Triple]) -> Work {
    let mut w = Work::default();
    let mut remaining = expected.iter();
    index.visit(order, head, 0, None, &mut w, &mut |t| {
        assert_eq!(remaining.next(), Some(&t));
        true
    });
    assert_eq!(remaining.len(), 0);
    assert_eq!(w.decoded, expected.len() as u64);
    w
}

fn widest_tail(index: &Relation, order: Order, group: &[Triple], number: usize) {
    let head = [group[0][order[0]], group[0][order[1]]];
    let size = group.len();
    let direct = stream(index, order, &head, group);
    assert_eq!(direct.sorted + direct.buffered, 0);
    record("tail", number, size, direct);
    let mut w = Work::default();
    assert_eq!(index.count(order, &head, &mut w), size as u64);
    for offset in [0, size / 2, size - 1] {
        let triple = group[offset];
        let key = order.map(|axis| triple[axis]);
        assert_eq!(index.seek(order, &head, key[2], &mut w), Some(triple));
        assert_eq!(index.count(order, &key, &mut w), 1);
    }
    let q = (order, head);
    assert_eq!(index.intersect_count(q, q, &mut w), size as u64);
    assert_eq!(w.decoded, 3);
    assert_eq!(w.buffered + w.sorted, 0);
    record("probe", number, size, w);
}

fn windows(index: &Relation, order: Order, sorted: &[Triple], number: usize) {
    let n = sorted.len();
    let mut w = Work::default();
    let mut sum = 0;
    for (which, (a, b)) in [(0, n - 1), (n / 8, n * 3 / 4), (n / 2, n / 2)]
        .into_iter()
        .enumerate()
    {
        let lo = std::array::from_fn(|k| sorted[a][k].min(sorted[b][k]));
        let hi = std::array::from_fn(|k| sorted[a][k].max(sorted[b][k]));
        let expected = sorted
            .iter()
            .filter(|r| (0..3).all(|k| lo[k] <= r[k] && r[k] <= hi[k]))
            .count();
        assert_eq!(index.count_box(lo, hi, &mut w), expected as u64);
        sum += expected;
        let left = lo[order[0]];
        let end = hi[order[0]].checked_add(1);
        let first = sorted.partition_point(|r| r[order[0]] < left);
        let stop = sorted.partition_point(|r| r[order[0]] <= hi[order[0]]);
        let mut pos = first;
        let mut reading = Work::default();
        index.visit(order, &[], left, end, &mut reading, &mut |r| {
            assert_eq!(r, sorted[pos]);
            pos += 1;
            pos - first < 7
        });
        assert_eq!(pos - first, (stop - first).min(7));
        record("limit", number * 3 + which, pos - first, reading);
    }
    assert_eq!(w.decoded + w.sorted + w.buffered, 0);
    record("boxes", number, sum, w);
}

fn check(path: &str, image: &str, stable: bool) -> io::Result<()> {
    let mut index = open(image, true)?;
    if stable {
        let [rows, two, one, header] = Relation::cursor_sizes();
        println!("cursors rows={rows} two={two} one={one} header={header}");
        index = index.stable_heads();
    }
    let mut rows = source(File::open(path)?).collect::<io::Result<Vec<_>>>()?;
    assert!(rows.is_sorted());
    rows.dedup();
    for (i, order) in ORDERS.into_iter().enumerate() {
        rows.sort_unstable_by_key(|row| order.map(|axis| row[axis]));
        let work = stream(&index, order, &[], &rows);
        record("order", i, rows.len(), work);
        if rows.is_empty() {
            continue;
        }
        let pair = |t: &Triple| [t[order[0]], t[order[1]]];
        let group = rows
            .chunk_by(|a, b| pair(a) == pair(b))
            .reduce(|x, y| if y.len() > x.len() { y } else { x })
            .unwrap();
        widest_tail(&index, order, group, i);
        windows(&index, order, &rows, i);
    }
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [] => println!("{}", verify::verify::<Relation>()),
        [cmd, mode, file, image] if cmd == "build" => build(mode, file, image)?,
        [cmd, image] if cmd == "open" => {
            open(image, false)?;
        }
        [cmd, file, image] if cmd == "check" || cmd == "check-stable" => {
            check(file, image, cmd == "check-stable")?
        }
        _ => panic!(
            "expected no arguments, build MODE SPO IMAGE, open IMAGE or check[-stable] SPO IMAGE"
        ),
    }
    Ok(())
}
