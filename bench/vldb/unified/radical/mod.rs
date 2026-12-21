//! Experimental alphabetic subject grammar over opaque RDF IDs.
//! One label = (predicate, object). Its owner rules form an antichain
//! of subject intervals. The incidence can use one map or a mirrored pair.
mod access;
mod cycle;
mod grammar;
mod incidence;
pub use grammar::Shape;
pub use incidence::Routing;
mod packed;

use crate::contract::{Index, Order, Size, Triple, Work};
use packed::{invalid, Column};
use std::io;
use std::ops::Range;

type Tail = (Order, [u64; 2]);

pub struct Relation {
    total: u64,
    subjects: Column,
    starts: Column,
    lengths: Column,
    parents: Column,
    p: Column,
    o: Column,
    by_label: Column,
    mapping: incidence::Map,
    by_subject: Column,
    reversed: Column,
}

fn partition(mut span: Range<usize>, mut before: impl FnMut(usize) -> bool) -> usize {
    while span.start < span.end {
        let mid = span.start + (span.end - span.start) / 2;
        if before(mid) {
            span.start = mid + 1
        } else {
            span.end = mid
        }
    }
    span.start
}

fn run(col: &Column, id: usize, w: &mut Work) -> Range<usize> {
    col.at(id, w) as usize..col.at(id + 1, w) as usize
}

impl Relation {
    pub fn build_with(sorted: &[Triple], shape: Shape) -> Self {
        Self::routed(sorted, shape, Routing::Mirrored)
    }

    pub fn routed(sorted: &[Triple], shape: Shape, routing: Routing) -> Self {
        let (subjects, rules) = grammar::factorize(sorted, shape);
        Self::encode(&subjects, rules, routing)
    }

    fn encode(
        subjects: &[u64],
        rules: impl Iterator<Item = grammar::Production>,
        routing: Routing,
    ) -> Self {
        let mut total = 0;
        let mut path: Vec<(usize, usize)> = Vec::new();
        let mut starts = Vec::new();
        let mut lengths = Vec::new();
        let mut parents = Vec::new();
        let mut offsets = vec![0];
        let mut tokens = Vec::new();
        for (id, (span, labels)) in rules.enumerate() {
            let (from, end) = (span.start, span.end);
            while path.last().is_some_and(|&(_, e)| e <= from) {
                path.pop();
            }
            parents.push(path.last().map_or(0, |&(parent, _)| (id - parent) as u64));
            path.push((id, end));
            starts.push(from as u64);
            lengths.push((end - from) as u64);
            total += (end - from) as u64 * labels.len() as u64;
            tokens.extend(labels.into_iter().map(|x| (x, id)));
            offsets.push(tokens.len() as u64);
        }
        if lengths.iter().all(|&n| n == 1) {
            starts.clear();
            lengths.clear();
            parents.clear();
        }
        let by_subject = Column::increasing(&offsets);
        tokens.sort_unstable();
        let count = tokens.len();
        let mut mapping = incidence::Builder::new(routing, count);
        let mut labels = Vec::new();
        let mut p = Vec::new();
        let mut o = Vec::new();
        for (post, ([a, b], id)) in tokens.into_iter().enumerate() {
            if p.last() != Some(&a) || o.last() != Some(&b) {
                labels.push(post as u64);
                p.push(a);
                o.push(b);
            }
            mapping.connect(post, id, offsets[id] as usize, p.len() - 1);
            offsets[id] += 1;
        }
        labels.push(count as u64);
        let mut reversed = (0..p.len() as u64).collect::<Vec<_>>();
        reversed.sort_unstable_by_key(|&i| (o[i as usize], p[i as usize]));
        Relation {
            total,
            subjects: Column::increasing(subjects),
            starts: Column::new(&starts),
            lengths: Column::new(&lengths),
            parents: Column::new(&parents),
            p: Column::new(&p),
            o: Column::new(&o),
            by_label: Column::increasing(&labels),
            mapping: mapping.finish(),
            by_subject,
            reversed: Column::new(&reversed),
        }
    }

    fn heads(&self) -> usize {
        self.by_subject.len() - 1
    }
    fn span(&self, id: usize, w: &mut Work) -> Range<usize> {
        if self.starts.len() == 0 {
            return id..id + 1;
        }
        let start = self.starts.get(id, w) as usize;
        start..start + self.lengths.get(id, w) as usize
    }
    fn parent(&self, id: usize, w: &mut Work) -> Option<usize> {
        if self.parents.len() == 0 {
            return None;
        }
        let d = self.parents.get(id, w) as usize;
        (d != 0).then(|| id - d)
    }

