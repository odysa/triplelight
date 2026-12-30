//! Remove the predicate from a prefix to obtain a contiguous pair range
//! inside each participating relation. Reinserting the constant predicate
//! preserves each stream's order, so even SOP and OSP need no sorting or spill.
use super::relation::{Relation, Table};
use crate::model::{Perm, TermId, TripleBatch};
use std::{cmp::Reverse, collections::BinaryHeap, io, ops::Range};

type Key = [TermId; 3];
type Batches<'a> = Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a>;
const BATCH: usize = 4096;

#[derive(Clone, Copy)]
struct Layout {
    predicate: usize,
    object_first: bool,
}

impl Layout {
    fn new(perm: Perm) -> Self {
        let predicate = match perm {
            Perm::Pso | Perm::Pos => 0,
            Perm::Spo | Perm::Ops => 1,
            Perm::Sop | Perm::Osp => 2,
        };
        Self {
            predicate,
            object_first: matches!(perm, Perm::Pos | Perm::Ops | Perm::Osp),
        }
    }

    fn row(self, p: TermId, [a, b]: [u64; 2]) -> Key {
        match self.predicate {
            0 => [p, TermId(a), TermId(b)],
            1 => [TermId(a), p, TermId(b)],
            _ => [TermId(a), TermId(b), p],
        }
    }
}

#[derive(Clone, Copy)]
struct Cut {
    layout: Layout,
    predicate: Option<u64>,
    pair: [u64; 2],
    bound: usize,
    lower: Option<u64>,
}

impl Cut {
    fn new(perm: Perm, prefix: &[TermId], from: Option<TermId>) -> io::Result<Self> {
        if prefix.len() > 3 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid triple prefix",
            ));
        }
        let layout = Layout::new(perm);
        let mut pair = [0; 2];
        let mut bound = 0;
        for (i, id) in prefix.iter().enumerate() {
            if i != layout.predicate {
                pair[bound] = id.0;
                bound += 1;
            }
        }
        Ok(Self {
            layout,
            predicate: prefix.get(layout.predicate).map(|id| id.0),
            pair,
            bound,
            lower: from.filter(|_| prefix.len() < 3).map(|id| id.0),
        })
    }

    fn predicate_next(self) -> bool {
        self.predicate.is_none() && self.bound == self.layout.predicate
    }

    fn indices(self, table: &Table) -> Range<usize> {
        if let Some(id) = self.predicate {
            return table.find(id).map_or(0..0, |i| i..i + 1);
        }
        let n = table.len();
        if self.predicate_next()
            && let Some(target) = self.lower
        {
            let (mut lo, mut hi) = (0, n);
            while lo < hi {
                let mid = lo + (hi - lo) / 2;
                if table.predicate(mid) < target {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
            }
            return lo..n;
        }
        0..n
    }

    fn span(self, rows: &Relation) -> Range<usize> {
        let reverse = self.layout.object_first;
        let prefix = &self.pair[..self.bound];
        let mut range = if prefix.is_empty() {
            0..rows.len()
        } else {
            rows.range(reverse, prefix)
        };
        if !range.is_empty()
            && !self.predicate_next()
            && let Some(target) = self.lower
        {
            range.start = rows.seek(reverse, prefix, target);
        }
        range
    }

    fn count_at(self, table: &Table, i: usize) -> io::Result<u64> {
        if self.bound == 0 {
            return Ok(table.cardinality(i));
        }
        Ok(self.span(table.get(i)?).len() as u64)
    }

    fn rows(self, table: &Table, i: usize) -> io::Result<impl Iterator<Item = Key> + '_> {
        let p = TermId(table.predicate(i));
        let relation = table.get(i)?;
        let layout = self.layout;
        Ok(self
            .span(relation)
            .map(move |rank| layout.row(p, relation.pair(layout.object_first, rank))))
    }
}

pub(super) fn count(table: &Table, perm: Perm, prefix: &[TermId]) -> io::Result<u64> {
    if prefix.is_empty() {
        return Ok(table.rows());
    }
    let cut = Cut::new(perm, prefix, None)?;
    let mut total = 0_u64;
    for i in cut.indices(table) {
        total = total.checked_add(cut.count_at(table, i)?).ok_or_else(|| {
            io::Error::new(io::ErrorKind::InvalidData, "incidence count overflow")
        })?;
    }
    Ok(total)
}

