//! One anchor and two unit-step sequences for a chain of arbitrary
//! length. Either axis becomes the search axis. The other returns
//! the opposite run in increasing rank order.
use super::{
    bits,
    cover::{self, Cell, Method, Report},
    events::Sweep,
    invalid,
    points::{Breaks, Points},
    Body, Column, CycleCheck, Image, Size, Work,
};
use std::{io, ops::Range};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Navigation {
    Scan,
    Sweep,
}

#[derive(Default)]
pub(super) struct Builder {
    starts: [Vec<u64>; 2],
    step: [bits::Builder; 2],
    offsets: Vec<u64>,
    prior: u64,
}

impl Builder {
    pub fn path(&mut self, chain: &[Cell]) {
        for a in 0..2 {
            self.starts[a].push(chain[0][a] as u64);
            for pair in chain.windows(2) {
                self.step[a].push(pair[0][a] != pair[1][a]);
            }
        }
        self.offsets.push(self.prior);
        self.prior += chain.len() as u64 - 1;
    }
    pub fn finish(mut self, nav: Navigation) -> Chains {
        self.offsets.push(self.prior);
        let mut chains = Chains {
            anchor: self.starts.map(|v| Column::new(&v)),
            steps: self.step.map(|b| b.finish()),
            offsets: Column::new(&self.offsets),
            sweep: None,
            points: None,
        };
        if nav == Navigation::Sweep {
            chains.sweep = Some(Box::new(chains.events(&mut Work::default())));
        }
        chains
    }
}

pub(super) struct Chains {
    anchor: [Column; 2],
    steps: [bits::Bits; 2],
    offsets: Column,
    sweep: Option<Box<[Sweep; 2]>>,
    points: Option<Box<Points>>,
}

