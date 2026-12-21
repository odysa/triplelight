//! Pipe a strict native index to a streaming consumer. Optionally retain
//! exactly k ranks of the SPO stream, or regroup one leading key at a time.
#[path = "production-feed/groups.rs"]
mod groups;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    env,
    fs::File,
    io::{self, BufWriter, Write},
};
use triplelight_core::model::Perm;
use triplelight_storage::{DiskSnapshot, Snapshot};

fn invalid(msg: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, msg)
}

struct Ranks {
    total: u64,
    keep: u64,
    offset: u64,
}

impl Ranks {
    fn new(total: u64, keep: u64) -> io::Result<Self> {
        if keep > total {
            return Err(invalid("sample exceeds snapshot"));
        }
        Ok(Self {
            total,
            keep,
            offset: total / 2,
        })
    }

    // The number retained through row i is floor((i*k + floor(n/2))/n).
    // Subtract before adding to operate correctly right through u64::MAX.
    fn take(&mut self) -> bool {
        let gap = self.total - self.keep;
        if self.offset >= gap {
            self.offset -= gap;
            true
        } else {
            self.offset += self.keep;
            false
        }
    }
}

fn append(bytes: &mut Vec<u8>, key: [u64; 3]) {
    for id in key {
        bytes.extend_from_slice(&id.to_le_bytes());
    }
}

fn grouped(snapshot: &DiskSnapshot, order: &str, grant: usize) -> io::Result<()> {
    let (source, name) = match order {
        "sop" => (Perm::Spo, "spo"),
        "ops" => (Perm::Osp, "osp"),
        _ => return Err(invalid("only sop and ops permit regrouping")),
    };
    let total = snapshot.count(source, &[])?;
    let mut groups = groups::Groups::new(total, grant)?;
    let mut stream = BufWriter::with_capacity(1 << 20, io::stdout().lock());
    let (mut input, mut output) = (Sha256::new(), Sha256::new());
    let mut seen = 0;
    let mut sent = 0;
    let mut last = [0; 3];
    let mut incoming = Vec::with_capacity(4096 * 24);
    let mut outgoing = Vec::with_capacity(4096 * 24);
    let bill = {
        let mut emit = |key: [u64; 3]| -> io::Result<()> {
            if key <= last || key.contains(&0) || sent == total {
                return Err(invalid("invalid emitted order or length"));
            }
            last = key;
            sent += 1;
            append(&mut outgoing, key);
            if outgoing.len() == 4096 * 24 {
                stream.write_all(&outgoing)?;
                output.update(&outgoing);
                outgoing.clear();
            }
            Ok(())
        };
        for batch in snapshot.scan(source, &[]) {
            let batch = batch?;
            incoming.clear();
            for i in 0..batch.len() {
                if seen == total {
                    return Err(invalid("excess sibling row"));
                }
                let key = batch.cols.each_ref().map(|column| column[i].0);
                groups.push(key, &mut emit)?;
                append(&mut incoming, key);
                seen += 1;
            }
            input.update(&incoming);
        }
        groups.finish(&mut emit)?
    };
    if (seen, sent) != (total, total) {
        return Err(invalid("incomplete regrouped feed"));
    }
    stream.write_all(&outgoing)?;
    output.update(&outgoing);
    stream.flush()?;
    let receipt = json!({
        "schema":"native-regroup-v1", "order":order, "encoding":"u64le[3]",
        "rows":sent, "sha256":production::digest_hex(output),
        "source_order":name, "source_sha256":production::digest_hex(input),
        "regroup":bill,
    });
    eprintln!("{receipt}");
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = env::args_os().collect();
    if !matches!(args.len(), 3 | 5) {
        return Err(invalid(
            "usage: production-feed spo BASE [K SPO-SAMPLE] | pos|pso|osp BASE | sop|ops BASE --regroup BYTES",
        ));
    }
    let perm = match args[1].to_str() {
        Some("spo") => Perm::Spo,
        Some("pos") if args.len() == 3 => Perm::Pos,
        Some("osp") if args.len() == 3 => Perm::Osp,
        Some("pso") if args.len() == 3 => Perm::Pso,
        Some(order @ ("sop" | "ops")) if args.len() == 5 && args[3] == "--regroup" => {
            let grant = args[4]
                .to_str()
                .and_then(|s| s.parse().ok())
                .ok_or_else(|| invalid("invalid regroup grant"))?;
            return grouped(&DiskSnapshot::open(&args[2])?, order, grant);
        }
        _ => {
            return Err(invalid(
                "expected a physical order or sop|ops with --regroup BYTES",
            ));
        }
    };
    let snapshot = DiskSnapshot::open(&args[2])?;
    let total = snapshot.count(perm, &[])?;
    let keep = match args.get(3) {
        Some(n) => n
            .to_str()
            .and_then(|s| s.parse::<u64>().ok())
            .filter(|n| *n > 0)
            .ok_or_else(|| invalid("sample size must be positive"))?,
        None => 0,
    };
    let mut ranks = Ranks::new(total, keep)?;
    let mut sample = args
        .get(4)
        .map(File::create_new)
        .transpose()?
        .map(BufWriter::new);
    let mut stream = BufWriter::with_capacity(1 << 20, io::stdout().lock());
    let (mut seen, mut retained) = (0_u64, 0_u64);
    let (mut full, mut subset) = (Sha256::new(), Sha256::new());
    let mut last = None;
    let mut bytes = Vec::with_capacity(4096 * 24);
    let mut part = Vec::with_capacity(4096 * 24);
    for batch in snapshot.scan(perm, &[]) {
        let batch = batch?;
        bytes.clear();
        part.clear();
        for i in 0..batch.len() {
            let key = batch.cols.each_ref().map(|column| column[i].0);
            if seen == total || key.contains(&0) || last.is_some_and(|prev| prev >= key) {
                return Err(invalid("excess, zero or non-increasing native key"));
            }
            last = Some(key);
            let offset = bytes.len();
            append(&mut bytes, key);
            seen += 1;
            if ranks.take() {
                part.extend_from_slice(&bytes[offset..]);
                retained += 1;
            }
        }
        stream.write_all(&bytes)?;
        full.update(&bytes);
        if let Some(file) = &mut sample {
            file.write_all(&part)?;
            subset.update(&part);
        }
    }
    if (seen, retained) != (total, keep) {
        return Err(invalid("incomplete row count"));
    }
    stream.flush()?;
    let sample_sha = if let Some(mut file) = sample {
        file.flush()?;
        file.get_ref().sync_all()?;
        Some(production::digest_hex(subset))
    } else {
        None
    };
    let receipt = json!({
        "schema":"native-feed-v1", "order":args[1].to_str(), "encoding":"u64le[3]",
        "rows":seen, "sha256":production::digest_hex(full),
        "sample":retained, "sample_sha256":sample_sha
    });
    eprintln!("{receipt}");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::Ranks;

    #[test]
    fn exact_balanced_selection() {
        for n in 1..=128_u64 {
            for k in 0..=n {
                let mut ranks = Ranks::new(n, k).unwrap();
                let mut got = 0;
                for i in 1..=n {
                    got += u64::from(ranks.take());
                    assert_eq!(got, (i * k + n / 2) / n);
                }
            }
        }
        assert!(Ranks::new(0, 1).is_err());
        let mut huge = Ranks::new(u64::MAX, u64::MAX - 1).unwrap();
        assert!((0..=1024).all(|_| huge.take()));
    }
}
