//! Distinct targets per subject band. The only complete edge stream
//! consists of these targets and their ordered occurrence segments.
//! An inverse route lists occupied bands, with no local row positions.
mod assembly;
mod choice;
mod inverse;
mod ordered;
pub(super) use ordered::{BandCursor, BandRule, Space};
mod owners;
mod pruning;
mod rectangle;
mod selector;
mod stream;
mod transfer;
pub(crate) use transfer::{Expansion, Flow};
mod weights;
use super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Axis, Packed},
    Policy, Strategy,
};
use crate::contract::Work;
use pruning::{Guide, Mask};
use std::{io, ops::Range};
use stream::{Hits, Stream, Writer};

pub(super) type LocalSink<'a> = &'a mut dyn FnMut(usize, &mut Work) -> bool;
const NONE: u32 = u32::MAX;

struct Ends(Packed);

impl Ends {
    /// Replace positive counts by output cursors, and pack the
    /// inclusive prefix sum minus the mandatory one per endpoint.
    fn take(counts: &mut [usize]) -> Self {
        let mut sum = 0;
        let mut values = Vec::with_capacity(counts.len());
        for (i, c) in counts.iter_mut().enumerate() {
            let n = std::mem::replace(c, sum);
            debug_assert!(n > 0);
            sum += n;
            values.push((sum - i - 1) as u64);
        }
        Self(Packed::new(&values))
    }
    fn len(&self) -> usize {
        self.0.len()
    }

    fn range(&self, i: usize, w: &mut Work) -> Range<usize> {
        let lo = if i == 0 {
            0
        } else {
            self.0.get(i - 1, w) as usize + i
        };
        lo..self.0.get(i, w) as usize + i + 1
    }
    fn save(&self, sink: &mut Sink, role: Field) -> io::Result<()> {
        self.0.save(sink, role)
    }
    fn open(src: &mut Input, n: usize, max: usize) -> io::Result<(Self, usize)> {
        let packed = Packed::open(src)?;
        guard(n > 0 && n <= max && packed.len() == n)?;
        let mut last = 0;
        for i in 0..n {
            let v = packed.get(i, &mut Work::default()) as usize;
            guard(v >= last && v <= max - n)?;
            last = v;
        }
        Ok((Self(packed), last + n))
    }
}

pub(super) struct Bands {
    bits: usize,
    occurrences: Ends,
    distinct: Ends,
    inverse: Ends,
    targets: Packed,
    tags: inverse::Inverse,
    data: Stream,
    guide: Option<Guide>,
}

pub(super) struct Batch<'a> {
    axis: &'a Axis,
    bounds: std::ops::RangeInclusive<u64>,
    stream: &'a Stream,
    occurrences: &'a Ends,
    bits: usize,
    anchor: usize,
    members: selector::Set,
}

impl Batch<'_> {
    /// A false return leaves the ID for the other source bands.
    pub(super) fn include(&mut self, id: u64, w: &mut Work) -> bool {
        if !self.bounds.contains(&id) {
            return false;
        }
        if let Some(rank) = self.axis.rank(id, w) {
            let mask = (1 << self.bits) - 1;
            self.members.insert(rank & mask, w);
        }
        true
    }

    pub(super) fn count(self, w: &mut Work) -> u64 {
        if self.members.empty() {
            return 0;
        }
        let span = self.occurrences.range(self.anchor >> self.bits, w);
        if let Some(other) = self.members.lone() {
            return self.stream.hits(span, self.anchor, other).count(w);
        }
        self.stream
            .fold(span, self.anchor, self.members.compile(self.bits), w)
    }
}

impl Bands {
    fn segment(&self, tag: usize, col: usize, w: &mut Work) -> Range<usize> {
        let group = self.tags.group(tag);
        if let Some(first) = self
            .tags
            .start(tag, col, |w| self.occurrences.range(group, w), w)
        {
            first..self.data.finish_at(first, w)
        } else {
            let entries = self.distinct.range(group, w);
            let q = self.locate(&entries, col, w);
            self.data.position(q, w)..self.data.position(q + 1, w)
        }
    }

    pub(super) fn batch<'a>(&'a self, axis: &'a Axis, anchor: usize, w: &mut Work) -> Batch<'a> {
        w.read_bytes += 5;
        let width = 1 << self.bits;
        let start = anchor & !(width - 1);
        let end = (start + width).min(axis.len());
        Batch {
            axis,
            anchor,
            stream: &self.data,
            occurrences: &self.occurrences,
            bits: self.bits,
            members: selector::Set::default(),
            bounds: axis.id(start, w)..=axis.id(end - 1, w),
        }
    }

