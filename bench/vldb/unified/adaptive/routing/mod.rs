//! Predicate-boundary fragment pruning for positive and negative
//! reverse lookups. Ordered conservative ranges preserve source order.
mod plan;
use super::{
    image::{guard, Field, Input, Sink},
    packed::lower,
    Part, Prices, Relation,
};
use crate::contract::Work;
use plan::{Model, Target, BLOCK};
use std::{cmp::Reverse, collections::BinaryHeap, io, slice};

fn width(n: usize) -> usize {
    if n <= 256 {
        1
    } else if n <= 65536 {
        2
    } else {
        4
    }
}

fn read(data: &[u8], w: usize) -> usize {
    let mut raw = [0u8; 4];
    raw[..w].copy_from_slice(&data[..w]);
    u32::from_le_bytes(raw) as usize
}

/// Heap-merge already ranked local object axes. Bound planning to a
/// single block of distinct targets, even for predicates with huge axes.
fn pass(
    parts: &[Part],
    model: &Model,
    demand: &impl Fn(u64, bool, u64) -> u16,
    mut emit: impl FnMut(u64, &[[u32; 2]]),
) -> bool {
    let p = parts[0].predicate;
    let mut work = Work::default();
    let mut heap = BinaryHeap::new();
    for (id, part) in parts.iter().enumerate() {
        heap.push(Reverse((part.axes[1].id(0, &mut work), id, 0usize)));
    }
    let (mut n, mut cost, mut distinct) = (0, 0, 0);
    let mut block = Vec::with_capacity(BLOCK);
    while let Some(&Reverse((target, _, _))) = heap.peek() {
        let mut fragments = Vec::new();
        while heap.peek().is_some_and(|Reverse((o, _, _))| *o == target) {
            let Reverse((_, id, i)) = heap.pop().unwrap();
            fragments.push(id as u32);
            let axis = &parts[id].axes[1];
            if i + 1 < axis.len() {
                heap.push(Reverse((axis.id(i + 1, &mut work), id, i + 1)));
            }
        }
        distinct += 1;
        block.push(Target {
            id: target,
            fragments,
            visits: demand(p, true, target),
        });
        if block.len() == BLOCK || heap.is_empty() {
            let (v, price) = model.block(&block, &mut emit);
            n += v;
            cost += price;
            block.clear();
        }
    }
    model.admit(n, cost, distinct)
}

struct Route {
    predicate: u64,
    // Inclusive object fence, byte end in the interval stream.
    ends: Vec<[u64; 2]>,
    data: Vec<u8>,
}

impl Route {
    fn build(
        parts: &[Part],
        prices: Prices,
        demand: &impl Fn(u64, bool, u64) -> u16,
    ) -> Option<Self> {
        if parts.len() <= 1 {
            return None;
        }
        let w = width(parts.len());
        let model = Model::new(prices, w, parts.len());
        if !pass(parts, &model, demand, |_, _| {}) {
            return None;
        }
        let mut result = Self {
            predicate: parts[0].predicate,
            ends: vec![],
            data: vec![],
        };
        pass(parts, &model, demand, |id, ranges| {
            for pair in ranges {
                for &edge in pair {
                    result.data.extend_from_slice(&edge.to_le_bytes()[..w]);
                }
            }
            result.ends.push([id, result.data.len() as u64]);
        });
        Some(result)
    }

    fn ranges(&self, target: u64, work: &mut Work) -> &[u8] {
        work.read_bytes += 8;
        let i = lower(0, self.ends.len(), |i| {
            work.read_bytes += 8;
            self.ends[i][0] < target
        });
        if i == self.ends.len() {
            return &[];
        }
        work.read_bytes += 8;
        let start = if i == 0 {
            0
        } else {
            work.read_bytes += 8;
            self.ends[i - 1][1] as usize
        };
        &self.data[start..self.ends[i][1] as usize]
    }

    fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&self.predicate.to_le_bytes(), Field::Index)?;
        sink.put(&(self.ends.len() as u64).to_le_bytes(), Field::Index)?;
        for pair in &self.ends {
            for word in pair {
                sink.put(&word.to_le_bytes(), Field::Index)?;
            }
        }
        sink.put(&self.data, Field::Index)
    }

    fn open(src: &mut Input, parts: &[Part]) -> io::Result<Self> {
        let predicate = src.u64()?;
        let first = parts.partition_point(|part| part.predicate < predicate);
        let count = parts[first..].partition_point(|part| part.predicate == predicate);
        let channels = usize::try_from(src.u64()?).map_err(io::Error::other)?;
        guard(count > 1 && channels > 0)?;
        let w = width(count);
        let mut ends = Vec::new();
        let (mut prior, mut last) = (None, 0);
        for _ in 0..channels {
            let high = src.u64()?;
            let stop = src.u64()?;
            guard(prior.is_none_or(|id| id < high) && last < stop && stop % (2 * w as u64) == 0)?;
            ends.push([high, stop]);
            prior = Some(high);
            last = stop;
        }
        let data = src
            .take(usize::try_from(last).map_err(io::Error::other)?)?
            .to_vec();
        let mut offset = 0;
        for &[_, end] in &ends {
            let mut previous = None;
            for pair in data[offset..end as usize].chunks_exact(2 * w) {
                let lo = read(pair, w);
                let hi = read(&pair[w..], w);
                guard(lo <= hi && hi < count && previous.is_none_or(|i| i < lo))?;
                previous = Some(hi);
            }
            offset = end as usize;
        }
        Ok(Self {
            predicate,
            ends,
            data,
        })
    }
}

pub(super) struct Routes(Vec<Route>);

impl Routes {
    pub(super) fn build(
        parts: &[Part],
        prices: Prices,
        demand: &impl Fn(u64, bool, u64) -> u16,
    ) -> Self {
        Self(
            parts
                .chunk_by(|a, b| a.predicate == b.predicate)
                .filter_map(|chain| Route::build(chain, prices, demand))
                .collect(),
        )
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.u32(self.0.len())?;
        for route in &self.0 {
            route.save(sink)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, parts: &[Part]) -> io::Result<Self> {
        let n = src.u32()?;
        guard(n <= parts.len() / 2)?;
        let mut routes = Vec::new();
        let mut last = None;
        for _ in 0..n {
            let route = Route::open(src, parts)?;
            guard(last.is_none_or(|p| p < route.predicate))?;
            last = Some(route.predicate);
            routes.push(route);
        }
        Ok(Self(routes))
    }

    fn find(&self, p: u64, o: u64, w: &mut Work) -> Option<&[u8]> {
        w.read_bytes += 4;
        let i = lower(0, self.0.len(), |i| {
            w.read_bytes += 8;
            self.0[i].predicate < p
        });
        let route = self.0.get(i)?;
        w.read_bytes += 8;
        (route.predicate == p).then(|| route.ranges(o, w))
    }
}

pub(super) struct Candidates<'a> {
    parts: &'a [Part],
    live: slice::Iter<'a, Part>,
    ranges: &'a [u8],
    width: usize,
}

impl<'a> Candidates<'a> {
    pub(super) fn next(&mut self, w: &mut Work) -> Option<&'a Part> {
        if let Some(part) = self.live.next() {
            return Some(part);
        }
        if self.ranges.is_empty() {
            return None;
        }
        let len = self.width;
        let a = read(self.ranges, len);
        let b = read(&self.ranges[len..], len);
        w.read_bytes += 2 * len as u64;
        self.ranges = &self.ranges[2 * len..];
        self.live = self.parts[a..=b].iter();
        self.live.next()
    }
}

impl Relation {
    pub(super) fn candidates<'a>(
        &'a self,
        parts: &'a [Part],
        target: Option<u64>,
        w: &mut Work,
    ) -> Candidates<'a> {
        let mut result = Candidates {
            parts,
            live: parts.iter(),
            ranges: &[],
            width: width(parts.len()),
        };
        if parts.len() > 1 {
            if let (Some(routes), Some(o)) = (&self.routes, target) {
                w.read_bytes += 8;
                if let Some(ranges) = routes.find(parts[0].predicate, o, w) {
                    result.ranges = ranges;
                    result.live = [].iter();
                }
            }
        }
        result
    }
}
