//! Ordered streams over the same two incidence tables, with optional prefixes.
use super::{
    Result, ensure,
    index::{Image, Relation},
    invalid,
};
use std::{cmp::Reverse, collections::BinaryHeap};

pub const ORDERS: [&str; 6] = ["SPO", "SOP", "PSO", "POS", "OSP", "OPS"];

#[derive(Default)]
pub struct Traffic {
    pub rows: u64,
    pub runs: usize,
    pub max_open: usize,
}

struct Scan<'a, F> {
    relations: &'a [Relation],
    object: bool,
    p_pos: usize,
    anchor: Option<u64>,
    target: Option<u64>,
    streams: BinaryHeap<Reverse<(u64, usize, usize, usize)>>,
    limits: super::Limits,
    stats: Traffic,
    emit: F,
}

impl<F: FnMut([u64; 3]) -> Result<()>> Scan<'_, F> {
    fn start(&self, r: usize) -> Option<(u64, usize, usize)> {
        let keys = self.relations[r].side(self.object);
        let at = self.anchor.map_or(0, |t| keys.seek(t));
        if at >= keys.len() || self.anchor.is_some_and(|v| keys.key(at) != v) {
            return None;
        }
        Some((keys.key(at), r, at))
    }

    fn add(&mut self, r: usize, at: usize) -> Result<usize> {
        let rel = &self.relations[r];
        let keys = rel.side(self.object);
        let values = rel.side(!self.object);
        let end = keys.next_key(at);
        for i in at..end {
            let mut run = values.group(keys.label(i) as usize);
            if let Some(t) = self.target {
                let high = run.end;
                while run.start < run.end {
                    let m = run.start + (run.end - run.start) / 2;
                    if values.member(m) < t {
                        run.start = m + 1
                    } else {
                        run.end = m
                    }
                }
                if run.start >= high || values.member(run.start) != t {
                    continue;
                }
                run.end = run.start + 1;
            }
            self.limits.check(self.streams.len() + 1)?;
            self.streams
                .push(Reverse((values.member(run.start), r, run.start, run.end)));
            self.stats.runs += 1;
        }
        self.stats.max_open = self.stats.max_open.max(self.streams.len());
        Ok(end)
    }

    fn drain(&mut self, key: u64) -> Result<()> {
        while let Some(Reverse((v, r, i, end))) = self.streams.pop() {
            let rel = &self.relations[r];
            let p = rel.id();
            let triple = match self.p_pos {
                0 => [p, key, v],
                1 => [key, p, v],
                _ => [key, v, p],
            };
            (self.emit)(triple)?;
            self.stats.rows += 1;
            if i + 1 < end {
                let next = rel.side(!self.object).member(i + 1);
                self.streams.push(Reverse((next, r, i + 1, end)));
            }
        }
        Ok(())
    }

    fn run(mut self) -> Result<Traffic> {
        if self.p_pos == 0 {
            for r in 0..self.relations.len() {
                let Some((_, _, mut at)) = self.start(r) else {
                    continue;
                };
                let keys = self.relations[r].side(self.object);
                while at < keys.len() {
                    let term = keys.key(at);
                    at = self.add(r, at)?;
                    self.drain(term)?;
                    if self.anchor.is_some() {
                        break;
                    }
                }
            }
        } else {
            let mut heap = BinaryHeap::new();
            for i in 0..self.relations.len() {
                if let Some(cursor) = self.start(i) {
                    self.limits.check(heap.len() + 1)?;
                    heap.push(Reverse(cursor))
                }
            }
            while let Some(Reverse((term, r, at))) = heap.pop() {
                let next = self.add(r, at)?;
                let keys = self.relations[r].side(self.object);
                if self.anchor.is_none() && next < keys.len() {
                    heap.push(Reverse((keys.key(next), r, next)));
                }
                // If P is last we must merge all predicates of this term.
                if self.p_pos == 1 || heap.peek().is_none_or(|Reverse((k, _, _))| *k != term) {
                    self.drain(term)?;
                }
            }
        }
        Ok(self.stats)
    }
}

pub fn walk(
    image: &Image,
    order: &str,
    prefix: &[u64],
    emit: impl FnMut([u64; 3]) -> Result<()>,
) -> Result<Traffic> {
    ensure(
        ORDERS.contains(&order) && prefix.len() <= 3,
        "invalid order or prefix",
    )?;
    let p_pos = order
        .find('P')
        .ok_or_else(|| invalid("missing predicate"))?;
    let relations = if let Some(&p) = prefix.get(p_pos) {
        let Some(rel) = image.lookup(p) else {
            return Ok(Traffic::default());
        };
        std::slice::from_ref(rel)
    } else {
        image.relations()
    };
    let first = usize::from(p_pos == 0);
    let object = order.as_bytes()[first] == b'O';
    Scan {
        relations,
        object,
        p_pos,
        anchor: prefix.get(first).copied(),
        target: prefix.get(if p_pos == 2 { 1 } else { 2 }).copied(),
        streams: BinaryHeap::new(),
        limits: image.limits,
        stats: Traffic::default(),
        emit,
    }
    .run()
}
