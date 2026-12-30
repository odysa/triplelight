//! Ordered byte encoding and independent order-invariant counters.
//! The storage API never participates in serialization or hashing.
use super::{Batch, Hash, require};
use std::io::{Result, Write};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Order {
    Pso,
    Pos,
    Spo,
    Osp,
}

impl Order {
    pub fn label(self) -> &'static str {
        match self {
            Self::Pso => "PSO",
            Self::Pos => "POS",
            Self::Spo => "SPO",
            Self::Osp => "OSP",
        }
    }
    pub fn grouped(self) -> bool {
        matches!(self, Self::Pso | Self::Pos)
    }
    fn spo(self, [a, b, c]: [u64; 3]) -> [u64; 3] {
        match self {
            Self::Pso => [b, a, c],
            Self::Pos => [c, a, b],
            Self::Spo => [a, b, c],
            Self::Osp => [b, c, a],
        }
    }
}

/// A diagnostic for comparing different physical orders. Never use it as a
/// substitute for the exact stream hash or a cross-order comparison.
fn fingerprint([s, p, o]: [u64; 3]) -> u64 {
    let mut x = s.wrapping_mul(0x9e3779b97f4a7c15) ^ p.rotate_left(21) ^ o.rotate_left(42);
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
    x ^ (x >> 31)
}

#[derive(Clone, Copy)]
pub struct Spec {
    pub order: Order,
    pub smoke: bool,
    pub graph: u64,
    pub selected: [u64; 2],
    pub expected: [u64; 2],
}
impl Spec {
    pub fn emitted(self) -> u64 {
        if self.smoke {
            self.expected.iter().sum()
        } else {
            self.graph
        }
    }
    pub fn scanned(self) -> u64 {
        if self.smoke && self.order.grouped() {
            self.emitted()
        } else {
            self.graph
        }
    }
}

#[derive(Default)]
pub struct Counts {
    pub rows: u64,
    pub sum: u64,
    pub xor: u64,
}
impl Counts {
    fn add(&mut self, f: u64) {
        self.rows += 1;
        self.sum = self.sum.wrapping_add(f);
        self.xor ^= f;
    }

    pub fn json(&self) -> String {
        format!(
            "\"rows\":{},\"bytes\":{},\"checksum_rows\":{},\"sum64\":\"{:016x}\",\"xor64\":\"{:016x}\"",
            self.rows,
            self.rows * 24,
            self.rows,
            self.sum,
            self.xor
        )
    }
}

struct Current {
    id: u64,
    counts: Counts,
    hash: Hash,
    group: Option<u64>,
    degree: u64,
    groups: u64,
    max_degree: u64,
}

impl Current {
    fn new(id: u64) -> Self {
        Self {
            id,
            counts: Counts::default(),
            hash: Hash::new(),
            group: None,
            degree: 0,
            groups: 0,
            max_degree: 0,
        }
    }

    fn add(&mut self, key: u64, f: u64) {
        if self.group != Some(key) {
            self.group = Some(key);
            self.degree = 0;
            self.groups += 1;
        }
        self.degree += 1;
        self.max_degree = self.max_degree.max(self.degree);
        self.counts.add(f);
    }

    fn finish(self) -> Predicate {
        Predicate {
            id: self.id,
            counts: self.counts,
            sha256: self.hash.finish(),
            groups: self.groups,
            max_degree: self.max_degree,
        }
    }
}

pub struct Predicate {
    pub id: u64,
    pub counts: Counts,
    pub sha256: String,
    pub groups: u64,
    pub max_degree: u64,
}

pub struct Report {
    pub counts: Counts,
    pub sha256: String,
    pub scanned: u64,
    pub batches: u64,
    pub predicates: Vec<Predicate>,
    pub selected: [u64; 2],
}

impl Report {
    pub fn fields(&self) -> String {
        let mut map = String::new();
        let mut largest = None;
        let mut maximum = 0;
        for p in &self.predicates {
            if p.counts.rows > maximum {
                maximum = p.counts.rows;
                largest = Some(p.id);
            }
            if !map.is_empty() {
                map.push(',')
            }
            map.push_str(&format!(
                "\"{}\":{{{},\"sha256\":\"{}\",\"groups\":{},\"max_degree\":{}}}",
                p.id,
                p.counts.json(),
                p.sha256,
                p.groups,
                p.max_degree
            ));
        }
        let leader = largest.map_or_else(
            || "null".to_string(),
            |id| format!("{{\"id\":\"{id}\",\"rows\":{maximum}}}"),
        );
        let pred_rows = self.predicates.iter().map(|p| p.counts.rows).sum::<u64>();
        format!(
            "{},\"sha256\":\"{}\",\"scanned_rows\":{},\"batches\":{},\"predicate_count\":{},\"largest_predicate\":{},\"predicate_checksum_rows\":{},\"predicates\":{{{}}}",
            self.counts.json(),
            self.sha256,
            self.scanned,
            self.batches,
            self.predicates.len(),
            leader,
            pred_rows,
            map
        )
    }
}

