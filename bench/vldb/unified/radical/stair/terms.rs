//! Grammar coordinates are dense ranks. This catalog owns the RDF
//! ranks and the OP permutation, never any triple incidence.
use super::{
    cover::Cell, invalid, partition, Body, Column, Image, PredicateMode, Predicates, Triple, Work,
};
use std::{io, ops::Range};

pub(super) struct Terms {
    subjects: Column,
    predicates: Predicates,
    objects: Column,
    op: Column,
}

impl Terms {
    pub fn build(rows: &[Triple]) -> (Self, Vec<Cell>) {
        assert!(rows.windows(2).all(|w| w[0] <= w[1]), "requires SPO order");
        let mut labels: Vec<_> = rows.iter().map(|&[_, p, o]| [p, o]).collect();
        labels.sort_unstable();
        labels.dedup();
        let mut subjects = Vec::new();
        let mut cells = Vec::new();
        let mut last = None;
        for &row @ [s, p, o] in rows {
            if last == Some(row) {
                continue;
            }
            last = Some(row);
            if subjects.last() != Some(&s) {
                subjects.push(s);
            }
            cells.push([subjects.len() - 1, labels.binary_search(&[p, o]).unwrap()]);
        }
        let mut op: Vec<_> = (0..labels.len() as u64).collect();
        op.sort_unstable_by_key(|&i| {
            let [p, o] = labels[i as usize];
            [o, p]
        });
        let (p, o): (Vec<_>, Vec<_>) = labels.into_iter().map(|[p, o]| (p, o)).unzip();
        (
            Self {
                subjects: Column::increasing(&subjects),
                predicates: Predicates::build(&p, PredicateMode::Guarded),
                objects: Column::new(&o),
                op: Column::new(&op),
            },
            cells,
        )
    }

    pub fn shape(&self) -> Cell {
        [self.subjects.len(), self.degree()]
    }
    pub fn marker(&self) -> u8 {
        self.predicates.mode().marker()
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.subjects]);
        self.predicates.register(body);
        body.payload([&self.objects]);
        body.navigation([&self.op]);
    }
    pub fn read(image: &mut Image<'_>, marker: u8, total: usize) -> io::Result<Self> {
        Ok(Self {
            subjects: image.column()?,
            predicates: Predicates::read(image, marker, total as u64)?,
            objects: image.column()?,
            op: image.column()?,
        })
    }

    pub fn validate(&self, total: usize, w: &mut Work, max_keys: usize) -> io::Result<Cell> {
        let [s, d] = self.shape();
        if s > total
            || d > total
            || self.op.len() != d
            || self.objects.len() != d
            || total as u128 > (s as u128) * (d as u128)
        {
            return Err(invalid());
        }
        if (1..s).any(|i| self.subject(i - 1, w) >= self.subject(i, w)) {
            return Err(invalid());
        }
        let (mut po, mut op) = (None::<[u64; 2]>, None);
        let mut keys = 0;
        for t in 0..d {
            let label = self.pair(t, w);
            if po.is_none_or(|key| key[0] != label[0]) {
                keys += 1;
                if keys > max_keys {
                    return Err(invalid());
                }
            }
            let u = self.label(2, t, w);
            if u >= d || po.is_some_and(|key| key >= label) {
                return Err(invalid());
            }
            let [p, o] = self.pair(u, w);
            if op.is_some_and(|key| key >= [o, p]) {
                return Err(invalid());
            }
            po = Some(label);
            op = Some([o, p]);
        }
        Ok([s, d])
    }

    pub fn subject(&self, i: usize, w: &mut Work) -> u64 {
        self.subjects.at(i, w)
    }
    pub fn object(&self, i: usize, w: &mut Work) -> u64 {
        self.objects.get(i, w)
    }
    pub fn pair(&self, i: usize, w: &mut Work) -> [u64; 2] {
        [self.predicates.get(i, w), self.objects.get(i, w)]
    }
    pub fn label(&self, axis: usize, i: usize, w: &mut Work) -> usize {
        if axis == 1 {
            i
        } else {
            self.op.get(i, w) as usize
        }
    }
    pub fn first(&self, axis: usize, i: usize, w: &mut Work) -> u64 {
        if axis == 1 {
            self.predicates.get(i, w)
        } else {
            let id = self.label(axis, i, w);
            self.object(id, w)
        }
    }
    pub fn degree(&self) -> usize {
        self.predicates.len()
    }
    pub fn rows(&self, low: u64, high: Option<u64>, w: &mut Work) -> Range<usize> {
        let n = self.subjects.len();
        let start = if low == 0 {
            0
        } else {
            partition(0..n, |i| self.subject(i, w) < low)
        };
        start..high.map_or(n, |stop| partition(start..n, |i| self.subject(i, w) < stop))
    }
    pub fn row(&self, s: u64, w: &mut Work) -> Option<usize> {
        let i = self.rows(s, None, w).start;
        (i < self.subjects.len() && self.subject(i, w) == s).then_some(i)
    }
    pub fn terminal(&self, p: u64, o: u64, w: &mut Work) -> Option<usize> {
        let span = self.predicates.range(p, w);
        let end = span.end;
        let i = partition(span, |t| self.object(t, w) < o);
        (i < end && self.object(i, w) == o).then_some(i)
    }
    pub fn labels(
        &self,
        axis: usize,
        fixed: Option<u64>,
        low: u64,
        high: Option<u64>,
        w: &mut Work,
    ) -> Range<usize> {
        let n = self.degree();
        if axis == 1 {
            if let Some(p) = fixed {
                let span = self.predicates.range(p, w);
                let end = span.end;
                let start = if low == 0 {
                    span.start
                } else {
                    partition(span, |i| self.object(i, w) < low)
                };
                return start..high.map_or(end, |stop| {
                    partition(start..end, |i| self.object(i, w) < stop)
                });
            }
            let lo = if low == 0 {
                0
            } else {
                self.predicates.range(low, w).start
            };
            return lo..high.map_or(n, |stop| self.predicates.range(stop, w).start.max(lo));
        }
        if fixed.is_none() && low == 0 && high.is_none() {
            return 0..n;
        }
        // In OP order compare predicates only inside the matching
        // object's range. A mixed predicate page can be expensive.
        let target = fixed.unwrap_or(low);
        let op = |i, w: &mut Work| {
            let t = self.label(2, i, w);
            (t, self.object(t, w))
        };
        let lo = partition(0..n, |i| {
            let (t, o) = op(i, w);
            o < target
                || o == target && fixed.is_some() && low != 0 && self.predicates.get(t, w) < low
        });
        let hi = partition(lo..n, |i| {
            let (t, o) = op(i, w);
            if let Some(x) = fixed {
                o == x && high.is_none_or(|stop| self.predicates.get(t, w) < stop)
            } else {
                high.is_none_or(|stop| o < stop)
            }
        });
        lo..hi
    }
}
