//! A single permutation of slots, before any interpretation as
//! production owners or terminal labels. Sampled links are replicas.
#[cfg(feature = "orientation")]
use super::{cycle::orientation::State, Orientation, Transition};
use super::{invalid, Body, Column, CycleCheck, Image, Shortcuts, Work};
use std::io;

pub(in super::super) struct Permutation {
    direct: Column,
    lookup: Shortcuts,
    #[cfg(feature = "orientation")]
    state: State,
}

impl Permutation {
    pub fn new(slots: &[u64]) -> Self {
        Self::from_column(Column::new(slots)).unwrap()
    }
    pub fn from_column(direct: Column) -> io::Result<Self> {
        let lookup = Shortcuts::build(&direct)?;
        Ok(Self {
            direct,
            lookup,
            #[cfg(feature = "orientation")]
            state: State::default(),
        })
    }
    pub fn len(&self) -> usize {
        self.direct.len()
    }
    pub fn image<'a>(&'a self, body: &mut Body<'a>) {
        #[cfg(feature = "orientation")]
        assert_eq!(
            self.state.layout(),
            Orientation::Posting,
            "restore before writing"
        );
        body.payload([&self.direct]);
        let [marked, ranks, previous] = self.lookup.columns();
        body.navigation([marked, ranks]);
        body.replicas([previous]);
    }
    pub fn read(input: &mut Image<'_>, limit: usize, check: CycleCheck) -> io::Result<Self> {
        let direct = input.column()?;
        let n = direct.len();
        if n == 0 || n > limit || !direct.canonical(0, n as u64 - 1) {
            return Err(invalid());
        }
        let lookup = Shortcuts::read(input, &direct, check)?;
        Ok(Self {
            direct,
            lookup,
            #[cfg(feature = "orientation")]
            state: State::default(),
        })
    }
    #[cfg(feature = "directory")]
    pub fn install(
        &mut self,
        plan: crate::radical::placement::directory::Forecast<'_>,
    ) -> io::Result<crate::radical::placement::directory::Receipt> {
        plan.install(&self.lookup, &mut self.state, &mut self.direct)
    }
    #[cfg(feature = "placement")]
    pub fn exercise(
        &mut self,
        batch: crate::radical::placement::Batch<'_>,
    ) -> io::Result<crate::radical::placement::Outcome> {
        batch.execute(&self.lookup, &mut self.state, &mut self.direct)
    }
    pub fn at(&self, i: usize, work: &mut Work) -> usize {
        #[cfg(feature = "orientation")]
        if self.state.layout() != Orientation::Posting {
            return self.lookup.outgoing(&self.state, &self.direct, i, work);
        }
        self.direct.get(i, work) as usize
    }
    pub fn inverse(&self, i: usize, work: &mut Work) -> usize {
        #[cfg(feature = "orientation")]
        if self.state.layout() != Orientation::Posting {
            return self.lookup.incoming(&self.state, &self.direct, i, work);
        }
        self.lookup.within(&self.direct, i, 0, work)
    }
    #[cfg(feature = "orientation")]
    pub fn orient(&mut self, target: Orientation) -> Transition {
        self.lookup
            .orient(&mut self.state, &mut self.direct, target)
    }
    #[cfg(feature = "orientation")]
    pub fn canonical(&self) -> bool {
        self.state.layout() == Orientation::Posting
    }
}