    fn rank(&self, s: u64, w: &mut Work) -> usize {
        partition(0..self.subjects.len(), |i| self.subjects.at(i, w) < s)
    }
    fn subject(&self, s: u64, w: &mut Work) -> Option<usize> {
        let i = self.rank(s, w);
        (i < self.subjects.len() && self.subjects.at(i, w) == s).then_some(i)
    }

    fn rule_at(&self, rank: usize, w: &mut Work) -> usize {
        if self.starts.len() == 0 {
            return rank;
        }
        let mut h = partition(0..self.heads(), |i| self.starts.get(i, w) <= rank as u64) - 1;
        while self.span(h, w).end <= rank {
            h = self.parent(h, w).unwrap()
        }
        h
    }

    fn pair(&self, t: usize, w: &mut Work) -> [u64; 2] {
        [self.p.get(t, w), self.o.get(t, w)]
    }

    fn terminal(&self, key: [u64; 2], w: &mut Work) -> Option<usize> {
        let t = partition(0..self.p.len(), |i| self.pair(i, w) < key);
        (t < self.p.len() && self.pair(t, w) == key).then_some(t)
    }

    fn by_order(&self, axis: usize, i: usize, w: &mut Work) -> usize {
        if axis == 1 {
            i
        } else {
            self.reversed.get(i, w) as usize
        }
    }

    fn first(&self, axis: usize, i: usize, w: &mut Work) -> u64 {
        if axis == 1 {
            self.p.get(i, w)
        } else {
            let t = self.reversed.get(i, w) as usize;
            self.o.get(t, w)
        }
    }

    fn postings(&self, key: Tail, w: &mut Work) -> Range<usize> {
        let (order, [x, y]) = key;
        let pair = if order[0] == 1 { [x, y] } else { [y, x] };
        self.terminal(pair, w)
            .map_or(0..0, |t| run(&self.by_label, t, w))
    }

    fn owner(&self, position: usize, w: &mut Work) -> Range<usize> {
        let id = self.mapping.owner(position, &self.by_subject, w);
        self.span(id, w)
    }

    fn local_label(&self, position: usize, w: &mut Work) -> usize {
        self.mapping.label(position, &self.by_label, w)
    }

    fn columns(&self) -> Vec<&Column> {
        let mut columns = vec![
            &self.subjects,
            &self.starts,
            &self.lengths,
            &self.p,
            &self.o,
            &self.by_label,
            self.mapping.direct(),
            &self.parents,
            &self.reversed,
            &self.by_subject,
        ];
        self.mapping.append(&mut columns);
        columns
    }

