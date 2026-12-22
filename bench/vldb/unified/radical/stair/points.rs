//! Residual cells use a single label-major to subject-major permutation.
//! A subject query traverses the sampled inverse. A label query uses it
//! directly. Each probe merges ascending singletons with path intervals.
mod directory;
mod order;
use super::super::{incidence::Permutation, Column, CycleCheck};
use super::{bits, cover::Cell, invalid, Body, Image, Work};
use crate::contract::Size;
use directory::Directory;
pub use order::Breaks;
use std::{io, ops::Range};

pub(super) struct Points {
    forward: Permutation,
    axes: [Directory; 2],
}
impl Points {
    pub fn build(mut cells: Vec<Cell>, shape: Cell) -> Option<Box<Self>> {
        if cells.is_empty() {
            return None;
        }
        cells.sort_unstable();
        let n = cells.len();
        let mut posts: Vec<_> = (0..n as u64).collect();
        posts.sort_unstable_by_key(|&i| {
            let [x, y] = cells[i as usize];
            [y, x]
        });
        let axes = [
            Directory::new(shape[0], n, |i| cells[i][0]),
            Directory::new(shape[1], n, |i| cells[posts[i] as usize][1]),
        ];
        Some(Box::new(Self {
            forward: Permutation::new(&posts),
            axes,
        }))
    }
    pub fn dense(
        direct: Column,
        shape: Cell,
        [row, label]: [Vec<u64>; 2],
    ) -> io::Result<Option<Box<Self>>> {
        let n = direct.len();
        if n == 0 {
            if shape != [0, 0] || !row.is_empty() || !label.is_empty() {
                return Err(invalid());
            }
            return Ok(None);
        }
        let axes = [
            Directory::dense(shape[0], n, row)?,
            Directory::dense(shape[1], n, label)?,
        ];
        let forward = Permutation::from_column(direct)?;
        Ok(Some(Box::new(Self { forward, axes })))
    }
    pub fn len(&self) -> usize {
        self.forward.len()
    }
    #[cfg(feature = "orientation")]
    pub(super) fn orient(
        &mut self,
        direction: crate::radical::Orientation,
    ) -> crate::radical::Transition {
        self.forward.orient(direction)
    }
    #[cfg(feature = "orientation")]
    pub(super) fn canonical(&self) -> bool {
        self.forward.canonical()
    }
    #[cfg(feature = "directory")]
    pub(super) fn install(
        &mut self,
        plan: crate::radical::placement::directory::Forecast<'_>,
    ) -> io::Result<crate::radical::placement::directory::Receipt> {
        self.forward.install(plan)
    }
    #[cfg(feature = "placement")]
    pub(super) fn exercise(
        &mut self,
        batch: crate::radical::placement::Batch<'_>,
    ) -> io::Result<crate::radical::placement::Outcome> {
        self.forward.exercise(batch)
    }
    pub fn flags(&self) -> u8 {
        2 | (self.axes[0].flags() << 2) | (self.axes[1].flags() << 4)
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        self.forward.image(body);
        for axis in &self.axes {
            axis.register(body);
        }
    }
    pub fn sizes(&self) -> [Size; 2] {
        let mut permutation = Body::default();
        let mut directory = Body::default();
        self.forward.image(&mut permutation);
        for axis in &self.axes {
            axis.register(&mut directory);
        }
        [permutation.size(), directory.size()]
    }
    pub fn read(
        input: &mut Image<'_>,
        flags: u8,
        shape: Cell,
        total: usize,
        w: &mut Work,
        check: CycleCheck,
    ) -> io::Result<Option<Box<Self>>> {
        if flags == 0 {
            return Ok(None);
        }
        if flags & 2 == 0 || flags > 62 {
            return Err(invalid());
        }
        let forward = Permutation::read(input, total, check)?;
        let axes = [
            Directory::read(input, flags >> 2, shape[0], forward.len(), w)?,
            Directory::read(input, flags >> 4, shape[1], forward.len(), w)?,
        ];
        Ok(Some(Box::new(Self { forward, axes })))
    }
    pub fn slots(&self, axis: usize, x: usize, w: &mut Work) -> Range<usize> {
        self.axes[axis].slots(x, w)
    }
    pub fn runs(
        &self,
        axis: usize,
        w: &mut Work,
        emit: impl FnMut(usize, Range<usize>, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        self.axes[axis].runs(w, emit)
    }
    pub fn starts(&self, slot: usize, w: &mut Work) -> bool {
        self.axes[0].starts(slot, w)
    }
    #[cfg(feature = "directory")]
    pub(super) fn posting(&self, local: usize, w: &mut Work) -> usize {
        self.forward.inverse(local, w)
    }
    pub fn local(&self, posting: usize, w: &mut Work) -> usize {
        self.forward.at(posting, w)
    }
    pub fn owner(&self, slot: usize, w: &mut Work) -> usize {
        self.axes[0].coordinate(slot, w)
    }
    pub fn value(&self, a: usize, slot: usize, w: &mut Work) -> usize {
        let position = if a == 0 {
            self.forward.inverse(slot, w)
        } else {
            self.forward.at(slot, w)
        };
        self.axes[1 - a].coordinate(position, w)
    }
    fn order(&self, w: &mut Work) -> io::Result<Breaks> {
        order::inspect(self.len(), |j| {
            let i = self.forward.at(j, w);
            (i, self.axes[0].starts(i, w), self.axes[1].starts(j, w))
        })
    }
    pub fn full(&self, w: &mut Work) -> io::Result<Breaks> {
        if !self.axes.iter().all(Directory::complete) {
            return Err(invalid());
        }
        self.order(w)
    }
    pub fn direct(
        &self,
        next: &mut [usize],
        above: &mut [usize],
        w: &mut Work,
    ) -> io::Result<Breaks> {
        let breaks = self.order(w)?;
        self.axes[0].require(next, 0, 1, w)?;
        self.axes[1].require(above, next.len(), 0, w)?;
        Ok(breaks)
    }
    pub fn validate(
        &self,
        next: &mut [usize],
        above: &mut [usize],
        w: &mut Work,
    ) -> io::Result<()> {
        for (a, dir) in self.axes.iter().enumerate() {
            dir.each(w, |x, slots, w| {
                let mut prior = None;
                for i in slots {
                    let t = self.value(a, i, w);
                    if prior.is_some_and(|p| p >= t) {
                        return Err(invalid());
                    }
                    prior = Some(t);
                }
                if a == 0 {
                    next[x] = 1;
                } else {
                    above[x] = 0;
                }
                Ok(())
            })?;
        }
        Ok(())
    }
    // Visit the residual posting for each label backwards once. A
    // column span starting at x may not reach the next residual row.
    pub fn barriers(&self, n: usize, w: &mut Work) -> io::Result<Barriers<'_>> {
        let mut slots = vec![0..0; n];
        self.axes[1].each(w, |y, span, _| {
            slots[y] = span;
            Ok(())
        })?;
        Ok(Barriers {
            points: self,
            slots,
        })
    }
    pub fn cursor(&self, a: usize, x: usize, w: &mut Work) -> Cursor<'_> {
        Cursor {
            points: self,
            a,
            slots: self.axes[a].slots(x, w),
            pending: None,
        }
    }
}