pub(super) fn seek(
    table: &Table,
    perm: Perm,
    prefix: &[TermId],
    target: TermId,
) -> io::Result<Option<TermId>> {
    if prefix.len() >= 3 {
        return Ok(None);
    }
    let cut = Cut::new(perm, prefix, Some(target))?;
    let mut best = None;
    for i in cut.indices(table) {
        if cut.predicate_next() {
            if cut.count_at(table, i)? != 0 {
                return Ok(Some(TermId(table.predicate(i))));
            }
        } else {
            let relation = table.get(i)?;
            if let Some(rank) = cut.span(relation).next() {
                let candidate = TermId(relation.pair(cut.layout.object_first, rank)[cut.bound]);
                if candidate == target {
                    return Ok(Some(target));
                }
                if best.is_none_or(|old| candidate < old) {
                    best = Some(candidate);
                }
            }
        }
    }
    Ok(best)
}

// The heap holds only the current key and a cursor index per relation.
// Replacing the root advances one stream and performs just one sift.
fn merged<T: Ord + Copy, I: Iterator<Item = T>>(
    sources: impl IntoIterator<Item = io::Result<I>>,
) -> io::Result<impl Iterator<Item = T>> {
    let mut streams = Vec::new();
    let mut heads = Vec::new();
    for source in sources {
        let mut stream = source?;
        if let Some(first) = stream.next() {
            heads.push(Reverse((first, streams.len())));
            streams.push(stream);
        }
    }
    let mut queue = BinaryHeap::from(heads);
    Ok(std::iter::from_fn(move || {
        let mut top = queue.peek_mut()?;
        let Reverse((value, i)) = *top;
        if let Some(next) = streams[i].next() {
            *top = Reverse((next, i));
        } else {
            std::collections::binary_heap::PeekMut::pop(top);
        }
        Some(value)
    }))
}

fn batch(input: &mut impl Iterator<Item = Key>) -> Option<TripleBatch> {
    let first = input.next()?;
    let n = input.size_hint().1.unwrap_or(BATCH).min(BATCH - 1) + 1;
    let mut out = TripleBatch {
        cols: std::array::from_fn(|_| Vec::with_capacity(n)),
    };
    for [a, b, c] in std::iter::once(first).chain(input.take(BATCH - 1)) {
        out.cols[0].push(a);
        out.cols[1].push(b);
        out.cols[2].push(c);
    }
    Some(out)
}

fn prepare(table: &Table, cut: Cut) -> Batches<'_> {
    let mut indices = cut.indices(table);
    if cut.predicate.is_some() || cut.predicate_next() {
        // All keys before the predicate are fixed. Later predicates are
        // opened only when needed. A LIMIT may never touch them.
        let mut active = None;
        return Box::new(std::iter::from_fn(move || {
            loop {
                if let Some(rows) = &mut active
                    && let Some(next) = batch(rows)
                {
                    return Some(Ok(next));
                }
                let i = indices.next()?;
                match cut.rows(table, i) {
                    Ok(rows) => active = Some(rows),
                    Err(e) => {
                        indices = 0..0;
                        return Some(Err(e));
                    }
                }
            }
        }));
    }

    // A free S/O key precedes the predicate. Interleave streams by the
    // complete requested key, including the predicate tie-break.
    // Defer even the head reads until the caller asks for the first batch.
    // A failed initialization surfaces once, then leaves an empty iterator.
    let mut pending = Some(indices);
    let mut rows = None;
    Box::new(std::iter::from_fn(move || {
        if let Some(run) = pending.take() {
            match merged(run.map(move |i| cut.rows(table, i))) {
                Ok(heap) => rows = Some(heap),
                Err(error) => return Some(Err(error)),
            }
        }
        rows.as_mut().and_then(batch).map(Ok)
    }))
}

pub(super) fn scan<'a>(
    table: &'a Table,
    perm: Perm,
    prefix: &[TermId],
    from: Option<TermId>,
) -> Batches<'a> {
    match Cut::new(perm, prefix, from) {
        Ok(cut) => prepare(table, cut),
        Err(e) => Box::new(std::iter::once(Err(e))),
    }
}

