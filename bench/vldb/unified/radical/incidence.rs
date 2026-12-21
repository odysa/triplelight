//! Two views of the same incidence between production heads and labels.
//! For a single mapping, recover group IDs from slot boundaries.
use super::cycle::Shortcuts;
use super::packed::{invalid, Column};
use crate::contract::Work;
use std::io;

#[derive(Clone, Copy, Debug)]
pub enum Routing {
    Mirrored,
    Forward,
    Reverse,
}

impl Routing {
    pub(super) fn identify(image: &[u8]) -> io::Result<Self> {
        [Self::Mirrored, Self::Forward, Self::Reverse]
            .into_iter()
            .find(|mode| image.starts_with(mode.magic()))
            .ok_or_else(invalid)
    }
    fn magic(self) -> &'static [u8; 8] {
        match self {
            Self::Mirrored => b"TLRAD001",
            Self::Forward => b"TLRAD002",
            Self::Reverse => b"TLRAD003",
        }
    }
}

pub(super) struct Builder {
    route: Routing,
    direct: Vec<u64>,
    transpose: Vec<u64>,
}

impl Builder {
    pub fn new(route: Routing, tokens: usize) -> Self {
        Self {
            route,
            direct: vec![0; tokens],
            transpose: match route {
                Routing::Mirrored => vec![0; tokens],
                _ => Vec::new(),
            },
        }
    }

    pub fn connect(&mut self, post: usize, owner: usize, local: usize, label: usize) {
        match self.route {
            Routing::Mirrored => {
                self.direct[post] = owner as u64;
                self.transpose[local] = label as u64;
            }
            Routing::Forward => self.direct[local] = post as u64,
            Routing::Reverse => self.direct[post] = local as u64,
        }
    }

    pub fn finish(self) -> Map {
        let direct = Column::new(&self.direct);
        let lookup = match self.route {
            Routing::Mirrored => Lookup::Mirrored(Column::new(&self.transpose)),
            Routing::Forward => Lookup::Forward(Shortcuts::build(&direct).unwrap()),
            Routing::Reverse => Lookup::Reverse(Shortcuts::build(&direct).unwrap()),
        };
        Map { direct, lookup }
    }
}

enum Lookup {
    Mirrored(Column),
    Forward(Shortcuts),
    Reverse(Shortcuts),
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
    pub fn owner(&self, pos: usize, offsets: &Column, w: &mut Work) -> usize {
        let local = match &self.lookup {
            Lookup::Mirrored(_) => return self.direct.get(pos, w) as usize,
            Lookup::Forward(table) => table.inverse(&self.direct, pos, w),
            Lookup::Reverse(_) => self.direct.get(pos, w) as usize,
        };
        group(offsets, self.len(), local, w)
    }

    pub fn label(&self, pos: usize, offsets: &Column, w: &mut Work) -> usize {
        let post = match &self.lookup {
            Lookup::Mirrored(inverse) => return inverse.get(pos, w) as usize,
            Lookup::Forward(_) => self.direct.get(pos, w) as usize,
            Lookup::Reverse(table) => table.inverse(&self.direct, pos, w),
        };
        group(offsets, self.len(), post, w)
    }

    pub fn len(&self) -> usize {
        self.direct.len()
    }

    pub fn magic(&self) -> &'static [u8; 8] {
        match self.lookup {
            Lookup::Mirrored(_) => Routing::Mirrored,
            Lookup::Forward(_) => Routing::Forward,
            Lookup::Reverse(_) => Routing::Reverse,
        }
        .magic()
    }

    pub fn direct(&self) -> &Column {
        &self.direct
    }

    pub fn append<'a>(&'a self, columns: &mut Vec<&'a Column>) {
        match &self.lookup {
            Lookup::Mirrored(index) => columns.push(index),
            Lookup::Forward(table) | Lookup::Reverse(table) => columns.extend(table.columns()),
        }
    }

    pub fn replica_columns(&self) -> usize {
        match &self.lookup {
            Lookup::Mirrored(_) => 2,
            _ => 1,
        }
    }

    pub fn read(mode: Routing, direct: Column, input: &mut &[u8]) -> io::Result<Self> {
        let lookup = match mode {
            Routing::Mirrored => {
                let inverse = Column::read(input)?;
                if inverse.len() != direct.len() {
                    return Err(invalid());
                }
                Lookup::Mirrored(inverse)
            }
            Routing::Forward => Lookup::Forward(Shortcuts::read(input, &direct)?),
            Routing::Reverse => Lookup::Reverse(Shortcuts::read(input, &direct)?),
        };
        Ok(Self { direct, lookup })
    }
}
