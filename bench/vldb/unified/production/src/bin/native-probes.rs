//! A production baseline and a separate sequential oracle for the grid
//! probes. No sort or full answer buffer is needed by the reference:
//! fixing any two columns leaves the third ascending even in SPO order.
use serde_json::json;
use std::{
    fs,
    io::{self, BufRead, Read},
    time::Instant,
};
use triplelight_core::model::{Perm, TermId};
use triplelight_storage::{DiskSnapshot, Snapshot};

type Triple = [u64; 3];
const KINDS: [&str; 5] = ["hit", "miss", "pair", "unit", "seek"];

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

fn parse<const N: usize>(a: &[u8]) -> [u64; N] {
    std::array::from_fn(|i| u64::from_le_bytes(a[8 * i..8 * i + 8].try_into().unwrap()))
}

#[derive(Clone, Copy)]
struct Sample {
    hit: Triple,
    miss: Triple,
}

impl Sample {
    fn load(path: &str) -> io::Result<Vec<Self>> {
        let data = fs::read(path)?;
        let (rows, rest) = data.as_chunks::<32>();
        if rows.is_empty() || rows.len() > 64 || !rest.is_empty() {
            return Err(invalid("expected 1 to 64 complete probes"));
        }
        Ok(rows
            .iter()
            .map(|r| {
                let [s, p, o, m] = parse(r);
                Self {
                    hit: [s, p, o],
                    miss: [s, p, m],
                }
            })
            .collect())
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
struct Fold {
    count: u64,
    state: u64,
}

impl Fold {
    fn append(&mut self, value: u64) {
        self.state = (self.state ^ value)
            .rotate_left(23)
            .wrapping_mul(0x9e3779b97f4a7c15);
    }
    fn add(&mut self, row: Triple) {
        for value in row {
            self.append(value);
        }
        self.count += 1;
    }
    fn result(mut self) -> (u64, u64) {
        self.append(0);
        self.append(self.count);
        (self.count, self.state)
    }
}

#[derive(Default)]
struct Reference {
    pairs: [Fold; 3],
    first: [Fold; 3],
    hit: Fold,
    miss: Fold,
}

impl Reference {
    fn observe(&mut self, sample: Sample, row: Triple) {
        if sample.hit == row {
            self.hit.add(row);
        }
        if sample.miss == row {
            self.miss.add(row);
        }
        let [s, p, o] = sample.hit;
        let [x, y, z] = row;
        for (i, applies) in [p == y && o == z, s == x && o == z, s == x && p == y]
            .into_iter()
            .enumerate()
        {
            if applies {
                self.pairs[i].add(row);
                if self.first[i].count == 0 {
                    self.first[i].add(row);
                }
            }
        }
    }
    fn validate(&self) -> io::Result<()> {
        if self.hit.count != 1 || self.miss.count != 0 {
            return Err(invalid("anchor absent or negative probe present"));
        }
        Ok(())
    }
    fn request(&self, perm: Perm, kind: &str) -> Fold {
        let last = perm.order()[2];
        match kind {
            "hit" | "unit" => self.hit,
            "miss" => self.miss,
            "pair" => self.pairs[last],
            // Since the anchor exists, a seek on its second coordinate
            // returns the smallest third coordinate with that exact pair.
            "seek" => self.first[last],
            _ => unreachable!(),
        }
    }
}

fn truth(input: impl Read, samples: &[Sample], rows: u64) -> io::Result<Vec<Reference>> {
    let mut source = io::BufReader::with_capacity(24 * 4096, input);
    let mut reference: Vec<Reference> = samples.iter().map(|_| Reference::default()).collect();
    let mut prev = None;
    let mut buf = [0_u8; 24];
    for _ in 0..rows {
        source.read_exact(&mut buf)?;
        let row = parse::<3>(&buf);
        if prev.is_some_and(|last| row <= last) {
            return Err(invalid("not strict SPO"));
        }
        prev = Some(row);
        for (answer, &s) in reference.iter_mut().zip(samples) {
            answer.observe(s, row);
        }
    }
    if !source.fill_buf()?.is_empty() {
        return Err(invalid("excess input"));
    }
    for a in &reference {
        a.validate()?;
    }
    Ok(reference)
}

fn probe(snapshot: &DiskSnapshot, perm: Perm, sample: Sample, kind: &str) -> io::Result<Fold> {
    let order = perm.order();
    let wanted = if kind == "miss" {
        sample.miss
    } else {
        sample.hit
    };
    let key = order.map(|i| TermId(wanted[i]));
    let stream = match kind {
        "hit" | "miss" => snapshot.scan(perm, &key),
        "pair" => snapshot.scan(perm, &key[..2]),
        "unit" => snapshot.scan_from(perm, &key[..2], key[2]),
        "seek" => snapshot.scan_from(perm, &key[..1], key[1]),
        _ => unreachable!(),
    };
    let mut out = Fold::default();
    let mut prev = None;
    for batch in stream {
        let batch = batch?;
        for i in 0..batch.len() {
            let actual = batch.cols.each_ref().map(|col| col[i]);
            if kind == "unit" && actual[2] > key[2] {
                return Ok(out);
            }
            if prev.is_some_and(|last| actual <= last) {
                return Err(invalid("native order"));
            }
            prev = Some(actual);
            let mut row = [0; 3];
            for j in 0..3 {
                row[order[j]] = actual[j].0;
            }
            out.add(row);
            if kind == "seek" {
                return Ok(out);
            }
        }
    }
    Ok(out)
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [mode, trace, source] = args.as_slice() else {
        return Err(invalid("expected truth TRACE ROWS or disk TRACE STORE"));
    };
    let samples = Sample::load(trace)?;
    let (reference, store) = match mode.as_str() {
        "truth" => (
            Some(truth(
                io::stdin().lock(),
                &samples,
                source.parse().map_err(io::Error::other)?,
            )?),
            None,
        ),
        "disk" => {
            let start = Instant::now();
            let store = DiskSnapshot::open(source)?;
            eprintln!("{}", json!({"open_ns":start.elapsed().as_nanos()}));
            (None, Some(store))
        }
        _ => return Err(invalid("expected truth or disk")),
    };
    for (rank, perm) in Perm::ALL.into_iter().enumerate() {
        for (i, &sample) in samples.iter().enumerate() {
            for kind in KINDS {
                let start = Instant::now();
                let answer = match &store {
                    Some(db) => probe(db, perm, sample, kind)?,
                    None => reference.as_ref().unwrap()[i].request(perm, kind),
                };
                let elapsed = start.elapsed().as_nanos();
                let (rows, hash) = answer.result();
                let mut value =
                    json!({"order":rank,"sample":i,"kind":kind,"rows":rows,"hash":hash});
                if store.is_some() {
                    value["ns"] = json!(elapsed);
                }
                println!("{value}");
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn encoded(rows: &[Triple]) -> Vec<u8> {
        rows.iter()
            .flatten()
            .flat_map(|x| x.to_le_bytes())
            .collect()
    }

    #[test]
    fn independent_oracle_matches_six_sorted_orders() {
        let rows: Vec<_> = (0..512u64)
            .filter(|x| x % 7 != 0)
            .map(|x| [x / 64, (x / 8) % 8, x % 8])
            .collect();
        let probes: Vec<_> = rows
            .iter()
            .step_by(9)
            .map(|&hit| Sample {
                hit,
                miss: [hit[0], hit[1], u64::MAX],
            })
            .collect();
        let data = encoded(&rows);
        let reference = truth(&data[..], &probes, rows.len() as u64).unwrap();
        for perm in Perm::ALL {
            let key = |row: Triple| perm.order().map(|i| row[i]);
            let mut sorted = rows.clone();
            sorted.sort_unstable_by_key(|&v| key(v));
            for (s, answer) in probes.iter().zip(&reference) {
                for kind in KINDS {
                    let mut expected = Fold::default();
                    for &r in &sorted {
                        let k = key(r);
                        let anchor = key(s.hit);
                        let accept = match kind {
                            "hit" | "unit" => r == s.hit,
                            "miss" => r == s.miss,
                            "pair" => k[..2] == anchor[..2],
                            "seek" => k[0] == anchor[0] && k[1] >= anchor[1],
                            _ => unreachable!(),
                        };
                        if accept {
                            expected.add(r);
                            if kind == "seek" {
                                break;
                            }
                        }
                    }
                    assert_eq!(expected, answer.request(perm, kind));
                }
            }
        }
    }

    #[test]
    fn guards_both_boundaries_and_all_probe_labels() {
        let hit = [4, 2, 5];
        let s = Sample {
            hit,
            miss: [4, 2, 99],
        };
        let body = encoded(&[hit]);
        assert!(truth(&body[..23], &[s], 1).is_err());
        assert!(truth(&body[..], &[s], 0).is_err());
        assert!(truth(&body[..], &[Sample { miss: hit, ..s }], 1).is_err());
        assert!(truth(&body[..], &[Sample { hit: [0; 3], ..s }], 1).is_err());
        assert!(truth(&encoded(&[hit, hit])[..], &[s], 2).is_err());
    }
}