pub(super) fn first_keys(table: &Table, perm: Perm) -> io::Result<Vec<TermId>> {
    let layout = Layout::new(perm);
    if layout.predicate == 0 {
        return Ok((0..table.len())
            .filter(|&i| table.cardinality(i) != 0)
            .map(|i| TermId(table.predicate(i)))
            .collect());
    }
    let sources = (0..table.len()).map(|i| {
        table
            .get(i)
            .map(|relation| relation.first_keys(layout.object_first))
    });
    let mut result = Vec::new();
    for id in merged(sources)? {
        let key = TermId(id);
        if result.last() != Some(&key) {
            // The trait requires the result vector. Cap slack on large
            // domains instead of doubling a multi-gigabyte allocation.
            if result.len() == result.capacity() {
                let extra = result.len().clamp(64, 1 << 23);
                result.try_reserve_exact(extra).map_err(io::Error::other)?;
            }
            result.push(key);
        }
    }
    Ok(result)
}

// For a predicate in either of the two bound columns, the tail is an
// adjacency slice. With the predicate last, a given (S,O) can contribute
// at most once per predicate, in table order.
enum Tail<'a> {
    Adjacency {
        relation: &'a Relation,
        reverse: bool,
        range: Range<usize>,
    },
    Predicates(Vec<TermId>),
}

impl<'a> Tail<'a> {
    fn open(
        table: &'a Table,
        perm: Perm,
        prefix: &[TermId; 2],
        check: &dyn Fn(),
    ) -> io::Result<Self> {
        let cut = Cut::new(perm, prefix, None)?;
        check();
        if let Some(predicate) = cut.predicate {
            let Some(i) = table.find(predicate) else {
                return Ok(Self::Predicates(Vec::new()));
            };
            let relation = table.get_checked(i, check)?;
            return Ok(Self::Adjacency {
                relation,
                reverse: cut.layout.object_first,
                range: cut.span(relation),
            });
        }
        let mut result = Vec::new();
        for i in 0..table.len() {
            check();
            // Both fields precede this unbound predicate. Determining
            // membership always needs the frame, even for a single row.
            if !cut.span(table.get_checked(i, check)?).is_empty() {
                result.push(TermId(table.predicate(i)));
            }
        }
        Ok(Self::Predicates(result))
    }

    fn len(&self) -> usize {
        match self {
            Self::Adjacency { range, .. } => range.len(),
            Self::Predicates(ids) => ids.len(),
        }
    }

    fn at(&self, rank: usize) -> TermId {
        match self {
            Self::Adjacency {
                relation,
                reverse,
                range,
            } => TermId(relation.pair(*reverse, range.start + rank)[1]),
            Self::Predicates(ids) => ids[rank],
        }
    }
}

pub(super) fn visit_all(
    table: &Table,
    perm: Perm,
    prefix: &[TermId; 2],
    emit: &mut dyn FnMut(TermId),
) -> io::Result<()> {
    let tail = Tail::open(table, perm, prefix, &|| {})?;
    for rank in 0..tail.len() {
        emit(tail.at(rank));
    }
    Ok(())
}

pub(super) fn visit(
    table: &Table,
    perm: Perm,
    prefix: &[TermId; 2],
    degree: u64,
    ranges: &[Range<u64>],
    check: &dyn Fn(),
    emit: &mut dyn FnMut(u64, TermId),
) -> io::Result<()> {
    let mut end = 0;
    for (i, span) in ranges.iter().enumerate() {
        if i.is_multiple_of(256) {
            check();
        }
        if span.start < end || span.end < span.start || span.end > degree {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid tail ranks",
            ));
        }
        end = span.end;
    }
    let tail = Tail::open(table, perm, prefix, check)?;
    if tail.len() as u64 != degree {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "tail ranks disagree with incidence degree",
        ));
    }
    // Exactly validated against a usize-length slice before any output.
    for span in ranges {
        check();
        for rank in span.clone() {
            if rank.is_multiple_of(256) {
                check();
            }
            emit(rank, tail.at(rank as usize));
        }
    }
    check();
    Ok(())
}
