//! Two views of the same incidence between production heads and labels.
//! For a single mapping, recover group IDs from slot boundaries.
mod cycle;
mod grid;
mod permutation;
pub(super) use permutation::Permutation;
mod proof;
pub use proof::{Certificate, Validation};
mod scan;
use super::packed::{invalid, Body, Column, Image, Writer};
use crate::contract::Work;
#[cfg(feature = "placement")]
pub use cycle::orientation::placement;
#[cfg(feature = "orientation")]
pub use cycle::orientation::{Orientation, Transition};
use cycle::Shortcuts;
pub use cycle::{CycleCheck, SampleAudit};
pub use scan::{ScanMethod, ScanWork};
use std::io;

#[derive(Clone, Copy, Debug)]
pub enum Routing {
    Mirrored,
    Forward,
    Reverse,
    Grid,
}

enum Placement {
    Pair { owners: Vec<u64>, labels: Vec<u64> },
    Forward(Vec<u64>),
    Posts(PostingOrder),
}

pub(super) struct Builder(Placement);

impl Builder {
    pub fn new(route: Routing, tokens: usize) -> Self {
        Self(match route {
            Routing::Mirrored => Placement::Pair {
                owners: vec![0; tokens],
                labels: vec![0; tokens],
            },
            Routing::Forward => Placement::Forward(vec![0; tokens]),
            Routing::Reverse | Routing::Grid => {
                Placement::Posts(PostingOrder::new(tokens, matches!(route, Routing::Grid)))
            }
        })
    }
    pub fn connect(&mut self, post: usize, owner: usize, local: usize, label: usize) {
        match &mut self.0 {
            Placement::Pair { owners, labels } => {
                owners[post] = owner as u64;
                labels[local] = label as u64;
            }
            Placement::Forward(slots) => slots[local] = post as u64,
            Placement::Posts(slots) => slots.push(local),
        }
    }
    pub fn finish(self) -> Map {
        match self.0 {
            Placement::Pair { owners, labels } => Map {
                direct: Column::new(&owners),
                lookup: Lookup::Mirrored(Column::new(&labels)),
            },
            Placement::Forward(slots) => {
                let direct = Column::new(&slots);
                let lookup = Lookup::Forward(Shortcuts::build(&direct).unwrap());
                Map { direct, lookup }
            }
            Placement::Posts(slots) => slots.finish().unwrap(),
        }
    }
}

enum Destination {
    Linear(Writer),
    Blocks(Box<grid::Builder>),
}

/// Shared destination for an in-memory sort or external merge in
/// label-major order, with one previously assigned local slot per record.
pub(super) struct PostingOrder(Destination);
impl PostingOrder {
    pub fn new(tokens: usize, blocked: bool) -> Self {
        if blocked {
            Self(Destination::Blocks(Box::new(grid::Builder::new(tokens))))
        } else {
            let mut writer = Writer::new(0, tokens.saturating_sub(1) as u64);
            writer.reserve(tokens);
            Self(Destination::Linear(writer))
        }
    }
    pub fn push(&mut self, local: usize) {
        match &mut self.0 {
            Destination::Linear(writer) => writer.push(local as u64),
            Destination::Blocks(builder) => builder.push(local),
        }
    }
    pub fn finish(self) -> io::Result<Map> {
        match self.0 {
            Destination::Linear(writer) => Map::reverse(writer.finish()),
            Destination::Blocks(builder) => {
                let (direct, index) = builder.finish()?;
                Ok(Map {
                    direct,
                    lookup: Lookup::Grid(Box::new(index)),
                })
            }
        }
    }
}

enum Lookup {
    Mirrored(Column),
    Forward(Shortcuts),
    Reverse(Shortcuts),
    Grid(Box<grid::Grid>),
}

pub(super) struct Map {
    direct: Column,
    lookup: Lookup,
}

fn group(offsets: &Column, tokens: usize, pos: usize, w: &mut Work) -> usize {
    let groups = offsets.len() - 1;
    if tokens == groups {
        return pos;
    }
    let (mut low, mut high) = (0, groups);
    while high - low > 1 {
        let mid = low + (high - low) / 2;
        if offsets.at(mid, w) <= pos as u64 {
            low = mid
        } else {
            high = mid
        }
    }
    low
}