pub struct Stream {
    spec: Spec,
    prev: Option<[u64; 3]>,
    current: Option<Current>,
    groups: Vec<Predicate>,
    global: Hash,
    counts: Counts,
    selected: [u64; 2],
    scanned: u64,
    batches: u64,
    bytes: Vec<u8>,
}

impl Stream {
    pub fn new(spec: Spec) -> Self {
        Self {
            spec,
            prev: None,
            current: None,
            groups: vec![],
            global: Hash::new(),
            counts: Counts::default(),
            selected: [0; 2],
            scanned: 0,
            batches: 0,
            bytes: Vec::with_capacity(4096 * 24),
        }
    }

    /// Each prefix must be exactly the predicate requested in this scan.
    /// Validate raw order across all batches, even entries omitted in smoke mode.
    pub fn batch(&mut self, b: &Batch, prefix: Option<u64>, sink: &mut impl Write) -> Result<()> {
        let n = b.len();
        require(
            (1..=4096).contains(&n) && b.cols.iter().all(|c| c.len() == n),
            "empty or ragged V5 batch",
        )?;
        require(
            n as u64 <= self.spec.scanned() - self.scanned,
            "too many source rows",
        )?;
        self.scanned += n as u64;
        self.batches += 1;
        self.bytes.clear();
        let mut start = 0usize;
        for i in 0..n {
            let row = [b.cols[0][i].0, b.cols[1][i].0, b.cols[2][i].0];
            require(
                self.prev.is_none_or(|k| k < row),
                "duplicate or unsorted tuple",
            )?;
            self.prev = Some(row);
            let spo = self.spec.order.spo(row);
            let p = spo[1];
            require(
                p >> 60 == 1 && spo[0] != 0 && spo[2] != 0,
                "bad stored term ID",
            )?;
            require(prefix.is_none_or(|q| p == q), "wrong predicate prefix")?;
            if p == self.spec.selected[0] {
                self.selected[0] += 1
            } else if p == self.spec.selected[1] {
                self.selected[1] += 1
            } else if self.spec.smoke {
                continue;
            }
            let f = fingerprint(spo);
            self.counts.add(f);
            if self.spec.order.grouped() {
                if self.current.as_ref().is_none_or(|c| c.id != p) {
                    if let Some(mut old) = self.current.take() {
                        old.hash.update(&self.bytes[start..]);
                        self.groups.push(old.finish());
                    }
                    start = self.bytes.len();
                    self.current = Some(Current::new(p));
                }
                self.current.as_mut().unwrap().add(row[1], f);
            }
            for k in row {
                self.bytes.extend_from_slice(&k.to_le_bytes())
            }
        }
        if let Some(active) = &mut self.current {
            active.hash.update(&self.bytes[start..]);
        }
        self.global.update(&self.bytes);
        sink.write_all(&self.bytes)
    }

    pub fn finish(mut self) -> Result<Report> {
        if let Some(active) = self.current.take() {
            self.groups.push(active.finish())
        }
        require(
            self.scanned == self.spec.scanned() && self.counts.rows == self.spec.emitted(),
            "incomplete stream",
        )?;
        require(
            self.selected == self.spec.expected,
            "P106/P279 source cardinality mismatch",
        )?;
        if self.spec.order.grouped() {
            let mut total = Counts::default();
            for p in &self.groups {
                total.xor ^= p.counts.xor;
                total.sum = total.sum.wrapping_add(p.counts.sum);
                total.rows += p.counts.rows;
            }
            require(
                total.rows == self.counts.rows
                    && total.xor == self.counts.xor
                    && total.sum == self.counts.sum,
                "predicate totals disagree",
            )?;
        }
        Ok(Report {
            counts: self.counts,
            sha256: self.global.finish(),
            scanned: self.scanned,
            batches: self.batches,
            predicates: self.groups,
            selected: self.selected,
        })
    }
}