pub(super) struct Barriers<'a> {
    points: &'a Points,
    slots: Vec<Range<usize>>,
}
impl Barriers<'_> {
    // The local slots of every row form an interval. Discard them in
    // slot space and decode only the last residual row above the cut.
    pub fn direct(&mut self, x: usize, y: usize, prior: usize, w: &mut Work) -> usize {
        let slots = &mut self.slots[y];
        if slots.start >= slots.end {
            return prior;
        }
        let axis = &self.points.axes[0];
        let from = axis.lower(x, w);
        let mut nearest = None;
        while slots.end > slots.start {
            let slot = self.points.forward.at(slots.end - 1, w);
            if slot < from {
                break;
            }
            nearest = Some(slot);
            slots.end -= 1;
        }
        nearest.map_or(prior, |i| prior.min(axis.coordinate(i, w)))
    }
    pub fn limit(&mut self, x: usize, y: usize, prior: usize, w: &mut Work) -> usize {
        let slots = &mut self.slots[y];
        let mut stop = prior;
        while slots.end > slots.start {
            let t = self.points.value(1, slots.end - 1, w);
            if t < x {
                break;
            }
            slots.end -= 1;
            stop = stop.min(t);
        }
        stop
    }
}

pub(super) struct Cursor<'a> {
    points: &'a Points,
    a: usize,
    slots: Range<usize>,
    pending: Option<usize>,
}
impl Cursor<'_> {
    pub fn before(
        &mut self,
        stop: usize,
        w: &mut Work,
        emit: &mut impl FnMut(Range<usize>, &mut Work) -> bool,
    ) -> bool {
        loop {
            let Some(i) = self
                .pending
                .take()
                .or_else(|| self.slots.next().map(|j| self.points.value(self.a, j, w)))
            else {
                return true;
            };
            if i >= stop {
                self.pending = Some(i);
                return true;
            }
            if !emit(i..i + 1, w) {
                return false;
            }
        }
    }
}
