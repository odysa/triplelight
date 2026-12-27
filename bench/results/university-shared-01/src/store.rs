//! Global directory over predicate bodies. Every body is stored once.
//! Predicates retain their canonical local slots in a shared component.
use crate::{
    Family, Input, JoinStats, KEY, MAX, Out, Result, Segments, Source, Twin, check, crc,
    planner::Part,
};
use std::cmp::{Ordering, Reverse};
use std::collections::BinaryHeap;
use std::ops::Range;
const MAGIC: &[u8; 8] = b"OWN133.1";
const SLOT: usize = 48;
const HEAD: usize = 32;
const CAP: usize = 12;
const LIMIT: usize = 256 << 20;
pub const ORDERS: [[usize; 3]; 6] = [
    [0, 1, 2],
    [0, 2, 1],
    [1, 0, 2],
    [1, 2, 0],
    [2, 0, 1],
    [2, 1, 0],
];
#[derive(Clone, Copy)]
struct Locator {
    p: u64,
    n: usize,
    kind: usize,
    slot: usize,
    start: usize,
    len: usize,
    split: usize,
    index: usize,
}
impl Locator {
    fn emit(self, o: &mut Out) {
        o.number(self.p as usize);
        o.number(self.n);
        o.number(self.kind);
        o.number(self.slot);
        o.long(self.start as u64);
        o.long(self.len as u64);
        o.long(self.split as u64);
        o.number(self.index);
        o.number(0)
    }
    fn read(b: &mut Input<'_>) -> Result<Self> {
        let p = b.number()? as u64;
        let n = b.number()?;
        let kind = b.number()?;
        let slot = b.number()?;
        let mut long = || usize::try_from(b.long()?).map_err(|_| "platform width");
        let start = long()?;
        let len = long()?;
        let split = long()?;
        let index = b.number()?;
        check(
            b.number()? == 0
                && p <= KEY
                && (1..=MAX).contains(&n)
                && kind <= 2
                && slot < CAP
                && index < CAP,
        )?;
        Ok(Self {
            p,
            n,
            kind,
            slot,
            start,
            len,
            split,
            index,
        })
    }
}
enum Body {
    Pages(Box<Twin>),
    Family(Box<Family>),
    Strip(Box<Segments>),
}
pub fn body_slot() -> usize {
    size_of::<Body>()
}
impl Body {
    fn read(v: Locator, raw: &[u8]) -> Result<Self> {
        match v.kind {
            0 => {
                check(v.split > 0 && v.split < raw.len())?;
                let (a, b) = raw.split_at(v.split);
                Ok(Self::Pages(Box::new(Twin::new(a, b, v.n)?)))
            }
            1 if v.split == 0 => Ok(Self::Family(Box::new(Family::read(raw)?))),
            2 if v.split == 0 => Ok(Self::Strip(Box::new(Segments::read(raw)?))),
            _ => Err("invalid body"),
        }
    }
    fn labels(&self, p: u64, n: usize) -> Vec<(u64, usize)> {
        match self {
            Self::Pages(_) => vec![(p, n)],
            Self::Family(q) => q.owners(),
            Self::Strip(q) => vec![q.owner()],
        }
    }
    fn retained(&self) -> usize {
        match self {
            Self::Pages(q) => q.retained(),
            Self::Family(q) => q.retained(),
            Self::Strip(q) => q.retained(),
        }
    }
    fn at(&self, slot: usize, rev: bool, j: usize) -> [u64; 2] {
        match self {
            Self::Pages(q) => q.at(rev, j),
            Self::Family(q) => q.at(slot, rev, j),
            Self::Strip(q) => q.at(rev, j),
        }
    }
    fn lower(&self, slot: usize, rev: bool, pair: [u64; 2]) -> usize {
        match self {
            Self::Pages(q) => q.lower(rev, pair),
            Self::Family(q) => q.lower(slot, rev, pair),
            Self::Strip(q) => q.lower(rev, pair),
        }
    }
}
#[derive(Clone, Copy)]
struct Entry {
    p: u64,
    n: usize,
    index: usize,
    slot: usize,
}
pub struct Store {
    directory: Vec<Entry>,
    bodies: Vec<Body>,
}
#[derive(Default)]
pub struct CountStats {
    pub grouped: usize,
    pub fallback: usize,
    pub ordinals: usize,
    pub ranks: usize,
    pub conflicts: usize,
    pub leaps: usize,
}
fn rev_axis(order: [usize; 3]) -> bool {
    order[0] == 2 || order[0] == 1 && order[1] == 2
}
impl Store {
    pub fn emit(src: &[Source], parts: &[Part], wire: usize, live: usize) -> Result<Vec<u8>> {
        let n = src.len();
        check((1..=CAP).contains(&n))?;
        let mut loc = vec![None; n];
        let mut offset = HEAD + SLOT * n;
        for (index, part) in parts.iter().enumerate() {
            let owners: Vec<_> = src
                .iter()
                .enumerate()
                .filter(|(j, _)| part.mask >> j & 1 != 0)
                .collect();
            if owners.is_empty() {
                return Err("unused part");
            }
            let first = owners[0].1;
            let tags = match part.kind {
                0 => vec![(first.p, first.pso.len())],
                1 => Family::read(&part.body)?.owners(),
                2 => vec![Segments::read(&part.body)?.owner()],
                _ => return Err("body kind"),
            };
            check(owners.len() == tags.len())?;
            for (i, owner) in owners {
                let p = owner.p;
                let rows = owner.pso.len();
                let slot = tags
                    .iter()
                    .position(|v| *v == (p, rows))
                    .ok_or("owner mapping")?;
                check(loc[i].is_none())?;
                loc[i] = Some(Locator {
                    p,
                    n: rows,
                    kind: part.kind,
                    slot,
                    start: offset,
                    len: part.body.len(),
                    split: part.split,
                    index,
                })
            }
            offset += part.body.len();
        }
        check(offset + 4 <= LIMIT && offset == HEAD + SLOT * n + wire)?;
        let mut out = Out(Vec::with_capacity(offset + 4));
        out.0.extend_from_slice(MAGIC);
        out.number(n);
        out.number(SLOT);
        out.long(src.iter().map(|s| s.pso.len() as u64).sum());
        out.number(parts.len());
        out.number(0);
        for item in loc {
            item.ok_or("coverage gap")?.emit(&mut out)
        }
        for a in parts {
            out.0.extend_from_slice(&a.body)
        }
        let hash = crc(&out.0);
        out.number(hash as usize);
        check(out.0.len() == offset + 4)?;
        let v = Self::read(&out.0)?;
        check(v.retained() == live + size_of::<Self>() + n * size_of::<Entry>())?;
        Ok(out.0)
    }
    pub fn read(raw: &[u8]) -> Result<Self> {
        check((HEAD + SLOT + 4..=LIMIT).contains(&raw.len()))?;
        let (bytes, tag) = raw.split_at(raw.len() - 4);
        check(crc(bytes) == u32::from_le_bytes(tag.try_into().unwrap()))?;
        let mut input = Input(bytes);
        check(input.take(8)? == MAGIC)?;
        let n = input.number()?;
        check((1..=CAP).contains(&n) && input.number()? == SLOT)?;
        let rows = input.long()?;
        let count = input.number()?;
        check((1..=n).contains(&count) && input.number()? == 0)?;
        let mut directory: Vec<Entry> = Vec::with_capacity(n);
        let mut bodies = Vec::with_capacity(count);
        let mut offset = HEAD + SLOT * n;
        let mut refs: Vec<(Locator, Vec<(u64, usize)>, usize)> = Vec::new();
        for _ in 0..n {
            let d = Locator::read(&mut input)?;
            check(
                d.index <= bodies.len()
                    && d.index < count
                    && directory.last().is_none_or(|r| r.p < d.p),
            )?;
            if d.index == bodies.len() {
                check(
                    d.start == offset
                        && offset <= bytes.len()
                        && d.len > 0
                        && d.len <= bytes.len() - offset,
                )?;
                let body = Body::read(d, &bytes[offset..offset + d.len])?;
                let tags = body.labels(d.p, d.n);
                check(!tags.is_empty() && tags.len() <= n)?;
                refs.push((d, tags, 0));
                bodies.push(body);
                offset += d.len
            }
            let (prior, tags, used) = &mut refs[d.index];
            check(
                (prior.kind, prior.start, prior.len, prior.split)
                    == (d.kind, d.start, d.len, d.split)
                    && tags.get(d.slot) == Some(&(d.p, d.n))
                    && *used >> d.slot & 1 == 0,
            )?;
            *used |= 1 << d.slot;
            directory.push(Entry {
                p: d.p,
                n: d.n,
                index: d.index,
                slot: d.slot,
            })
        }
        check(
            bodies.len() == count
                && offset == bytes.len()
                && directory.iter().map(|v| v.n as u64).sum::<u64>() == rows
                && refs
                    .iter()
                    .all(|(_, v, mask)| *mask == (1usize << v.len()) - 1),
        )?;
        Ok(Self { directory, bodies })
    }
    pub fn retained(&self) -> usize {
        size_of::<Self>()
            + self.directory.capacity() * size_of::<Entry>()
            + self.bodies.capacity() * body_slot()
            + self.bodies.iter().map(Body::retained).sum::<usize>()
    }
    pub fn counts(&self) -> [usize; 3] {
        let mut out = [0; 3];
        for a in &self.directory {
            out[match self.bodies[a.index] {
                Body::Pages(_) => 0,
                Body::Family(_) => 1,
                Body::Strip(_) => 2,
            }] += a.n
        }
        out
    }
    pub fn at(&self, i: usize, rev: bool, j: usize) -> [u64; 2] {
        let v = self.directory[i];
        self.bodies[v.index].at(v.slot, rev, j)
    }
    pub fn lower(&self, i: usize, rev: bool, key: [u64; 2]) -> usize {
        let v = self.directory[i];
        self.bodies[v.index].lower(v.slot, rev, key)
    }
    fn ordinal(&self, i: usize, o: [usize; 3], t: [u64; 3]) -> usize {
        let reverse = rev_axis(o);
        let e = self.directory[i];
        if o[0] == 1 {
            match e.p.cmp(&t[0]) {
                Ordering::Less => e.n,
                Ordering::Greater => 0,
                Ordering::Equal => self.lower(i, reverse, [t[1], t[2]]),
            }
        } else if o[1] == 1 {
            let suffix = match e.p.cmp(&t[1]) {
                Ordering::Less => u64::MAX,
                Ordering::Greater => 0,
                Ordering::Equal => t[2],
            };
            self.lower(i, reverse, [t[0], suffix])
        } else {
            let pair = [t[0], t[1]];
            let j = self.lower(i, reverse, pair);
            j + usize::from(j < e.n && e.p < t[2] && self.at(i, reverse, j) == pair)
        }
    }
    fn arrange(&self, i: usize, o: [usize; 3], j: usize) -> [u64; 3] {
        let [a, b] = self.at(i, rev_axis(o), j);
        let p = self.directory[i].p;
        if o[0] == 1 {
            [p, a, b]
        } else if o[1] == 1 {
            [a, p, b]
        } else {
            [a, b, p]
        }
    }
    pub fn seek(&self, o: [usize; 3], target: [u64; 3]) -> Option<[u64; 3]> {
        (0..self.directory.len())
            .filter_map(|i| {
                let j = self.ordinal(i, o, target);
                (j < self.directory[i].n).then(|| self.arrange(i, o, j))
            })
            .min()
    }
    pub fn prefix(&self, o: [usize; 3], prefix: &[u64]) -> usize {
        if prefix.len() == 3 {
            return usize::from(
                self.seek(o, prefix.try_into().unwrap())
                    .as_ref()
                    .is_some_and(|q| q == prefix),
            );
        }
        let mut lo = [0; 3];
        let mut hi = [u64::MAX; 3];
        lo[..prefix.len()].copy_from_slice(prefix);
        hi[..prefix.len()].copy_from_slice(prefix);
        (0..self.directory.len())
            .map(|i| self.ordinal(i, o, hi) - self.ordinal(i, o, lo))
            .sum()
    }
    pub fn scan(
        &self,
        o: [usize; 3],
        start: [u64; 3],
        limit: usize,
        mut visit: impl FnMut(usize, [u64; 3]),
    ) {
        let mut heap = BinaryHeap::with_capacity(self.directory.len());
        for (i, e) in self.directory.iter().enumerate() {
            let j = self.ordinal(i, o, start);
            if j < e.n {
                heap.push(Reverse((self.arrange(i, o, j), i, j)))
            }
        }
        for _ in 0..limit {
            let Some(Reverse((q, i, k))) = heap.pop() else {
                break;
            };
            visit(i, q);
            let j = k + 1;
            if j < self.directory[i].n {
                heap.push(Reverse((self.arrange(i, o, j), i, j)))
            }
        }
    }
    /// Each fixed predicate/object posting is a set of subjects. A single
    /// family collapses the intersection to at most one descendant node.
    pub fn common(
        &self,
        filters: &[(usize, u64)],
        bounds: Range<u64>,
        stats: &mut CountStats,
    ) -> usize {
        if bounds.is_empty() || filters.is_empty() {
            return 0;
        }
        let index = self.directory[filters[0].0].index;
        if let Body::Family(q) = &self.bodies[index] {
            if filters
                .iter()
                .all(|&(i, _)| self.directory[i].index == index)
            {
                let local: Vec<_> = filters
                    .iter()
                    .map(|&(i, k)| (self.directory[i].slot, k))
                    .collect();
                let mut s = JoinStats {
                    ordinals: 0,
                    ranks: 0,
                    contradictions: 0,
                };
                let answer = q.conjunction(&local, bounds, &mut s);
                stats.grouped += 1;
                stats.ordinals += s.ordinals;
                stats.ranks += s.ranks;
                stats.conflicts += s.contradictions;
                return answer;
            }
        }
        stats.fallback += 1;
        let mut next = bounds.start;
        let mut hits = 0;
        'outer: while next < bounds.end {
            for &(i, o) in filters {
                let j = self.lower(i, true, [o, next]);
                stats.leaps += 1;
                if j == self.directory[i].n {
                    return hits;
                }
                let [key, s] = self.at(i, true, j);
                if key != o || s >= bounds.end {
                    return hits;
                }
                if s != next {
                    next = s;
                    continue 'outer;
                }
            }
            hits += 1;
            next += 1;
        }
        hits
    }
    pub fn paired_box(
        &self,
        i: usize,
        j: usize,
        x: Range<u64>,
        y: Range<u64>,
        z: Range<u64>,
        stats: &mut crate::Visits,
    ) -> Option<usize> {
        let a = self.directory[i];
        let b = self.directory[j];
        if a.index != b.index || a.slot == b.slot {
            return None;
        }
        let Body::Family(q) = &self.bodies[a.index] else {
            return None;
        };
        match (a.slot, b.slot) {
            (0, 1) => q.compressed_box(x, y, z, stats).ok(),
            (1, 0) => q.compressed_box(x, z, y, stats).ok(),
            _ => None,
        }
    }
}
