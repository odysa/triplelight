//! Complete, strict scans. PSO merges one stream per subject.
//! SOP and OSP merge at most one stream per predicate. An entry
//! carries its next slot, so the heaps need no side tables.
use super::{invalid, PointIndex, Work};
use crate::contract::{Order, Triple};
use std::{cmp::Reverse, collections::BinaryHeap, io};

type Subject = (u64, u32, u32);
type Group = (u64, u64, u32, u32);

fn push<T: Ord>(heap: &mut BinaryHeap<Reverse<T>>, item: T, w: &mut Work) {
    heap.push(Reverse(item));
    w.sorted += 1;
    w.buffered += 1;
}

impl PointIndex {
    pub fn workspace(order: Order, subjects: usize, keys: usize) -> io::Result<usize> {
        Ok(match order {
            [0, 1, 2] | [1, 2, 0] | [2, 1, 0] => 0,
            [1, 0, 2] => subjects
                .checked_mul(size_of::<Subject>())
                .ok_or_else(invalid)?,
            [0, 2, 1] | [2, 0, 1] => keys.checked_mul(size_of::<Group>()).ok_or_else(invalid)?,
            _ => return Err(invalid()),
        })
    }
    pub fn scan(
        &self,
        order: Order,
        mut emit: impl FnMut(Triple) -> io::Result<()>,
    ) -> io::Result<Work> {
        let [n, s, d] = self.dimensions();
        Self::workspace(order, s, self.key_limit)?;
        let mut w = Work::default();
        if n == 0 {
            return Ok(w);
        }
        let points = self.points()?;
        let terms = &self.table.terms;
        match order {
            [0, 1, 2] => points.runs(0, &mut w, |x, slots, w| {
                let subject = terms.subject(x, w);
                for i in slots {
                    let [p, o] = self.label(i, w)?;
                    emit([subject, p, o])?;
                    w.decoded += 1;
                }
                Ok(())
            })?,
            [a, _, 0] => {
                let mut posting = |y, slots: std::ops::Range<usize>, w: &mut Work| {
                    let [p, o] = terms.pair(y, w);
                    for j in slots {
                        let x = points.value(1, j, w);
                        emit([terms.subject(x, w), p, o])?;
                        w.decoded += 1;
                    }
                    Ok::<_, io::Error>(())
                };
                if a == 1 {
                    points.runs(1, &mut w, posting)?;
                } else {
                    for i in 0..d {
                        let y = terms.label(a, i, &mut w);
                        posting(y, points.slots(1, y, &mut w), &mut w)?;
                    }
                }
            }
            [1, 0, 2] => self.by_predicate(&mut w, &mut emit)?,
            [0, 2, 1] => self.by_subject(&mut w, &mut emit)?,
            [2, 0, 1] => self.by_object(&mut w, &mut emit)?,
            _ => return Err(invalid()),
        }
        if w.decoded != n as u64 {
            return Err(invalid());
        }
        Ok(w)
    }
    fn label(&self, local: usize, w: &mut Work) -> io::Result<[u64; 2]> {
        let label = self.points()?.value(0, local, w);
        Ok(self.table.terms.pair(label, w))
    }
    fn by_predicate(
        &self,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> io::Result<()>,
    ) -> io::Result<()> {
        let points = self.points()?;
        let [n, s, _] = self.dimensions();
        let mut heap = BinaryHeap::<Reverse<Subject>>::with_capacity(s);
        points.runs(0, w, |x, slots, w| {
            let i = slots.start;
            let [key, _] = self.label(i, w)?;
            push(&mut heap, (key, x as u32, i as u32), w);
            Ok(())
        })?;
        while let Some(Reverse((key, x, start))) = heap.pop() {
            let mut i = start as usize;
            let subject = self.table.terms.subject(x as usize, w);
            loop {
                let [p, o] = self.label(i, w)?;
                if p != key {
                    push(&mut heap, (p, x, i as u32), w);
                    break;
                }
                emit([subject, p, o])?;
                w.decoded += 1;
                i += 1;
                if i == n || points.starts(i, w) {
                    break;
                }
            }
        }
        Ok(())
    }
    fn by_subject(
        &self,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> io::Result<()>,
    ) -> io::Result<()> {
        let points = self.points()?;
        let mut heap = BinaryHeap::<Reverse<Group>>::with_capacity(self.key_limit);
        points.runs(0, w, |x, slots, w| {
            let subject = self.table.terms.subject(x, w);
            let mut i = slots.start;
            while i < slots.end {
                let [p, o] = self.label(i, w)?;
                i += 1;
                let cursor = i;
                while i < slots.end && self.label(i, w)?[0] == p {
                    i += 1;
                }
                if heap.len() >= self.key_limit {
                    return Err(invalid());
                }
                push(&mut heap, (o, p, cursor as u32, i as u32), w);
            }
            while let Some(Reverse((o, p, i, end))) = heap.pop() {
                emit([subject, p, o])?;
                w.decoded += 1;
                if i < end {
                    let [_, next] = self.label(i as usize, w)?;
                    push(&mut heap, (next, p, i + 1, end), w);
                }
            }
            Ok(())
        })
    }
    fn by_object(
        &self,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> io::Result<()>,
    ) -> io::Result<()> {
        let points = self.points()?;
        let terms = &self.table.terms;
        let mut heap = BinaryHeap::<Reverse<Group>>::with_capacity(self.key_limit);
        let mut i = 0;
        while i < terms.degree() {
            let object = terms.first(2, i, w);
            while i < terms.degree() {
                let y = terms.label(2, i, w);
                let [p, o] = terms.pair(y, w);
                if o != object {
                    break;
                }
                let slots = points.slots(1, y, w);
                let x = points.value(1, slots.start, w);
                if heap.len() >= self.key_limit {
                    return Err(invalid());
                }
                push(
                    &mut heap,
                    (x as u64, p, (slots.start + 1) as u32, slots.end as u32),
                    w,
                );
                i += 1;
            }
            while let Some(Reverse((x, p, cursor, end))) = heap.pop() {
                emit([terms.subject(x as usize, w), p, object])?;
                w.decoded += 1;
                if cursor < end {
                    let x = points.value(1, cursor as usize, w);
                    push(&mut heap, (x as u64, p, cursor + 1, end), w);
                }
            }
        }
        Ok(())
    }
}
