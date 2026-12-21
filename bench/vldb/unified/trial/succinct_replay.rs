//! Independently compare an unsigned succinct image with physical ordered u64le triples.
//! Build in a pinned trial tree with the D reader revision from the registration.
#[path = "../contract.rs"]
pub mod contract;
#[path = "../succinct/mod.rs"]
pub mod succinct;

use contract::{Index, Order, Triple, Work, ORDERS};
use std::fs::File;
use std::io::{self, BufReader, Read};
use std::time::Instant;

const NAMES: [&str; 6] = ["spo", "sop", "pso", "pos", "osp", "ops"];

fn invalid(why: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, why)
}

/// A full scan must be a strict set and equal the source including EOF.  A short
/// stream or an early decoder return is an error, even at an ID boundary.
fn compare(
    source: &mut dyn Read,
    count: u64,
    order: Order,
    visit: impl FnOnce(&mut dyn FnMut(Triple) -> bool),
) -> io::Result<()> {
    let mut previous = None;
    let mut seen = 0u64;
    let mut error = None;
    let mut check = |row: Triple| {
        let key = order.map(|field| row[field]);
        if seen == count || previous.is_some_and(|last| last >= key) {
            return Err(invalid("output not strictly ordered or too many rows"));
        }
        let mut buf = [0u8; 24];
        source.read_exact(&mut buf)?;
        if key
            .into_iter()
            .zip(buf.chunks_exact(8))
            .any(|(v, bytes)| v.to_le_bytes() != bytes)
        {
            return Err(invalid("physical source differs from decoded row"));
        }
        seen += 1;
        previous = Some(key);
        Ok(())
    };
    visit(&mut |row| {
        if error.is_none() {
            error = check(row).err();
        }
        error.is_none()
    });
    if let Some(e) = error {
        return Err(io::Error::new(e.kind(), format!("row {seen}: {e}")));
    }
    let eof = loop {
        match source.read(&mut [0]) {
            Ok(n) => break n == 0,
            Err(err) if err.kind() == io::ErrorKind::Interrupted => continue,
            Err(err) => return Err(err),
        }
    };
    if seen != count || !eof {
        return Err(invalid("incomplete scan or trailing input"));
    }
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [name, path, n, bytes] = args.as_slice() else {
        return Err(invalid(
            "expected ORDER IMAGE DISTINCT GRANT_BYTES and a physical input on stdin",
        ));
    };
    let idx = NAMES
        .iter()
        .position(|s| s == name)
        .ok_or_else(|| invalid("bad order"))?;
    let count = n
        .parse()
        .map_err(|_| invalid("expected distinct row count"))?;
    let grant = bytes
        .parse()
        .map_err(|_| invalid("expected grant in bytes"))?;
    let start = Instant::now();
    let mut raw = File::open(path)?;
    let len = usize::try_from(raw.metadata()?.len()).map_err(|_| invalid("image length"))?;
    let db = succinct::Relation::open_reader(&mut raw, len, grant)?;
    let open_ns = start.elapsed().as_nanos();
    let mut input = BufReader::with_capacity(1 << 20, io::stdin().lock());
    let mut work = Work::default();
    let scan = Instant::now();
    compare(&mut input, count, ORDERS[idx], |emit| {
        db.visit(ORDERS[idx], &[], 0, None, &mut work, emit)
    })?;
    let scan_ns = scan.elapsed().as_nanos();
    println!(
        "verified=1 order={} rows={count} bytes={len} grant={grant} open_ns={open_ns} scan_ns={scan_ns} read_bytes={} decoded={} sorted={} buffered={}",
        idx, work.read_bytes, work.decoded, work.sorted, work.buffered,
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(order: Order, rows: &[Triple], input: &[u8], n: u64) -> io::Result<()> {
        compare(&mut &input[..], n, order, |emit| {
            for row in rows {
                if !emit(*row) {
                    break;
                }
            }
        })
    }

    fn wire(rows: &[Triple], order: Order) -> Vec<u8> {
        let mut out = Vec::new();
        for row in rows {
            for k in order {
                out.extend_from_slice(&row[k].to_le_bytes());
            }
        }
        out
    }

    #[test]
    fn exact_physical_not_canonical_with_bad_orders_and_duplicates() {
        for order in ORDERS {
            let mut rows = [[0, 2, u64::MAX], [1, 0, 7], [2, 3, 1], [u64::MAX, 0, 7]];
            rows.sort_by_key(|row| order.map(|i| row[i]));
            let physical = wire(&rows, order);
            run(order, &rows, &physical, 4).unwrap();
            for cut in 0..physical.len() {
                assert!(run(order, &rows, &physical[..cut], 4).is_err());
            }
            for i in 0..physical.len() {
                let mut wrong = physical.clone();
                wrong[i] ^= 1;
                assert!(run(order, &rows, &wrong, 4).is_err());
            }
            assert!(run(order, &rows, &physical, 3).is_err());
            assert!(run(order, &rows, &physical, 5).is_err());
            assert!(run(order, &rows[..3], &physical, 3).is_err());
            let mut extra = physical.clone();
            extra.push(0);
            assert!(run(order, &rows, &extra, 4).is_err());
            rows.swap(0, 1);
            assert!(run(order, &rows, &wire(&rows, order), 4).is_err());
            rows[0] = rows[1];
            assert!(run(order, &rows, &wire(&rows, order), 4).is_err());
            run(order, &[], &[], 0).unwrap();
        }
    }
}
