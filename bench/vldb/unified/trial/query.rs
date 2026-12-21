//! The same compiled logical requests feed all physical indexes.
use crate::contract::{Index, Triple, Work, ORDERS};
use crate::operations::{self as op, Pattern, Posting};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{io, time::Instant};

pub type Fold<T> = fn(&T, u64, Triple, &mut Work) -> u128;

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Query {
    Contains(Triple),
    Scan(Pattern),
    Range(usize, Vec<u64>, u64, Option<u64>),
    Count(usize, Vec<u64>),
    Seek(usize, Vec<u64>, u64),
    Forward(u64, u64),
    Reverse(u64, u64),
    Predicates(u64, u64),
    Intersect(Tail, Tail),
    IntersectCount(Tail, Tail),
    Join(u64, Triple),
    Aggregate(u64, Triple),
}

#[derive(Clone, Copy, Deserialize)]
pub struct Tail(usize, u64, u64);

impl Tail {
    fn posting(self) -> Posting {
        (ORDERS[self.0], [self.1, self.2])
    }
}

impl Query {
    fn valid(&self) -> bool {
        match self {
            Self::Count(i, k) => *i < 6 && k.len() <= 3,
            Self::Range(i, k, lo, hi) => {
                *i < 6 && (k.len() < 3 || (k.len() == 3 && *lo == 0 && hi.is_none()))
            }
            Self::Seek(i, k, _) => *i < 6 && k.len() < 3,
            Self::Intersect(a, b) | Self::IntersectCount(a, b) => a.0 < 6 && b.0 < 6,
            _ => true,
        }
    }

    fn execute<T: Index, const PROOF: bool>(
        &self,
        index: &T,
        w: &mut Work,
        out: &mut Answer<PROOF>,
        fold: Fold<T>,
    ) {
        match self {
            Self::Contains(row) => out.scalar(u128::from(op::contains(index, *row, w))),
            Self::Scan(pattern) => op::scan(index, *pattern, w, &mut |row| out.row(&row)),
            Self::Range(i, k, lo, hi) => {
                index.visit(ORDERS[*i], k, *lo, *hi, w, &mut |row| out.row(&row))
            }
            Self::Count(i, k) => out.scalar(index.count(ORDERS[*i], k, w).into()),
            Self::Seek(i, k, lo) => {
                if let Some(row) = index.seek(ORDERS[*i], k, *lo, w) {
                    out.row(&row);
                }
            }
            Self::Forward(s, p) => {
                op::neighbors(index, op::forward(*s, *p), w, &mut |id| out.row(&[id]))
            }
            Self::Reverse(o, p) => {
                op::neighbors(index, op::reverse(*o, *p), w, &mut |id| out.row(&[id]))
            }
            Self::Predicates(s, o) => {
                op::neighbors(index, op::predicates(*s, *o), w, &mut |id| out.row(&[id]))
            }
            Self::Intersect(a, b) => {
                index.intersect(a.posting(), b.posting(), w, &mut |id| out.row(&[id]))
            }
            Self::IntersectCount(a, b) => {
                out.scalar(index.intersect_count(a.posting(), b.posting(), w).into())
            }
            Self::Join(s, pqr) => op::triangles(index, *s, *pqr, w, &mut |x, y| out.row(&[x, y])),
            Self::Aggregate(s, pqr) => out.scalar(fold(index, *s, *pqr, w)),
        }
    }
}

pub fn load(bytes: &[u8]) -> io::Result<Vec<Query>> {
    let queries: Vec<Query> = serde_json::from_slice(bytes)?;
    if queries.is_empty() || queries.iter().any(|q| !q.valid()) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "invalid operation or range",
        ));
    }
    Ok(queries)
}

struct Answer<const PROOF: bool> {
    rows: u64,
    fold: u64,
    full: Sha256,
    scalar: Option<u128>,
}

impl<const PROOF: bool> Answer<PROOF> {
    fn new() -> Self {
        Self {
            rows: 0,
            fold: 0,
            full: Sha256::new(),
            scalar: None,
        }
    }
    fn scalar(&mut self, n: u128) {
        self.scalar = Some(n);
        self.row(&[n as u64, (n >> 64) as u64]);
    }
    fn row(&mut self, fields: &[u64]) -> bool {
        self.rows += 1;
        for value in fields {
            self.fold = self.fold.rotate_left(7).wrapping_add(*value);
            if PROOF {
                self.full.update(value.to_le_bytes());
            }
        }
        true
    }
}

pub fn measure<T: Index, const PROOF: bool>(index: &T, query: &Query, fold: Fold<T>) -> Value {
    let mut work = Work::default();
    let mut answer = Answer::<PROOF>::new();
    let start = Instant::now();
    query.execute(index, &mut work, &mut answer, fold);
    std::hint::black_box(&answer);
    let ns = start.elapsed().as_nanos();
    let digest = PROOF.then(|| {
        use std::fmt::Write;
        let mut text = String::with_capacity(64);
        for byte in answer.full.finalize() {
            write!(&mut text, "{byte:02x}").unwrap();
        }
        text
    });
    json!({"ns":ns, "rows":answer.rows, "fold":answer.fold, "sha256":digest,
        "scalar":answer.scalar.map(|x|x.to_string()),"metered":T::METERED,
        "read_bytes":T::METERED.then_some(work.read_bytes),"decoded":work.decoded,
        "sorted":work.sorted,"buffered":work.buffered})
}
