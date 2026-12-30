//! A group cursor on the immutable sorted columns of one predicate.
//!
//! One lower bound identifies a whole adjacency. Retain its range through
//! the degree check and any leaf reads. Only the latter touch the inverse
//! in POS. The optional finger remembers a lower bound on the next key,
//! including a gap where the previous probe found no exact match.
use super::{Column, Relation, Table, partition};
use crate::{Probe, model::TermId};
use std::{io, ops::Range};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in crate::incidence) enum RunMode {
    Reuse,
    Finger,
}

impl RunMode {
    pub(in crate::incidence) fn requested() -> Option<Self> {
        match std::env::var("TL_SEGMENT_RUNS").ok()?.as_str() {
            "reuse" => Some(Self::Reuse),
            "finger" => Some(Self::Finger),
            _ => None,
        }
    }

    pub(in crate::incidence) fn open<'a>(
        self,
        table: &'a Table,
        reverse: bool,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Option<Box<dyn Probe + 'a>> {
        if !reserve(size_of::<Cursor<'a>>()) {
            return None;
        }
        if std::env::var("TL_SEGMENT_RUNS_TRACE").as_deref() == Ok("1") {
            let mode = match self {
                Self::Reuse => "reuse",
                Self::Finger => "finger",
            };
            let order = if reverse { "POS" } else { "PSO" };
            eprintln!(
                "segment_run\tmode={mode}\torder={order}\tbytes={}",
                size_of::<Cursor<'a>>()
            );
        }
        Some(Box::new(Cursor {
            table,
            reverse,
            mode: self,
            posting: None,
        }))
    }
}

// Search in [base,end). The elements before base are known to be
// strictly smaller. A step d costs O(1 + log(d+1)) packed accesses.
fn advance(base: usize, end: usize, mut test: impl FnMut(usize) -> bool) -> usize {
    if base == end || !test(base) {
        return base;
    }
    advance_known(base, end, test)
}

// The caller already established that base is below the target. Preserve
// the galloping probe positions while avoiding a second read at base.
fn advance_known(mut base: usize, end: usize, mut test: impl FnMut(usize) -> bool) -> usize {
    let mut step = 1;
    loop {
        let hi = base.saturating_add(step).min(end);
        if hi == end || !test(hi) {
            return partition(base + 1..hi, test);
        }
        base = hi + 1;
        if base == end || !test(base) {
            return base;
        }
        step = step.saturating_mul(2);
    }
}

impl Column {
    fn successor(&self, from: Option<usize>, wanted: u64) -> usize {
        // Identity columns already have O(1) direct access.
        match from {
            Some(i) if self.code != 65 => advance(i, self.n, |j| self.at(j) < wanted),
            _ => self.lower(wanted),
        }
    }
}

struct Group {
    // All lower-bound requests in [from,key] have the same answer.
    // key=None denotes a certified empty suffix.
    from: u64,
    key: Option<u64>,
    rows: Range<usize>,
    after: usize,
    last: u64,
    successor: Option<u64>,
    index: usize,
}

impl Group {
    fn locate(frame: &Relation, reverse: bool, wanted: u64, finger: Option<usize>) -> Self {
        let keys = if reverse {
            &frame.objects
        } else {
            &frame.subjects
        };
        let at = keys.successor(finger, wanted);
        let key = (at < keys.n).then(|| keys.at(at));
        let (rows, after) = match key {
            None => (frame.len()..frame.len(), at),
            Some(_) if reverse => (frame.object_run(at), at + 1),
            Some(k) => {
                let end = frame.subjects.after(at, k);
                (at..end, end)
            }
        };
        Group {
            from: wanted,
            key,
            index: rows.start,
            rows,
            after,
            last: 0,
            successor: None,
        }
    }

    fn lower(
        &mut self,
        frame: &Relation,
        reverse: bool,
        wanted: u64,
        mode: RunMode,
    ) -> Option<u64> {
        if self.from <= wanted && self.key.is_none_or(|k| k >= wanted) {
            return self.key;
        }
        let start = (mode == RunMode::Finger && self.from <= wanted).then_some(self.after);
        *self = Self::locate(frame, reverse, wanted, start);
        self.key
    }

