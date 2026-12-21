//! Bounded successor windows for suspended path probes. Every entry
//! certifies one contiguous suffix interval for a complete two-key prefix.
//! Only a fully consumed window can grow, and only by a factor of two.
use super::{Action, Range, Read};
use std::io;
use triplelight::{
    model::TermId,
    storage::{FrameWork, Probe},
};

const SLOTS: usize = 8;
type Key = [TermId; 2];

#[derive(Clone, Copy)]
pub enum Windows {
    Tiny,
    Wide,
    Adaptive,
}

impl Windows {
    pub(crate) fn probe<'a>(
        self,
        read: Read<'a>,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Box<dyn Probe + 'a> {
        match self {
            Self::Tiny => WindowsProbe::<8>::admit(read, false, reserve),
            Self::Wide => WindowsProbe::<128>::admit(read, false, reserve),
            Self::Adaptive => WindowsProbe::<128>::admit(read, true, reserve),
        }
    }
}

#[derive(Clone, Copy)]
struct Window<const N: usize> {
    prefix: Option<Key>,
    start: TermId,
    data: [TermId; N],
    len: usize,
    used: usize,
    end: bool,
}

impl<const N: usize> Window<N> {
    fn empty() -> Self {
        Self {
            prefix: None,
            start: TermId(0),
            data: [TermId(0); N],
            len: 0,
            used: 0,
            end: false,
        }
    }

    fn covers(&self, key: &Key, x: TermId) -> bool {
        self.prefix.as_ref() == Some(key)
            && x >= self.start
            && (self.end || self.len != 0 && x <= self.data[self.len - 1])
    }

    fn answer(&mut self, i: usize) -> Option<TermId> {
        let value = *self.data[..self.len].get(i)?;
        if i == self.used {
            self.used += 1;
        }
        Some(value)
    }

    fn seek(&mut self, key: &Key, lo: TermId) -> Option<Option<TermId>> {
        if !self.covers(key, lo) {
            return None;
        }
        let i = self.data[..self.len].partition_point(|x| *x < lo);
        Some(self.answer(i))
    }

    fn contains(&self, key: &Key, x: TermId) -> Option<bool> {
        self.covers(key, x)
            .then(|| self.data[..self.len].binary_search(&x).is_ok())
    }

    fn successor(&mut self, key: &Key, last: TermId) -> Option<Option<TermId>> {
        if !self.covers(key, last) {
            return None;
        }
        let i = self.data[..self.len].binary_search(&last).ok()? + 1;
        if i == self.len && !self.end {
            return None;
        }
        Some(self.answer(i))
    }

    fn width(&self, key: Key, lo: TermId, adaptive: bool) -> usize {
        if !adaptive {
            return N;
        }
        // Replays, jumps, collisions and changes of root start a new run.
        if self.prefix == Some(key)
            && self.len != 0
            && self.used == self.len
            && !self.end
            && self.data[self.len - 1].0.checked_add(1) == Some(lo.0)
        {
            N.min(2 * self.len)
        } else {
            1
        }
    }

    fn refill(
        &mut self,
        read: &Read<'_>,
        key: Key,
        lo: TermId,
        adaptive: bool,
    ) -> io::Result<Option<TermId>> {
        let limit = self.width(key, lo, adaptive);
        // Publish the interval only after the order check succeeds.
        self.prefix = None;
        self.start = lo;
        self.len = 0;
        self.used = 0;
        read.visit(Range::new(&key, lo)?, Action::Window, &mut |row| {
            self.data[self.len] = TermId(row[2]);
            self.len += 1;
            self.len < limit
        })?;
        self.end = self.len < limit || self.data[self.len - 1].0 == u64::MAX;
        self.prefix = Some(key);
        Ok(self.answer(0))
    }
}

struct WindowsProbe<'a, const N: usize> {
    read: Read<'a>,
    slots: [Window<N>; SLOTS],
    adaptive: bool,
    work: FrameWork,
}

impl<'a, const N: usize> WindowsProbe<'a, N> {
    fn admit(
        read: Read<'a>,
        adaptive: bool,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Box<dyn Probe + 'a> {
        // Fixed inline arrays, no dynamic payload or uncharged spill table.
        if !reserve(size_of::<Self>()) {
            return Box::new(read);
        }
        Box::new(Self {
            read,
            slots: [Window::empty(); SLOTS],
            adaptive,
            work: FrameWork::default(),
        })
    }

    fn slot(key: &Key) -> usize {
        let mixed = key[0].0.rotate_left(19) ^ key[1].0;
        (mixed.wrapping_mul(0x9e37_79b9_7f4a_7c15) >> (64 - SLOTS.ilog2())) as usize
    }
}

impl<const N: usize> Probe for WindowsProbe<'_, N> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        self.read.count(prefix)
    }

    fn visit(&mut self, prefix: &Key, emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        self.read.tail(prefix, emit)
    }

    fn seek(&mut self, prefix: &[TermId], lo: TermId) -> io::Result<Option<TermId>> {
        let Ok(key) = <&Key>::try_from(prefix) else {
            return self.read.seek(prefix, lo);
        };
        self.work.seeks += 1;
        let line = &mut self.slots[Self::slot(key)];
        if let Some(answer) = line.seek(key, lo) {
            return Ok(answer);
        }
        self.work.reads += 1;
        line.refill(&self.read, *key, lo, self.adaptive)
    }

    fn frame_work(&self) -> FrameWork {
        self.work
    }

    fn next_in_frame(&mut self, key: &Key, last: TermId) -> Option<Option<TermId>> {
        let next = self.slots[Self::slot(key)].successor(key, last)?;
        self.work.advances += 1;
        Some(next)
    }

    fn in_frame(&self, key: &Key, x: TermId) -> Option<bool> {
        self.slots[Self::slot(key)].contains(key, x)
    }
}

#[cfg(test)]
mod tests;
