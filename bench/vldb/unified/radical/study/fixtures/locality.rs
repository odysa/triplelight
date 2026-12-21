//! Compare two serialized incidence routers. The feature observes packed
//! references, never hardware misses. The expected permutation is rebuilt
//! from physical triples by sorting their dense owner ranks into label runs.
#[path = "../../../contract.rs"]
pub mod contract;
#[path = "../../mod.rs"]
pub mod radical;
#[path = "../triples.rs"]
mod triples;

use contract::{Index, Triple, Work, ORDERS};
use radical::{Lines, Relation};
use std::{fs, io};

const SAMPLES: usize = 512;
const CAP: usize = 65_536;

fn load(route: &str, rows: &[Triple], path: &str) -> io::Result<Relation> {
    if route == "image" {
        return Relation::open(&fs::read(path)?);
    }
    let mut scratch = fs::OpenOptions::new()
        .create_new(true)
        .read(true)
        .write(true)
        .open(path)?;
    let reader = rows.iter().copied().map(Ok);
    let (db, w) = match route {
        "grid" => Relation::streamed_grid(reader, &mut scratch, CAP, true)?,
        "carry" => Relation::streamed(reader, &mut scratch, CAP, true)?,
        _ => return Err(io::Error::other("expected grid, carry, or image")),
    };
    assert_eq!(w.giant_stars, 0);
    assert_eq!(w.spill_bytes, 24 * w.tokens as u64);
    assert_eq!(w.spill_bytes, scratch.metadata()?.len());
    println!(
        "subjects={} extensions={} patches={} batches={} spill={}",
        w.subjects, w.extensions, w.patched_slots, w.batches, w.spill_bytes
    );
    drop(scratch);
    fs::remove_file(path)?;
    let mut image = Vec::new();
    db.write(&mut image)?;
    drop(db);
    let reopened = Relation::open(&image)?;
    assert_eq!(image.len() as u64, bytes(&reopened));
    Ok(reopened)
}
fn bytes(db: &Relation) -> u64 {
    let sz = db.size();
    sz.payload + sz.navigation + sz.replicas + sz.framing
}

fn distribution(tag: &str, mut points: Vec<u64>) {
    points.sort_unstable();
    let n = points.len();
    let p = |q: usize| points[(n * q).div_ceil(100) - 1];
    println!(
        "{tag}_sum={} {tag}_p50={} {tag}_p95={} {tag}_p99={} {tag}_max={}",
        points.iter().sum::<u64>(),
        p(50),
        p(95),
        p(99),
        points[n - 1]
    );
}
fn sample(tag: &str, count: usize, mut probe: impl FnMut(usize) -> (Work, Lines)) {
    let n = count.min(SAMPLES);
    let mut fields: [Vec<u64>; 5] = std::array::from_fn(|_| Vec::with_capacity(n));
    for k in 0..n {
        let (work, line) = probe(k * count / n);
        for (v, x) in fields.iter_mut().zip([
            work.read_bytes,
            line.wire64,
            line.wire4096,
            line.heap64,
            line.heap4096,
        ]) {
            v.push(x);
        }
    }
    for (field, points) in ["read", "wire64", "wire4096", "live64", "live4096"]
        .iter()
        .zip(fields)
    {
        distribution(&format!("{tag}_{field}"), points);
    }
}

// Convert canonical rows to (P, O, subject rank), then compact maximal
// runs to (first, reverse last, label rank) in the same buffer.
fn incidence(rows: &[Triple], db: &Relation) {
    let mut runs = Vec::with_capacity(rows.len());
    for (rank, group) in rows.chunk_by(|a, b| a[0] == b[0]).enumerate() {
        runs.extend(group.iter().map(|&[_, p, o]| [p, o, rank as u64]));
    }
    runs.sort_unstable();
    let mut labels = 0;
    let mut count = 0;
    let mut begin = 0;
    while begin < runs.len() {
        let [p, o, first] = runs[begin];
        let mut last = first;
        let mut end = begin + 1;
        while end < runs.len() && runs[end] == [p, o, last + 1] {
            last += 1;
            end += 1;
        }
        runs[count] = [first, !last, labels];
        count += 1;
        if end == runs.len() || runs[end][..2] != [p, o] {
            labels += 1;
        }
        begin = end;
    }
    runs.truncate(count);
    runs.sort_unstable();
    sample("slot", count, |i| {
        let (got, w, lines) = db.footprint(|w| db.incidence_probe(false, i, w));
        assert_eq!(got as u64, runs[i][2]);
        (w, lines)
    });
    let mut heads = 0;
    for group in runs.chunk_by_mut(|a, b| a[..2] == b[..2]) {
        for row in group {
            *row = [row[2], heads, 0];
        }
        heads += 1;
    }
    assert_eq!(
        db.incidence_dimensions(),
        [heads as usize, labels as usize, count]
    );
    runs.sort_unstable();
    sample("post", count, |i| {
        let (got, w, lines) = db.footprint(|w| db.incidence_probe(true, i, w));
        assert_eq!(got as u64, runs[i][1]);
        (w, lines)
    });
    let sz = db.size();
    println!("heads={heads} labels={labels} tokens={count} n={} bytes={} payload={} nav={} replicas={} framing={} probes={} seeks={}", rows.len(),bytes(db),sz.payload,sz.navigation,sz.replicas,sz.framing,count.min(SAMPLES),rows.len().min(SAMPLES));
}

fn check(mut rows: Vec<Triple>, db: &Relation) {
    assert!(!rows.is_empty());
    incidence(&rows, db);
    for (i, order) in ORDERS.iter().enumerate() {
        sample(&format!("seek{i}"), rows.len(), |k| {
            let row = rows[k];
            let [a, b, lo] = order.map(|j| row[j]);
            let (answer, w, lines) = db.footprint(|w| db.seek(*order, &[a, b], lo, w));
            assert_eq!(answer, Some(row));
            (w, lines)
        });
    }
    let scans = if rows.len() > 1_000_000 {
        1
    } else {
        ORDERS.len()
    };
    for (i, &order) in ORDERS[..scans].iter().enumerate() {
        if i != 0 {
            rows.sort_unstable_by_key(|r| order.map(|j| r[j]));
        }
        let mut seq = rows.iter();
        let mut w = Work::default();
        db.visit(order, &[], 0, None, &mut w, &mut |r| {
            assert_eq!(seq.next(), Some(&r));
            true
        });
        assert_eq!(seq.next(), None);
        assert_eq!(w.decoded, rows.len() as u64);
        println!(
            "scan{i}={} sort{i}={} buffer{i}={}",
            w.read_bytes, w.sorted, w.buffered
        );
    }
    println!("verified={scans}");
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [route, shape, input, path] = args.as_slice() else {
        return Err(io::Error::other(
            "carry|grid|image SHAPE|file N|SPO SPILL|IMAGE",
        ));
    };
    let mut rows = triples::load(shape, input)?;
    assert!(rows.is_sorted());
    rows.dedup();
    let db = load(route, &rows, path)?;
    check(rows, &db);
    Ok(())
}