    pub(super) fn build(
        dims: [usize; 2],
        mut pairs: Vec<[u32; 2]>,
        policy: Policy,
        demand: impl Fn(usize, usize) -> u16,
    ) -> Self {
        let bits = choice::choose(dims, &pairs, policy, &demand);
        let groups = dims[0].div_ceil(1 << bits);
        let mut occurrence_at = vec![0; groups];
        let mut target_at = vec![0; groups];
        let mut head = vec![NONE; dims[1]];
        // Prepending from the end preserves source order per target.
        // The chain head identifies the target, freeing each old target
        // slot for a next-occurrence link in the consumed input.
        for slot in (0..pairs.len()).rev() {
            let [row, col] = pairs[slot];
            let g = (row as usize) >> bits;
            let next = std::mem::replace(&mut head[col as usize], slot as u32);
            pairs[slot][1] = next;
            occurrence_at[g] += 1;
            if next == NONE || pairs[next as usize][0] >> bits != row >> bits {
                target_at[g] += 1;
            }
        }
        let n = target_at.iter().sum();
        let occurrences = Ends::take(&mut occurrence_at);
        let distinct = Ends::take(&mut target_at);
        let mut targets = vec![0; n];
        let fast = policy.strategy.addressed();
        let guided = policy.strategy == Strategy::Pruned;
        let mut tags = inverse::Writer::new(fast, groups, dims[1], pairs.len(), n);
        let mut inverse_count = Vec::with_capacity(dims[1]);
        let mut data = Writer::new(bits, pairs.len());
        for (column, mut slot) in head.into_iter().enumerate() {
            let mut active = 0;
            let mut start = None;
            while slot != NONE {
                let [row, next] = pairs[slot as usize];
                let g = (row as usize) >> bits;
                let last = next == NONE || pairs[next as usize][0] >> bits != row >> bits;
                start.get_or_insert(occurrence_at[g]);
                data.push(occurrence_at[g], row as usize, last);
                if guided {
                    // The next pointer is now dead. This input slot is
                    // still in source order, ready for row-level pricing.
                    pairs[slot as usize][1] = (occurrence_at[g] / 64) as u32;
                }
                occurrence_at[g] += 1;
                if last {
                    targets[target_at[g]] = column as u64;
                    target_at[g] += 1;
                    tags.append(g, column, start.take().unwrap()..occurrence_at[g]);
                    active += 1;
                }
                slot = next;
            }
            inverse_count.push(active);
        }
        let inverse = Ends::take(&mut inverse_count);
        let result = Self {
            bits,
            occurrences,
            distinct,
            inverse,
            targets: Packed::new(&targets),
            tags: tags.finish(groups, dims[1]),
            data: data.finish(),
            guide: guided.then(|| Guide::build(bits, &pairs, policy.prices, |i| demand(0, i))),
        };
        debug_assert_eq!(
            choice::price(bits, dims, pairs.len(), n, fast)
                + result.guide.as_ref().map_or(0, Guide::bytes),
            result.encoded_bytes()
        );
        result
    }

    fn encoded_bytes(&self) -> usize {
        let mut sink = Sink::new(None).unwrap();
        self.save(&mut sink).unwrap();
        let s = sink.finish().unwrap();
        (s.payload + s.navigation + s.replicas + s.framing) as usize - 16
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        let kind = if self.guide.is_some() {
            7
        } else {
            self.tags.kind()
        };
        sink.put(&[kind, self.bits as u8], Field::Frame)?;
        self.occurrences.save(sink, Field::Data)?;
        self.distinct.save(sink, Field::Index)?;
        self.inverse.save(sink, Field::Index)?;
        self.targets.save(sink, Field::Data)?;
        self.tags.save(sink)?;
        self.data.save(sink)?;
        if let Some(g) = &self.guide {
            g.save(sink)?;
        }
        Ok(())
    }

    pub(super) fn open(
        src: &mut Input,
        dims: [usize; 2],
        count: usize,
        kind: u8,
    ) -> io::Result<Self> {
        let bits = usize::from(src.u8()?);
        guard(bits <= choice::MAX_BITS)?;
        let groups = dims[0].div_ceil(1 << bits);
        let (occurrences, n) = Ends::open(src, groups, count)?;
        guard(n == count)?;
        let (distinct, m) = Ends::open(src, groups, count)?;
        guard(m >= dims[1])?;
        let (inverse, t) = Ends::open(src, dims[1], count)?;
        guard(t == m)?;
        let targets = Packed::open(src)?;
        let tags = inverse::Inverse::open(src, kind >= 6, groups, dims[1], count, m)?;
        guard(targets.len() == m)?;
        let mut w = Work::default();
        for i in 0..m {
            guard(targets.get(i, &mut w) < dims[1] as u64)?;
        }
        let data = Stream::open(src, bits, count, m)?;
        let guide = if kind == 7 {
            Some(Guide::open(src, dims[0], bits, &occurrences)?)
        } else {
            None
        };
        Ok(Self {
            guide,
            bits,
            occurrences,
            distinct,
            inverse,
            targets,
            tags,
            data,
        })
    }

    fn locate(&self, range: &Range<usize>, rank: usize, w: &mut Work) -> usize {
        lower(range.start, range.end, |i| {
            self.targets.get(i, w) < rank as u64
        })
    }