impl Map {
    pub fn reverse(direct: Column) -> io::Result<Self> {
        let lookup = Lookup::Reverse(Shortcuts::build(&direct)?);
        Ok(Self { direct, lookup })
    }

    /// The direct reverse layout maps a posting to a local slot.
    /// Its inverse recovers the ordered label from a local slot.
    pub async fn funded_group(
        &self,
        pos: usize,
        offsets: &Column,
        posting: bool,
        fee: &crate::radical::packed::Permit,
    ) -> usize {
        let Lookup::Reverse(table) = &self.lookup else {
            unreachable!("funded reverse layout");
        };
        let id = if posting {
            fee.get(&self.direct, pos).await as usize
        } else {
            table.funded_inverse(&self.direct, pos, fee).await
        };
        let count = offsets.len() - 1;
        if count == self.len() {
            return id;
        }
        let (mut lo, mut hi) = (0, count);
        while hi - lo > 1 {
            let mid = lo + (hi - lo) / 2;
            if fee.at(offsets, mid).await <= id as u64 {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        lo
    }

    pub fn owner(&self, pos: usize, offsets: &Column, w: &mut Work) -> usize {
        let local = match &self.lookup {
            Lookup::Mirrored(_) => return self.direct.get(pos, w) as usize,
            Lookup::Forward(table) => table.within(&self.direct, pos, 0, w),
            Lookup::Reverse(_) => self.direct.get(pos, w) as usize,
            Lookup::Grid(grid) => grid.local(&self.direct, pos, w),
        };
        group(offsets, self.len(), local, w)
    }

    pub fn label(&self, pos: usize, offsets: &Column, w: &mut Work) -> usize {
        let post = match &self.lookup {
            Lookup::Mirrored(inverse) => return inverse.get(pos, w) as usize,
            Lookup::Forward(_) => self.direct.get(pos, w) as usize,
            Lookup::Reverse(table) => table.within(&self.direct, pos, 0, w),
            Lookup::Grid(grid) => grid.post(&self.direct, pos, w),
        };
        group(offsets, self.len(), post, w)
    }

    pub fn len(&self) -> usize {
        self.direct.len()
    }

    pub fn routing(&self) -> Routing {
        match self.lookup {
            Lookup::Mirrored(_) => Routing::Mirrored,
            Lookup::Forward(_) => Routing::Forward,
            Lookup::Reverse(_) => Routing::Reverse,
            Lookup::Grid(_) => Routing::Grid,
        }
    }

    pub fn payload<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.direct]);
    }

    /// A mirrored incidence duplicates the offsets and the local label
    /// sequence. A cycle shortcut replicates only the sampled predecessors.
    pub fn lookup<'a>(&'a self, body: &mut Body<'a>, offsets: &'a Column) {
        match &self.lookup {
            Lookup::Mirrored(index) => body.replicas([offsets, index]),
            Lookup::Grid(grid) => {
                body.navigation([offsets]);
                grid.register(body);
            }
            Lookup::Forward(table) | Lookup::Reverse(table) => {
                let [marked, prefix, previous] = table.columns();
                body.navigation([offsets, marked, prefix]);
                body.replicas([previous]);
            }
        }
    }

    pub fn samples(&self, check: CycleCheck) -> Option<SampleAudit> {
        match &self.lookup {
            Lookup::Forward(table) | Lookup::Reverse(table) => Some(table.receipt(check)),
            Lookup::Mirrored(_) | Lookup::Grid(_) => None,
        }
    }

    pub fn read(
        mode: Routing,
        direct: Column,
        input: &mut Image<'_>,
        check: CycleCheck,
    ) -> io::Result<Self> {
        let lookup = match mode {
            Routing::Mirrored => {
                let inverse = input.column()?;
                if inverse.len() != direct.len() {
                    return Err(invalid());
                }
                Lookup::Mirrored(inverse)
            }
            Routing::Forward => Lookup::Forward(Shortcuts::read(input, &direct, check)?),
            Routing::Reverse => Lookup::Reverse(Shortcuts::read(input, &direct, check)?),
            Routing::Grid => Lookup::Grid(Box::new(grid::Grid::read(input, &direct)?)),
        };
        Ok(Self { direct, lookup })
    }
}
