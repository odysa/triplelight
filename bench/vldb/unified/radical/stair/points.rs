//! Residual cells use a single label-major to subject-major permutation.
//! A subject query traverses the sampled inverse. A label query uses it
//! directly. Each probe merges ascending singletons with path intervals.
mod directory;
use super::super::incidence::Permutation;
use super::{bits, cover::Cell, invalid, Body, Image, Work};
use crate::contract::Size;
use directory::Directory;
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
    pub fn len(&self) -> usize {
        self.forward.len()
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
    ) -> io::Result<Option<Box<Self>>> {
        if flags == 0 {
            return Ok(None);
        }
        if flags & 2 == 0 || flags > 62 {
            return Err(invalid());
        }
        let forward = Permutation::read(input, total)?;
        let axes = [
            Directory::read(input, flags >> 2, shape[0], forward.len(), w)?,
            Directory::read(input, flags >> 4, shape[1], forward.len(), w)?,
        ];
        Ok(Some(Box::new(Self { forward, axes })))
    }
    fn value(&self, a: usize, slot: usize, w: &mut Work) -> usize {
        let position = if a == 0 {
            self.forward.inverse(slot, w)
        } else {
            self.forward.at(slot, w)
        };
        self.axes[1 - a].coordinate(position, w)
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