    fn row_span(
        &self,
        row: usize,
        limits: Range<usize>,
        w: &mut Work,
    ) -> (Range<usize>, Option<Mask<'_>>) {
        let g = row >> self.bits;
        let span = self.occurrences.range(g, w);
        if limits.is_empty() {
            return (0..0, None);
        }
        let mask = self
            .guide
            .as_ref()
            .and_then(|guide| guide.find(row, &span, w));
        w.read_bytes += 4;
        if limits.start == 0 && limits.end == self.inverse.len() {
            return (span, mask);
        }
        let entries = self.distinct.range(g, w);
        let locate = |rank, w: &mut Work| {
            let q = self.locate(&entries, rank, w);
            if q == entries.start {
                span.start
            } else if q == entries.end {
                span.end
            } else {
                self.data.position(q, w)
            }
        };
        (locate(limits.start, w)..locate(limits.end, w), mask)
    }

    pub(super) fn stripe(
        &self,
        side: usize,
        origin: usize,
        limits: Range<usize>,
        w: &mut Work,
    ) -> BandStripe<'_> {
        w.read_bytes += 1;
        let route = if side == 0 {
            let (range, mask) = self.row_span(origin, limits, w);
            let hits = self.data.hits(range.clone(), origin, origin).pruned(mask);
            Path::Row {
                range,
                origin,
                hits,
            }
        } else {
            let mut tags = self.inverse.range(origin, w);
            if limits.start >> self.bits != 0 {
                tags.start = lower(tags.start, tags.end, |i| {
                    self.tags.group(self.tags.tag(i, w)) < (limits.start >> self.bits)
                });
            }
            Path::Column {
                origin,
                tags,
                limits,
                base: 0,
                slots: 0..0,
            }
        };
        BandStripe {
            grid: self,
            route,
            pending: None,
        }
    }
}

enum Path<'a> {
    Row {
        range: Range<usize>,
        origin: usize,
        hits: Hits<'a>,
    },
    Column {
        origin: usize,
        tags: Range<usize>,
        limits: Range<usize>,
        base: usize,
        slots: Range<usize>,
    },
}

pub(super) struct BandStripe<'a> {
    grid: &'a Bands,
    route: Path<'a>,
    pending: Option<usize>,
}

impl BandStripe<'_> {
    fn pull(&mut self, w: &mut Work) -> Option<usize> {
        let matrix = self.grid;
        match &mut self.route {
            Path::Row { hits, .. } => Some(matrix.targets.get(hits.next(w)?, w) as usize),
            Path::Column {
                origin,
                tags,
                limits,
                base,
                slots,
            } => loop {
                for slot in slots.by_ref() {
                    let rank = *base + matrix.data.local(slot, w);
                    if rank >= limits.end {
                        return None;
                    }
                    if rank >= limits.start {
                        return Some(rank);
                    }
                }
                let tag = matrix.tags.tag(tags.next()?, w);
                let group = matrix.tags.group(tag);
                *base = group << matrix.bits;
                if *base >= limits.end {
                    return None;
                }
                *slots = matrix.segment(tag, *origin, w);
            },
        }
    }

    pub(super) fn next(&mut self, w: &mut Work) -> Option<usize> {
        self.pending.take().or_else(|| self.pull(w))
    }

    pub(super) fn word(&mut self, w: &mut Work) -> Option<(usize, u64)> {
        let first = self.next(w)?;
        let base = first & !63;
        let mut bits = 1u64 << (first - base);
        while let Some(rank) = self.pull(w) {
            if rank >= base + 64 {
                self.pending = Some(rank);
                break;
            }
            bits |= 1u64 << (rank - base);
        }
        Some((base, bits))
    }

    pub(super) fn count(&mut self, w: &mut Work) -> u64 {
        if let Path::Row { hits, .. } = &mut self.route {
            return hits.count(w);
        }
        let mut total = 0;
        while self.next(w).is_some() {
            total += 1
        }
        total
    }

    pub(super) fn together(
        &self,
        other: &Self,
        w: &mut Work,
        mut send: Option<LocalSink<'_>>,
    ) -> Option<u64> {
        let (
            Path::Row {
                range,
                origin: a,
                hits: u,
            },
            Path::Row {
                range: r,
                origin: b,
                hits: v,
            },
        ) = (&self.route, &other.route)
        else {
            return None;
        };
        if !std::ptr::eq(self.grid, other.grid) || range != r {
            return None;
        }
        let mut hits = self.grid.data.hits(range.clone(), *a, *b).combined(u, v);
        let Some(emit) = send.as_mut() else {
            return Some(hits.count(w));
        };
        let mut total = 0;
        while let Some(q) = hits.next(w) {
            total += 1;
            if !emit(self.grid.targets.get(q, w) as usize, w) {
                break;
            }
        }
        Some(total)
    }
}

#[cfg(test)]
mod tests;