    fn leaf(&mut self, frame: &Relation, reverse: bool, wanted: u64, mode: RunMode) -> Option<u64> {
        // last is the inclusive low end of the certified gap. The first
        // call has no successor and a nonempty, untouched row range.
        if self.last <= wanted
            && (self.index == self.rows.end || self.successor.is_some_and(|v| v >= wanted))
        {
            return self.successor;
        }
        let mut from = 0;
        let mut next = None;
        let finger = mode == RunMode::Finger && self.last <= wanted;
        if finger && let Some(old) = self.successor {
            // The cache test failed, so old < wanted. Skip that known row.
            from = old + 1;
        }
        // Both searches narrow their bracket on each comparison. The last
        // true and false probes are the adjacent predecessor and successor.
        let before = |i| {
            let value = frame.second(reverse, i);
            if value < wanted {
                from = value + 1;
                true
            } else {
                next = Some(value);
                false
            }
        };
        self.index = if finger && self.successor.is_some() {
            advance_known(self.index, self.rows.end, before)
        } else if finger {
            advance(self.rows.start, self.rows.end, before)
        } else {
            partition(self.rows.clone(), before)
        };
        self.last = from;
        self.successor = next;
        next
    }

    fn visit(&self, frame: &Relation, reverse: bool, emit: &mut dyn FnMut(TermId)) {
        for index in self.rows.clone() {
            emit(TermId(frame.second(reverse, index)));
        }
    }

    fn len(&self) -> u64 {
        self.rows.len() as u64
    }
}

// References borrow only validated immutable extents. Each cursor has private
// position state and may change predicate or direction of motion at any call.
struct Posting<'a> {
    id: TermId,
    frame: &'a Relation,
    group: Group,
}

struct Cursor<'a> {
    table: &'a Table,
    reverse: bool,
    mode: RunMode,
    posting: Option<Posting<'a>>,
}

impl<'a> Cursor<'a> {
    fn lower(&mut self, id: TermId, target: TermId) -> io::Result<Option<TermId>> {
        let reverse = self.reverse;
        if let Some(p) = self.posting.as_mut().filter(|p| p.id == id) {
            return Ok(p
                .group
                .lower(p.frame, reverse, target.0, self.mode)
                .map(TermId));
        }
        let Some(i) = self.table.find(id.0) else {
            return Ok(None);
        };
        let frame = self.table.get(i)?;
        let group = Group::locate(frame, reverse, target.0, None);
        let answer = group.key.map(TermId);
        self.posting = Some(Posting { id, frame, group });
        Ok(answer)
    }

    // Only exact root matches may expose a degree or a leaf.
    fn group(&mut self, id: TermId, root: TermId) -> io::Result<Option<&mut Posting<'a>>> {
        if self.lower(id, root)? != Some(root) {
            return Ok(None);
        }
        Ok(self.posting.as_mut())
    }

    fn leaf(&mut self, id: TermId, root: TermId, target: TermId) -> io::Result<Option<TermId>> {
        let (reverse, mode) = (self.reverse, self.mode);
        let Some(p) = self.group(id, root)? else {
            return Ok(None);
        };
        Ok(p.group.leaf(p.frame, reverse, target.0, mode).map(TermId))
    }
}

impl Probe for Cursor<'_> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        Ok(match *prefix {
            [] => self.table.rows(),
            [p] => self
                .table
                .find(p.0)
                .map_or(0, |i| self.table.cardinality(i)),
            [p, x] => self.group(p, x)?.map_or(0, |v| v.group.len()),
            [p, x, y] => u64::from(self.leaf(p, x, y)? == Some(y)),
            _ => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "invalid triple prefix",
                ));
            }
        })
    }

    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        match *prefix {
            [] => {
                let n = self.table.len();
                let i = partition(0..n, |j| self.table.predicate(j) < target.0);
                Ok((i < n).then(|| TermId(self.table.predicate(i))))
            }
            [p] => self.lower(p, target),
            [p, x] => self.leaf(p, x, target),
            _ => Ok(None),
        }
    }

    fn visit(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        let reverse = self.reverse;
        if let Some(p) = self.group(prefix[0], prefix[1])? {
            p.group.visit(p.frame, reverse, emit);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::advance;
    use std::cell::Cell;

    #[test]
    fn skipped_runs_cost_logarithmic_comparisons() {
        for end in [0, 1, 2, 3, 15, 32, 128, 513, 1024] {
            for start in [0, end / 5, end / 2, end] {
                for cut in start..=end {
                    let charged = Cell::new(0usize);
                    assert_eq!(
                        advance(start, end, |i| {
                            assert!(i >= start && i < end);
                            charged.set(charged.get() + 1);
                            i < cut
                        }),
                        cut
                    );
                    let d = (cut - start + 1).ilog2() as usize;
                    assert!(charged.get() <= 3 * (d + 1));
                }
            }
        }
    }
}
