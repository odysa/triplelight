//! Only exceptions to the identity need coding. Positions in the stable
//! terminal interval of an owner map back to strictly increasing alias IDs.
use super::super::{
    alphabet::Alphabet,
    bits::Matrix,
    image::{malformed, Decoder, Encoder},
};
use crate::contract::{Triple, Work};
use std::{io, ops::Range};

pub(super) struct Directory {
    exceptions: Alphabet,
    heads: Alphabet,
    ownership: Matrix,
}

/// Use the full opposite ID, never an evolving class or a hash. In the joint
/// case the direction is part of the color, including for self loops.
pub(super) fn classes(sorted: &[Triple], incoming: bool, outgoing: bool) -> Vec<(u64, u64)> {
    let mut arcs = Vec::with_capacity(sorted.len() * (incoming as usize + outgoing as usize));
    for group in sorted.chunk_by(|a, b| a == b) {
        let [s, p, o] = group[0];
        if outgoing {
            arcs.push((s, (false, p, o)));
        }
        if incoming {
            arcs.push((o, (true, p, s)));
        }
    }
    arcs.sort_unstable();
    type Color = (bool, u64, u64);
    fn signature(group: &[(u64, Color)]) -> impl Iterator<Item = Color> + '_ {
        group.iter().map(|a| a.1)
    }
    let mut groups: Vec<_> = arcs.chunk_by(|a, b| a.0 == b.0).collect();
    groups.sort_unstable_by(|a, b| {
        a.len()
            .cmp(&b.len())
            .then_with(|| signature(a).cmp(signature(b)))
            .then_with(|| a[0].0.cmp(&b[0].0))
    });
    let mut aliases = Vec::new();
    for family in groups.chunk_by(|a, b| a.len() == b.len() && signature(a).eq(signature(b))) {
        let owner = family[0][0].0;
        aliases.extend(family[1..].iter().map(|g| (g[0].0, owner)));
    }
    aliases.sort_unstable();
    aliases
}

impl Directory {
    pub(super) fn owners<'a>(&'a self, w: &'a mut Work) -> impl Iterator<Item = u64> + 'a {
        (0..self.heads.len()).map(|rank| self.heads.get(rank, w))
    }

    pub(super) fn aliases(&self) -> &Alphabet {
        &self.exceptions
    }

    pub(super) fn build(aliases: &[(u64, u64)]) -> Self {
        let exceptions = Alphabet::sorted(aliases.iter().map(|p| p.0).collect()).compact();
        let mut ids: Vec<_> = aliases.iter().map(|p| p.1).collect();
        ids.sort_unstable();
        ids.dedup();
        let codes = aliases
            .iter()
            .map(|p| ids.binary_search(&p.1).unwrap())
            .collect();
        let ownership = Matrix::new(codes, ids.len(), true);
        Self {
            exceptions,
            heads: Alphabet::sorted(ids).compact(),
            ownership,
        }
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.exceptions.len() as u64])?;
        self.exceptions.encode(out)?;
        self.heads.encode(out)?;
        self.ownership.encode(out)
    }

    pub(super) fn decode(input: &mut Decoder) -> io::Result<Self> {
        let n = input.number()?;
        let exceptions = Alphabet::decode(input, n)?;
        let heads = Alphabet::decode(input, n)?;
        if exceptions.len() != n {
            return Err(malformed());
        }
        let ownership = Matrix::decode(input, n, heads.len(), true)?;
        let directory = Self {
            exceptions,
            heads,
            ownership,
        };
        let mut w = Work::default();
        let mut covered = 0;
        for i in 0..directory.heads.len() {
            let id = directory.heads.get(i, &mut w);
            let span = directory.ownership.map(0..n, i, &mut w);
            if span.is_empty()
                || directory.representative(id, &mut w) != id
                || directory.member(span.start, &mut w) <= id
            {
                return Err(malformed());
            }
            covered += span.len();
        }
        if covered != n {
            return Err(malformed());
        }
        Ok(directory)
    }

    pub(super) fn representative(&self, id: u64, w: &mut Work) -> u64 {
        self.exceptions
            .lookup(id, w)
            .map_or(id, |rank| self.owner_at(rank, w))
    }

    pub(super) fn owner_at(&self, rank: usize, w: &mut Work) -> u64 {
        let (code, _) = self.ownership.route(rank, w);
        self.heads.get(code, w)
    }

    pub(super) fn span(&self, owner: u64, lo: u64, hi: Option<u64>, w: &mut Work) -> Range<usize> {
        let Some(code) = self.heads.lookup(owner, w) else {
            return 0..0;
        };
        let from = if lo <= owner {
            0
        } else {
            self.exceptions.lower(lo, w)
        };
        let end = hi.map_or(self.exceptions.len(), |id| self.exceptions.lower(id, w));
        if from >= end {
            return 0..0;
        }
        self.ownership.map(from..end, code, w)
    }

    pub(super) fn member(&self, position: usize, w: &mut Work) -> u64 {
        let (_, rank) = self.ownership.back(position, w);
        self.exceptions.get(rank, w)
    }
}