impl Chains {
    pub fn build(cells: &[Cell], mode: Method, nav: Navigation) -> (Self, Report) {
        let mut builder = Builder::default();
        let report = cover::emit(cells, mode, |path| builder.path(path));
        (builder.finish(nav), report)
    }
    pub fn priced(
        cells: &[Cell],
        shape: Cell,
        toll: u8,
        nav: Navigation,
    ) -> (Self, cover::Balance) {
        let mut builder = Builder::default();
        let mut residual = Vec::new();
        let report = cover::mixed(
            cells,
            toll,
            |path| builder.path(path),
            |single| residual.extend_from_slice(single),
        );
        let mut paths = builder.finish(nav);
        paths.points = Points::build(residual, shape);
        (paths, report)
    }
    pub fn unsplit(cells: Vec<Cell>, shape: Cell, nav: Navigation) -> Self {
        let mut chains = Builder::default().finish(nav);
        chains.points = Points::build(cells, shape);
        chains
    }
    pub fn from_slots(direct: Column, shape: Cell, starts: [Vec<u64>; 2]) -> io::Result<Self> {
        let mut chains = Builder::default().finish(Navigation::Sweep);
        chains.points = Points::dense(direct, shape, starts)?;
        Ok(chains)
    }
    /// Scans require the permutation to cover the entire relation.
    /// Even the empty image must have the Sweep header.
    pub fn point_route(&self, total: usize) -> io::Result<Option<&Points>> {
        if self.sweep.is_none()
            || self.len() != 0
            || self.points.as_ref().map_or(0, |x| x.len()) != total
        {
            return Err(invalid());
        }
        Ok(self.points.as_deref())
    }
    #[cfg(feature = "orientation")]
    pub(super) fn exclusive_points(&mut self, total: usize) -> io::Result<Option<&mut Points>> {
        self.point_route(total)?;
        Ok(self.points.as_deref_mut())
    }
    pub fn flags(&self) -> u8 {
        u8::from(self.sweep.is_some()) | self.points.as_ref().map_or(0, |p| p.flags())
    }
    pub fn residual(&self) -> [Size; 2] {
        self.points
            .as_ref()
            .map_or_else(Default::default, |p| p.sizes())
    }
    pub fn len(&self) -> usize {
        self.anchor[0].len()
    }
    pub fn mode(&self) -> Navigation {
        if self.sweep.is_some() {
            Navigation::Sweep
        } else {
            Navigation::Scan
        }
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.anchor[0], &self.anchor[1], &self.offsets]);
        for step in &self.steps {
            step.register(body, true);
        }
        if let Some(indices) = &self.sweep {
            for index in indices.iter() {
                index.register(body);
            }
        }
        if let Some(points) = &self.points {
            points.register(body);
        }
    }
    pub fn read(
        image: &mut Image<'_>,
        flags: u8,
        shape: Cell,
        total: usize,
        w: &mut Work,
        check: CycleCheck,
    ) -> io::Result<Self> {
        Ok(Self {
            anchor: [image.column()?, image.column()?],
            offsets: image.column()?,
            steps: [bits::Bits::read(image)?, bits::Bits::read(image)?],
            sweep: if flags & 1 != 0 {
                Some(Box::new([Sweep::read(image)?, Sweep::read(image)?]))
            } else {
                None
            },
            points: Points::read(image, flags & !1, shape, total, w, check)?,
        })
    }

    fn bounds(&self, id: usize, w: &mut Work) -> [usize; 2] {
        [
            self.offsets.get(id, w) as usize,
            self.offsets.get(id + 1, w) as usize,
        ]
    }

    fn events(&self, w: &mut Work) -> [Sweep; 2] {
        [0, 1].map(|a| {
            let intervals: Vec<_> = (0..self.len())
                .map(|id| {
                    let [from, to] = self.bounds(id, w);
                    let x = self.anchor[a].get(id, w) as usize;
                    let plus = self.steps[a].before(to, w) - self.steps[a].before(from, w);
                    [x, x + plus]
                })
                .collect();
            Sweep::new(&intervals)
        })
    }

    /// Validate every path and the two projected orders directly. In
    /// particular a new chain on a column must end below the previous
    /// chain's *first* row. No expanded graph or second ID stream is kept.
    pub fn validate(
        &self,
        total: usize,
        shape: Cell,
        w: &mut Work,
        direct: Option<&mut Breaks>,
    ) -> io::Result<()> {
        let total = total
            .checked_sub(self.points.as_ref().map_or(0, |p| p.len()))
            .ok_or_else(invalid)?;
        let n = self.len();
        if n > total
            || self.anchor[1].len() != n
            || self.offsets.len() != n + 1
            || self.offsets.get(0, w) != 0
            || self.offsets.get(n, w) != (total - n) as u64
        {
            return Err(invalid());
        }
        for axis in &self.steps {
            axis.validate(total - n, w)?;
        }
        if n == 0 && direct.is_some() {
            if let (Some(points), Some(report)) = (&self.points, direct) {
                *report = points.full(w)?;
            } else if shape != [0, 0] {
                return Err(invalid());
            }
            return self.check_sweep(w);
        }
        let [rows, labels] = shape;
        let mut next = vec![0; rows];
        let mut above = vec![rows; labels];
        let mut barriers = self
            .points
            .as_ref()
            .map(|p| p.barriers(labels, w))
            .transpose()?;
        for id in 0..n {
            let [start, end] = self.bounds(id, w);
            if start > end || end > total - n {
                return Err(invalid());
            }
            let mut x = self.anchor[0].get(id, w) as usize;
            let mut y = self.anchor[1].get(id, w) as usize;
            let mut fresh = true;
            let mut ceiling = 0;
            for i in start..=end {
                if x >= rows || y >= labels || next[x] > y {
                    return Err(invalid());
                }
                next[x] = y + 1;
                if fresh {
                    ceiling = std::mem::replace(&mut above[y], x);
                    if let Some(scan) = &mut barriers {
                        ceiling = if direct.is_some() {
                            scan.direct(x, y, ceiling, w)
                        } else {
                            scan.limit(x, y, ceiling, w)
                        };
                    }
                }
                if x >= ceiling {
                    return Err(invalid());
                }
                if i == end {
                    break;
                }
                let dx = self.steps[0].get(i, w);
                let dy = self.steps[1].get(i, w);
                if dx + dy == 0 {
                    return Err(invalid());
                }
                x += dx;
                y += dy;
                fresh = dy != 0;
            }
        }
        drop(barriers);
        if let Some(points) = &self.points {
            if let Some(result) = direct {
                *result = points.direct(&mut next, &mut above, w)?;
            } else {
                points.validate(&mut next, &mut above, w)?;
            }
        }
        if next.contains(&0) || above.contains(&rows) {
            return Err(invalid());
        }
        self.check_sweep(w)
    }
    fn check_sweep(&self, w: &mut Work) -> io::Result<()> {
        if let Some(directory) = &self.sweep {
            if **directory != self.events(w) {
                return Err(invalid());
            }
        }
        Ok(())
    }

    fn slice(&self, id: usize, axis: usize, x: usize, w: &mut Work) -> Option<Range<usize>> {
        let base = self.anchor[axis].get(id, w) as usize;
        let relative = x.checked_sub(base)?;
        let [start, end] = self.bounds(id, w);
        let target = 1 - axis;
        if start == end {
            return (relative == 0).then(|| {
                let y = self.anchor[target].get(id, w) as usize;
                y..y + 1
            });
        }
        let search = &self.steps[axis];
        let head = search.before(start, w);
        let tail = search.before(end, w);
        if relative > tail - head {
            return None;
        }
        let tick = head + relative;
        let left = if relative == 0 {
            start
        } else {
            1 + search.select(start, end, tick, w)
        };
        let right = if tick == tail {
            end
        } else {
            search.select(left, end, tick + 1, w)
        };
        let other = &self.steps[target];
        let first = self.anchor[target].get(id, w) as usize
            + if left == start {
                0
            } else {
                other.before(left, w) - other.before(start, w)
            };
        // Every transition between these two positions keeps the
        // search coordinate, hence increments the opposite one.
        Some(first..first + (right - left) + 1)
    }

    pub fn slices(
        &self,
        axis: usize,
        x: usize,
        w: &mut Work,
        mut emit: impl FnMut(Range<usize>, &mut Work) -> bool,
    ) -> bool {
        let Some(points) = &self.points else {
            return self.spans(axis, x, w, emit);
        };
        let mut cursor = points.cursor(axis, x, w);
        self.spans(axis, x, w, |span, w| {
            cursor.before(span.start, w, &mut emit) && emit(span, w)
        }) && cursor.before(usize::MAX, w, &mut emit)
    }
    fn spans(
        &self,
        axis: usize,
        x: usize,
        w: &mut Work,
        mut emit: impl FnMut(Range<usize>, &mut Work) -> bool,
    ) -> bool {
        let mut visit =
            |id, w: &mut Work| self.slice(id, axis, x, w).is_none_or(|span| emit(span, w));
        if let Some(sweep) = &self.sweep {
            sweep[axis].at(x, axis == 1, w, &mut visit)
        } else if axis == 0 {
            (0..self.len()).all(|i| visit(i, w))
        } else {
            (0..self.len()).rev().all(|i| visit(i, w))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn residual_collisions_inside_a_vertical_run_are_rejected() {
        for x in 0..5 {
            let mut b = Builder::default();
            b.path(&[[1, 0], [2, 0], [3, 0]]);
            b.path(&[[0, 1], [1, 1], [2, 1], [3, 1], [4, 1]]);
            let mut chains = b.finish(Navigation::Scan);
            let shape = [5, 2];
            chains.points = Points::build(vec![[x, 0]], shape);
            for direct in [None, Some(&mut Breaks::default())] {
                assert_eq!(
                    chains
                        .validate(9, shape, &mut Work::default(), direct)
                        .is_ok(),
                    x == 0 || x == 4
                );
            }
        }
    }
    #[test]
    fn duplicate_residual_slots_are_rejected() {
        let mut chains = Builder::default().finish(Navigation::Scan);
        let shape = [2, 2];
        chains.points = Points::build(vec![[0, 0], [0, 0], [1, 1]], shape);
        for direct in [None, Some(&mut Breaks::default())] {
            assert!(chains
                .validate(3, shape, &mut Work::default(), direct)
                .is_err());
        }
    }
}
