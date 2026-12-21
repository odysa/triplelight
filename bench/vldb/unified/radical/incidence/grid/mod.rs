//! Stable crossing of two local permutations. The merge sees posting
//! offsets in order and gives the matching arbitrary subject-local slot.
mod directory;
use super::super::packed::{invalid, Body, Column, Image, Scatter};
use super::cycle::Shortcuts;
use crate::contract::Work;
use directory::{Directory, Marks, Shape};
use std::io;

pub(super) struct Builder {
    shape: Shape,
    left: Scatter,
    right: Scatter,
    rows: Marks,
    columns: Marks,
    used: Vec<usize>,
    counts: Vec<usize>,
    pending: Vec<usize>,
    at: usize,
    failed: bool,
}

impl Builder {
    pub fn new(n: usize) -> Self {
        let shape = Shape::new(n).expect("addressable incidence positions");
        let high = shape.width().min(n).saturating_sub(1) as u64;
        Self {
            shape,
            left: Scatter::new(n, high),
            right: Scatter::new(n, high),
            rows: Marks::new(shape),
            columns: Marks::new(shape),
            used: vec![0; shape.blocks()],
            counts: vec![0; shape.blocks()],
            pending: Vec::with_capacity(shape.width().min(n)),
            at: 0,
            failed: false,
        }
    }

    pub fn push(&mut self, local: usize) {
        let n = self.shape.len();
        if self.failed || self.at == n || local >= n {
            self.failed = true;
            return;
        }
        let width = self.shape.width();
        let (r, c) = (local / width, self.at / width);
        let pos = r * width + self.used[r];
        if self.used[r] >= width || pos >= n {
            self.failed = true;
            return;
        }
        self.left.place(pos, (local % width) as u64);
        self.used[r] += 1;
        self.counts[r] += 1;
        self.pending.push(r);
        self.at += 1;
        if self.pending.len() == width || self.at == n {
            self.close(c);
        }
    }

    /// Stable counting sort of the current posting block by subject
    /// block. The same counters become write cursors for the scatter.
    fn close(&mut self, c: usize) {
        let mut total = 0;
        for (r, count) in self.counts.iter_mut().enumerate() {
            self.rows.close(r, c, self.used[r]);
            let start = total;
            total += *count;
            *count = start;
            self.columns.close(c, r, total);
        }
        for (b, r) in self.pending.drain(..).enumerate() {
            let index = c * self.shape.width() + self.counts[r];
            self.right.place(index, b as u64);
            self.counts[r] += 1;
        }
        self.counts.fill(0);
    }

    pub fn finish(self) -> io::Result<(Column, Grid)> {
        if self.failed || self.at != self.shape.len() {
            return Err(invalid());
        }
        let direct = self.left.finish();
        let other = self.right.finish();
        let width = self.shape.width();
        let rows = Side {
            directory: self.rows.finish(),
            links: Shortcuts::blocked(&direct, width)?,
        };
        let columns = Side {
            directory: self.columns.finish(),
            links: Shortcuts::blocked(&other, width)?,
        };
        Ok((
            direct,
            Grid {
                width,
                other,
                rows,
                columns,
            },
        ))
    }
}

struct Side {
    directory: Directory,
    links: Shortcuts,
}

impl Side {
    fn register<'a>(&'a self, body: &mut Body<'a>, replica: bool) {
        self.directory.register(body, replica);
        let [bits, rank, links] = self.links.columns();
        body.navigation([bits, rank]);
        body.replicas([links]);
    }
    fn read(input: &mut Image<'_>, data: &Column, shape: Shape) -> io::Result<Self> {
        Ok(Self {
            directory: Directory::read(input, shape)?,
            links: Shortcuts::read_blocked(input, data, shape.width())?,
        })
    }
    fn cross(
        &self,
        from: &Column,
        opposite: &Self,
        to: &Column,
        width: usize,
        i: usize,
        w: &mut Work,
    ) -> usize {
        let block = i / width * width;
        let k = self.links.within(from, i, block, w);
        let v = self.directory.transfer(&opposite.directory, k, w);
        v / width * width + to.get(v, w) as usize
    }
}

pub(super) struct Grid {
    width: usize,
    other: Column,
    rows: Side,
    columns: Side,
}

impl Grid {
    pub fn post(&self, direct: &Column, local: usize, w: &mut Work) -> usize {
        self.rows
            .cross(direct, &self.columns, &self.other, self.width, local, w)
    }
    pub fn local(&self, direct: &Column, post: usize, w: &mut Work) -> usize {
        self.columns
            .cross(&self.other, &self.rows, direct, self.width, post, w)
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.other]);
        self.rows.register(body, false);
        self.columns.register(body, true);
    }
    pub fn read(input: &mut Image<'_>, direct: &Column) -> io::Result<Self> {
        let other = Column::read(input)?;
        if other.len() != direct.len() {
            return Err(invalid());
        }
        let shape = Shape::new(direct.len())?;
        let rows = Side::read(input, direct, shape)?;
        let columns = Side::read(input, &other, shape)?;
        rows.directory.verify(&columns.directory)?;
        Ok(Self {
            width: shape.width(),
            other,
            rows,
            columns,
        })
    }
}

#[cfg(test)]
mod tests;