    /// Verify boundaries, nesting, the two incidence views and set semantics.
    /// No edge expansion is needed for a shared run.
    fn validate(&self) -> io::Result<()> {
        let mut w = Work::default();
        let (s, t, c) = (self.subjects.len(), self.p.len(), self.mapping.len());
        if self.by_subject.len() == 0
            || self.by_label.len() != t.checked_add(1).ok_or_else(invalid)?
            || t != self.o.len()
            || t != self.reversed.len()
            || c as u64 > self.total
            || s as u64 > self.total
            || t > c
            || self.heads() > c
            || self.parents.len() != self.starts.len()
            || self.starts.len() != self.lengths.len()
            || (self.starts.len() == 0 && self.heads() != s)
            || (self.starts.len() != 0 && self.starts.len() != self.heads())
        {
            return Err(invalid());
        }
        for col in [&self.by_subject, &self.by_label] {
            if col.at(0, &mut w) != 0
                || col.at(col.len() - 1, &mut w) != c as u64
                || (1..col.len()).any(|i| col.at(i - 1, &mut w) >= col.at(i, &mut w))
            {
                return Err(invalid());
            }
        }
        if (1..s).any(|i| self.subjects.at(i - 1, &mut w) >= self.subjects.at(i, &mut w)) {
            return Err(invalid());
        }
        let mut frames: Vec<(usize, usize, usize)> = Vec::new();
        let mut cursors = Vec::new();
        let mut covered = 0;
        for h in 0..self.heads() {
            if self.starts.len() > 0 {
                let start = self.starts.get(h, &mut w) as usize;
                let len = self.lengths.get(h, &mut w) as usize;
                if start > covered
                    || start >= s
                    || len == 0
                    || len > s - start
                    || (h > 0 && self.starts.get(h - 1, &mut w) > start as u64)
                {
                    return Err(invalid());
                }
                while frames.last().is_some_and(|&(_, _, end)| end <= start) {
                    frames.pop();
                }
                let parent = frames.last().map_or(0, |&(id, _, _)| h - id);
                if self.parents.get(h, &mut w) != parent as u64
                    || frames.last().is_some_and(|&(_, a, b)| {
                        start + len > b || (start == a && start + len == b)
                    })
                {
                    return Err(invalid());
                }
                frames.push((h, start, start + len));
                covered = covered.max(start + len);
            }
            cursors.push(run(&self.by_subject, h, &mut w));
        }
        if self.starts.len() != 0 && covered != s {
            return Err(invalid());
        }
        let mut total = 0u64;
        let mut last = None;
        for i in 0..t {
            if i > 0 && self.pair(i - 1, &mut w) >= self.pair(i, &mut w) {
                return Err(invalid());
            }
            let j = self.reversed.get(i, &mut w) as usize;
            if j >= t {
                return Err(invalid());
            }
            let [a, b] = self.pair(j, &mut w);
            if last.is_some_and(|k| k >= [b, a]) {
                return Err(invalid());
            }
            last = Some([b, a]);
            let mut end = 0;
            for at in run(&self.by_label, i, &mut w) {
                let h = self.mapping.owner(at, &self.by_subject, &mut w);
                let cur = cursors.get_mut(h).ok_or_else(invalid)?;
                if self.local_label(cur.next().ok_or_else(invalid)?, &mut w) != i {
                    return Err(invalid());
                }
                let span = self.span(h, &mut w);
                if span.start < end {
                    return Err(invalid());
                }
                end = span.end;
                total = total.checked_add(span.len() as u64).ok_or_else(invalid)?;
            }
        }
        if total != self.total {
            return Err(invalid());
        }
        Ok(())
    }
}

impl Index for Relation {
    const NAME: &'static str = "radical";
    const METERED: bool = true;
    fn build(sorted: &[Triple]) -> Self {
        Self::build_with(sorted, Shape::Balanced)
    }
    fn size(&self) -> Size {
        let cols = self.columns();
        let replicas = cols.len() - self.mapping.replica_columns();
        let sum = |slice: &[&Column]| slice.iter().map(|c| c.bytes()).sum();
        Size {
            payload: sum(&cols[..7]),
            navigation: sum(&cols[7..replicas]),
            replicas: sum(&cols[replicas..]),
            framing: 16 + packed::HEADER * cols.len() as u64,
        }
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        out.write_all(self.mapping.magic())?;
        out.write_all(&self.total.to_le_bytes())?;
        for col in self.columns() {
            col.write(out)?;
        }
        Ok(())
    }
    fn open(mut image: &[u8]) -> io::Result<Self> {
        let mode = Routing::identify(image)?;
        image = &image[8..];
        let total = packed::integer(&mut image)?;
        let mut read = || Column::read(&mut image);
        let subjects = read()?;
        let starts = read()?;
        let lengths = read()?;
        let p = read()?;
        let o = read()?;
        let by_label = read()?;
        let direct = read()?;
        let relation = Self {
            total,
            subjects,
            starts,
            lengths,
            p,
            o,
            by_label,
            parents: read()?,
            reversed: read()?,
            by_subject: read()?,
            mapping: incidence::Map::read(mode, direct, &mut image)?,
        };
        if !image.is_empty() {
            return Err(invalid());
        }
        relation.validate()?;
        Ok(relation)
    }
    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        self.cardinality(order, prefix, w)
    }
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        self.ordered(order, prefix, lo, hi, w, emit)
    }
    fn intersect(&self, left: Tail, right: Tail, w: &mut Work, emit: &mut dyn FnMut(u64) -> bool) {
        self.common(left, right, w, Some(emit));
    }
    fn intersect_count(&self, left: Tail, right: Tail, w: &mut Work) -> u64 {
        self.common(left, right, w, None)
    }
}

#[cfg(test)]
mod tests;
