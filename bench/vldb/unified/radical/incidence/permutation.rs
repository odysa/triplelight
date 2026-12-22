//! A single permutation of slots, before any interpretation as
//! production owners or terminal labels. Sampled links are replicas.
use super::{invalid, Body, Column, CycleCheck, Image, Shortcuts, Work};
use std::io;

pub(in super::super) struct Permutation {
    direct: Column,
    lookup: Shortcuts,
}

impl Permutation {
    pub fn new(slots: &[u64]) -> Self {
        let direct = Column::new(slots);
        Self {
            lookup: Shortcuts::build(&direct).unwrap(),
            direct,
        }
    }
    pub fn len(&self) -> usize {
        self.direct.len()
    }
    pub fn image<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.direct]);
        let [marked, ranks, previous] = self.lookup.columns();
        body.navigation([marked, ranks]);
        body.replicas([previous]);
    }
    pub fn read(input: &mut Image<'_>, limit: usize) -> io::Result<Self> {
        let direct = input.column()?;
        let n = direct.len();
        if n == 0 || n > limit || !direct.canonical(0, n as u64 - 1) {
            return Err(invalid());
        }
        let lookup = Shortcuts::read(input, &direct, CycleCheck::Rebuild)?;
        Ok(Self { direct, lookup })
    }
    pub fn at(&self, i: usize, work: &mut Work) -> usize {
        self.direct.get(i, work) as usize
    }
    pub fn inverse(&self, i: usize, work: &mut Work) -> usize {
        self.lookup.within(&self.direct, i, 0, work)
    }
}
