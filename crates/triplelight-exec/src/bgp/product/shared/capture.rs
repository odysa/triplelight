//! Test-only recorder. The independent verifier supplies only integer inputs.
//! No expected outcome or operation is part of the fixture.
use super::*;
use crate::{
    bgp::sorted_probe_tests::Triples,
    model::{Perm, TripleBatch},
    storage::{Dictionary, StorageError},
};
use std::{
    fs::File,
    io::{BufRead, BufReader, BufWriter, Write},
    path::PathBuf,
    sync::Mutex,
};
use triplelight_rdf::{Term, TermRef};

struct Recorder {
    graph: Triples,
    calls: Mutex<Vec<[u64; 5]>>,
}

impl Dictionary for Recorder {
    fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> {
        panic!("unexpected lookup")
    }
    fn resolve(&self, _: TermId) -> Result<Term, StorageError> {
        panic!("unexpected resolve")
    }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        panic!("unexpected term inspection")
    }
}

impl Snapshot for Recorder {
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        panic!("unexpected scan")
    }

    fn count(&self, _: Perm, _: &[TermId]) -> Result<u64, StorageError> {
        panic!("unexpected count")
    }

    fn seek(
        &self,
        order: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        let code = match order {
            Perm::Spo => 1,
            Perm::Pos => 2,
            Perm::Pso => 3,
            _ => panic!("unsupported order"),
        };
        assert!((1..=2).contains(&prefix.len()) && prefix.iter().all(|&id| id != UNBOUND));
        let value = self.graph.seek(order, prefix, target)?;
        self.calls.lock().unwrap().push([
            code,
            prefix[0].0,
            prefix.get(1).map_or(0, |v| v.0),
            target.0,
            value.map_or(0, |v| v.0),
        ]);
        Ok(value)
    }
}

fn record(line: &str, mut out: impl Write, policy: Reuse) {
    let mut values = line
        .split_ascii_whitespace()
        .map(|t| t.parse::<i64>().unwrap());
    let [index, width, n, size, inputs] =
        std::array::from_fn(|_| usize::try_from(values.next().unwrap()).unwrap());
    assert!((1..=32).contains(&width) && n <= MAX_PATTERNS && inputs <= ROW_LIMIT && size <= 1024);
    let patterns: Vec<Pattern> = (0..n)
        .map(|_| {
            std::array::from_fn(|_| {
                let v = values.next().unwrap();
                if v < 0 {
                    let slot = usize::try_from(-v - 1).unwrap();
                    assert!(slot < width);
                    Slot::Var(slot)
                } else {
                    Slot::Const(Some(TermId(v as u64)))
                }
            })
        })
        .collect();
    let graph: Vec<[u64; 3]> = (0..size)
        .map(|_| std::array::from_fn(|_| u64::try_from(values.next().unwrap()).unwrap()))
        .collect();
    let rows: Vec<TermId> = (0..width * inputs)
        .map(|_| TermId(u64::try_from(values.next().unwrap()).unwrap()))
        .collect();
    assert!(values.next().is_none());
    let snap = Recorder {
        graph: Triples::new(&graph),
        calls: Mutex::default(),
    };
    let bgp = Bgp {
        snap: &snap,
        w: width,
        ranges: None,
        sorted_probe: false,
        interrupt: None,
        budget: None,
    };
    let empty = bgp.shared_empty(&patterns, &rows, None, policy);
    let calls = snap.calls.into_inner().unwrap();
    assert!(calls.len() <= SEEK_LIMIT);
    write!(out, "{index} {} {}", u8::from(empty), calls.len()).unwrap();
    for [order, a, b, target, answer] in calls {
        write!(out, " {order} {a} {b} {target} {answer}").unwrap();
    }
    writeln!(out).unwrap();
}

#[test]
#[ignore = "requires integer fixtures supplied by bench.vldb.crj.guard_oracle.bridge"]
fn capture() {
    let root =
        PathBuf::from(std::env::var_os("TL_GUARD_CASE_DIR").expect("missing fixture directory"));
    let input = BufReader::new(File::open(root.join("inputs.txt")).unwrap());
    let mut output = BufWriter::new(File::create_new(root.join("seeks.txt")).unwrap());
    let policy = match std::env::var("TL_GUARD_REUSE").as_deref() {
        Ok("exact") | Err(_) => Reuse::Exact,
        Ok("minimal") => Reuse::Minimal,
        _ => panic!("unknown proof reuse policy"),
    };
    for line in input.lines() {
        record(&line.unwrap(), &mut output, policy);
    }
    output.flush().unwrap();
}
