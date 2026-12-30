//! One real RDFIDX05 file per invocation, followed by uncached native readback.
//! Input is the immutable dictionary plus graph.seg, verified by the controller.
use sha2::{Digest, Sha256};
use std::{
    env,
    fs::{File, OpenOptions},
    io::{self, BufWriter, Write},
    path::Path,
};
use triplelight::{
    model::{Perm, TermId, TripleBatch},
    storage::{
        DiskSnapshot, IncidenceSnapshot, Snapshot,
        disk_index::{self, DiskIndex},
    },
};

const MAX_FILE: u64 = 13 << 30;
const CHUNK: u64 = 65_536;
const ORDERS: [&str; 6] = ["spo", "sop", "pso", "pos", "osp", "ops"];

fn check(ok: bool, message: &'static str) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::other(message))
    }
}

fn hex(input: &[u8]) -> String {
    use std::fmt::Write;
    let mut s = String::with_capacity(input.len() * 2);
    for byte in input {
        write!(s, "{byte:02x}").unwrap();
    }
    s
}

struct Limit {
    file: File,
    bytes: u64,
}

impl Write for Limit {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        check(
            input.len() as u64 <= MAX_FILE - self.bytes,
            "order file exceeds cap",
        )?;
        let written = self.file.write(input)?;
        self.bytes += written as u64;
        Ok(written)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()
    }
}

// Hash exactly the little-endian physical triples in registry order.
// Keep hash updates out of the inner row loop by buffering one batch.
struct Stream {
    sha: Sha256,
    bytes: Vec<u8>,
    rows: u64,
}

impl Stream {
    fn new() -> Self {
        Self {
            sha: Sha256::new(),
            bytes: Vec::new(),
            rows: 0,
        }
    }

    fn absorb(&mut self, batch: &TripleBatch) -> io::Result<()> {
        let len = batch.len();
        check(
            len > 0 && batch.cols.iter().all(|col| col.len() == len),
            "misaligned row batch",
        )?;
        self.bytes.clear();
        self.bytes.reserve(len * 24);
        for i in 0..len {
            for col in &batch.cols {
                self.bytes.extend_from_slice(&col[i].0.to_le_bytes());
            }
        }
        self.rows += len as u64;
        self.sha.update(&self.bytes);
        Ok(())
    }

    fn finish(self, count: u64) -> io::Result<String> {
        check(self.rows == count, "row count mismatch")?;
        Ok(hex(&self.sha.finalize()))
    }
}

fn write_order(
    db: &IncidenceSnapshot,
    perm: Perm,
    count: u64,
    path: &Path,
) -> io::Result<(u64, String)> {
    check(db.count(perm, &[])? == count, "wrong source size")?;
    let file = OpenOptions::new().write(true).create_new(true).open(path)?;
    let mut out = BufWriter::with_capacity(1 << 20, Limit { file, bytes: 0 });
    let mut hash = Stream::new();
    let mut input = db.scan(perm, &[]);
    let mut batch = TripleBatch::default();
    let mut at = 0;
    let rows = std::iter::from_fn(|| {
        if at == batch.len() {
            batch = match input.next()? {
                Ok(rows) => rows,
                Err(e) => return Some(Err(e)),
            };
            if let Err(e) = hash.absorb(&batch) {
                return Some(Err(e));
            }
            at = 0;
        }
        let row: [TermId; 3] = std::array::from_fn(|col| batch.cols[col][at]);
        at += 1;
        Some(Ok(row))
    });
    // Native writer checks each row for zero IDs, strict order and uniqueness,
    // verifies exact EOF and writes the entire block directory and footer.
    disk_index::write_index_stream(&mut out, count, rows)?;
    out.flush()?;
    out.get_ref().file.sync_all()?;
    let size = out.get_ref().bytes;
    check(
        out.get_ref().file.metadata()?.len() == size,
        "short persisted file",
    )?;
    Ok((size, hash.finish(count)?))
}

fn read_order(path: &Path, count: u64) -> io::Result<(String, String)> {
    let index = DiskIndex::<3>::open(path)?;
    check(index.len() == count, "reopened file has wrong count")?;
    let mut hash = Stream::new();
    let mut batch = TripleBatch::default();
    let mut start = 0;
    while start < count {
        let end = (start + CHUNK).min(count);
        for col in &mut batch.cols {
            col.clear();
        }
        index.scan_range_into_uncached(start, end, &mut batch.cols)?;
        check(batch.len() as u64 == end - start, "short native read")?;
        hash.absorb(&batch)?;
        start = end;
    }
    Ok((hash.finish(count)?, hex(&index.identity())))
}

fn main() -> io::Result<()> {
    let args: Vec<String> = env::args().collect();
    disk_index::set_cache_budget_mb(16)?;
    if let [_, command, directory] = args.as_slice()
        && command == "verify-tiny"
    {
        let db = DiskSnapshot::open(directory)?;
        for (name, perm) in ORDERS.into_iter().zip(Perm::ALL) {
            let mut stream = Stream::new();
            for batch in db.scan(perm, &[]) {
                stream.absorb(&batch?)?;
            }
            println!("{name}\t{}", stream.finish(218)?);
        }
        return Ok(());
    }
    let [_, source, name, rows] = args.as_slice() else {
        return Err(io::Error::other("expected IMAGE ORDER ROWS"));
    };
    let i = ORDERS
        .iter()
        .position(|s| *s == name.as_str())
        .ok_or_else(|| io::Error::other("bad order"))?;
    let count = match rows.as_str() {
        "218" => 218,
        "1253567798" => 1_253_567_798,
        _ => return Err(io::Error::other("bad graph size")),
    };
    let path = Path::new(name);
    let (size, input) = {
        let db = IncidenceSnapshot::open(source)?;
        write_order(&db, Perm::ALL[i], count, path)?
    };
    let (output, identity) = read_order(path, count)?;
    check(input == output, "source and native readback disagree")?;
    println!("{name}\t{count}\t{size}\t{input}\t{output}\t{identity}");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finite_stream() {
        let mut rows = TripleBatch::default();
        let mut expected = Vec::new();
        let mut hash = Stream::new();
        assert!(hash.absorb(&rows).is_err());
        for row in [[1u64, 2, 0x10000000000000ff], [2, 3, 9]] {
            for (col, value) in rows.cols.iter_mut().zip(row) {
                col.push(TermId(value));
                expected.extend_from_slice(&value.to_le_bytes());
            }
        }
        hash.absorb(&rows).unwrap();
        assert_eq!(hash.finish(2).unwrap(), hex(&Sha256::digest(&expected)));
        rows.cols[1].pop();
        assert!(Stream::new().absorb(&rows).is_err());
        assert!(Stream::new().finish(1).is_err());
    }

    #[test]
    fn native_writer_requires_full_order() {
        let row = [TermId(1), TermId(2), TermId(3)];
        let high = [TermId(2), TermId(1), TermId(3)];
        for (n, keys) in [
            (2, vec![row, row]),
            (2, vec![high, row]),
            (1, vec![[TermId(0); 3]]),
            (1, vec![row, high]),
            (2, vec![row]),
        ] {
            assert!(
                disk_index::write_index_stream(io::sink(), n, keys.into_iter().map(Ok)).is_err()
            );
        }
        let broken = vec![Ok(row), Err(io::Error::other("upstream"))];
        assert!(disk_index::write_index_stream(io::sink(), 1, broken.into_iter()).is_err());
    }
}
