//! Tiny byte-recording mocks. No production snapshot can be opened.
use super::stream::{Order, Spec, Stream};
use super::{bad, escape, lookup, parse, pipe};
use std::io::{Result, Write};

pub struct Hash(Vec<u8>);
impl Hash {
    pub fn new() -> Self {
        Self(vec![])
    }
    pub fn update(&mut self, data: &[u8]) {
        self.0.extend_from_slice(data)
    }
    pub fn finish(self) -> String {
        hex(&self.0)
    }
}
fn hex(buf: &[u8]) -> String {
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TermId(pub u64);
#[derive(Clone, Copy)]
pub enum Perm {
    Pso,
    Pos,
    Spo,
    Osp,
}
#[derive(PartialEq)]
pub struct NamedNode(String);
impl NamedNode {
    pub fn new(key: &str) -> Result<Self> {
        Ok(Self(key.into()))
    }
}
#[derive(PartialEq)]
pub enum Term {
    NamedNode(NamedNode),
}
pub mod disk_index {
    pub fn set_cache_budget_mb(_: usize) -> std::io::Result<()> {
        Ok(())
    }
}
pub struct Batch {
    pub cols: [Vec<TermId>; 3],
}
impl Batch {
    pub fn len(&self) -> usize {
        self.cols[0].len()
    }
    fn rows(slice: &[[u64; 3]]) -> Self {
        Self {
            cols: std::array::from_fn(|i| slice.iter().map(|r| TermId(r[i])).collect()),
        }
    }
}

const P: u64 = (1 << 60) + 2;
const Q: u64 = (1 << 60) + 7;
const R: u64 = (1 << 60) + 8;
const TINY: [[u64; 3]; 8] = [
    [99, P, 31],
    [3, Q, 41],
    [3, P, 42],
    [5, R, 40],
    [99, Q, 41],
    [101, Q, 31],
    [3, P, 40],
    [9, Q, 31],
];
fn physical(p: Perm, [s, k, o]: [u64; 3]) -> [u64; 3] {
    match p {
        Perm::Pso => [k, s, o],
        Perm::Pos => [k, o, s],
        Perm::Spo => [s, k, o],
        Perm::Osp => [o, s, k],
    }
}
fn packet(rows: &[[u64; 3]]) -> Vec<u8> {
    rows.iter()
        .flatten()
        .flat_map(|v| v.to_le_bytes())
        .collect()
}
pub struct DiskSnapshot {
    pub step: usize,
    pub fail: bool,
    pub wrong_count: bool,
}
impl DiskSnapshot {
    pub fn open(_: impl AsRef<std::path::Path>) -> Result<Self> {
        Err(bad("tests cannot open graphs"))
    }
    pub fn lookup(&self, _: &Term) -> Result<Option<TermId>> {
        Ok(Some(TermId(P)))
    }
    pub fn resolve(&self, _: TermId) -> Result<Term> {
        Ok(Term::NamedNode(NamedNode("P".into())))
    }
    fn select(&self, p: Perm, pre: &[TermId]) -> Vec<[u64; 3]> {
        let mut rows: Vec<_> = TINY
            .into_iter()
            .map(|r| physical(p, r))
            .filter(|row| pre.is_empty() || row[0] == pre[0].0)
            .collect();
        rows.sort_unstable();
        rows
    }
    pub fn count(&self, p: Perm, pre: &[TermId]) -> Result<u64> {
        Ok(self.select(p, pre).len() as u64 + u64::from(!pre.is_empty() && self.wrong_count))
    }
    pub fn scan(&self, p: Perm, pre: &[TermId]) -> Vec<Result<Batch>> {
        let data = self.select(p, pre);
        let mut out: Vec<_> = data.chunks(self.step).map(|a| Ok(Batch::rows(a))).collect();
        if self.fail {
            out.push(Err(bad("late block failure")))
        }
        out
    }
}
fn db(step: usize) -> DiskSnapshot {
    DiskSnapshot {
        step,
        fail: false,
        wrong_count: false,
    }
}
fn spec(order: Order, smoke: bool) -> Spec {
    Spec {
        order,
        smoke,
        graph: 8,
        selected: [P, Q],
        expected: [3, 4],
    }
}

#[test]
fn byte_order_group_hash_and_batch_boundaries() {
    for smoke in [false, true] {
        let mut counter = None;
        for (order, perm) in [
            (Order::Pso, Perm::Pso),
            (Order::Pos, Perm::Pos),
            (Order::Spo, Perm::Spo),
            (Order::Osp, Perm::Osp),
        ] {
            let mut rows: Vec<_> = TINY
                .into_iter()
                .filter(|r| !smoke || r[1] != R)
                .map(|row| physical(perm, row))
                .collect();
            rows.sort_unstable();
            let expected = packet(&rows);
            for step in 1..=8 {
                let mut sink = Vec::new();
                let answer = pipe(&db(step), spec(order, smoke), &mut sink).unwrap();
                assert_eq!(sink, expected);
                assert_eq!(answer.sha256, hex(&expected));
                assert_eq!(answer.counts.rows, rows.len() as u64);
                let pair = (answer.counts.sum, answer.counts.xor);
                assert_eq!(*counter.get_or_insert(pair), pair);
                if order.grouped() {
                    assert_eq!(answer.predicates.len(), if smoke { 2 } else { 3 });
                    for entry in &answer.predicates {
                        let group: Vec<_> = rows
                            .iter()
                            .copied()
                            .filter(|row| row[0] == entry.id)
                            .collect();
                        assert_eq!(entry.sha256, hex(&packet(&group)));
                        let mut degrees = std::collections::BTreeMap::new();
                        for row in &group {
                            *degrees.entry(row[1]).or_insert(0) += 1
                        }
                        assert_eq!(entry.groups, degrees.len() as u64);
                        assert_eq!(entry.max_degree, *degrees.values().max().unwrap());
                    }
                    assert!(answer.fields().contains(&format!(
                        "\"largest_predicate\":{{\"id\":\"{Q}\",\"rows\":4}}"
                    )));
                } else {
                    assert!(answer.predicates.is_empty());
                    assert!(answer.fields().contains("\"largest_predicate\":null"));
                }
            }
        }
    }
}

#[test]
fn truncation_excess_duplicate_inversion_and_ragged() {
    let mut sink = Vec::new();
    let row = [P, 1, 3];
    let b = Batch::rows(&[row]);
    let mut stream = Stream::new(spec(Order::Pso, false));
    stream.batch(&b, None, &mut sink).unwrap();
    assert!(stream.batch(&b, None, &mut sink).is_err());
    let mut stream = Stream::new(spec(Order::Pso, false));
    stream.batch(&b, None, &mut sink).unwrap();
    assert!(
        stream
            .batch(&Batch::rows(&[[P, 1, 2]]), None, &mut sink)
            .is_err()
    );
    let mut ragged = Batch::rows(&[row]);
    ragged.cols[1].clear();
    for invalid in [
        Batch::rows(&[]),
        ragged,
        Batch::rows(&[row; 9]),
        Batch::rows(&[[0, 1, 1]]),
    ] {
        assert!(
            Stream::new(spec(Order::Pso, false))
                .batch(&invalid, None, &mut sink)
                .is_err()
        );
    }
    assert!(
        Stream::new(spec(Order::Pso, true))
            .batch(&b, Some(Q), &mut sink)
            .is_err()
    );
    let mut stream = Stream::new(spec(Order::Pso, false));
    stream.batch(&b, None, &mut sink).unwrap();
    assert!(stream.finish().is_err());
}

struct Broken(bool);
impl Write for Broken {
    fn write(&mut self, data: &[u8]) -> Result<usize> {
        if self.0 {
            Err(std::io::ErrorKind::BrokenPipe.into())
        } else {
            Ok(data.len().min(1))
        }
    }
    fn flush(&mut self) -> Result<()> {
        Err(bad("failed flush"))
    }
}
#[test]
fn failed_write_flush_or_late_scan() {
    let test = spec(Order::Pso, false);
    for mode in [true, false] {
        assert!(pipe(&db(2), test, &mut Broken(mode)).is_err())
    }
    let mut failed = db(1);
    failed.fail = true;
    assert!(pipe(&failed, test, &mut Vec::new()).is_err());
    failed.fail = false;
    failed.wrong_count = true;
    assert!(pipe(&failed, test, &mut Vec::new()).is_err());
    let mut mismatched = test;
    mismatched.expected = [2, 5];
    assert!(pipe(&db(2), mismatched, &mut Vec::new()).is_err());
    assert_eq!(lookup(&db(2), "P").unwrap(), P);
    assert!(lookup(&db(2), "wrong").is_err());
}

#[test]
fn cli_and_error_json() {
    for bad in [
        vec![],
        vec!["s", "SOP"],
        vec!["s", "PSO", "--limit"],
        vec!["s", "POS", "--smoke", "x"],
    ] {
        assert!(parse(bad.into_iter().map(Into::into).collect()).is_err());
    }
    assert_eq!(
        parse(vec!["s".into(), "OSP".into(), "--smoke".into()])
            .unwrap()
            .1,
        Order::Osp
    );
    assert_eq!(escape("\"\n\\"), "\\\"\\u000a\\\\");
}
