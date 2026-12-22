//! No general reader can see the private image until restoration.
//! Every instruction names a single group and carries that group's
//! choice in the padding of a regular trace entry.
use super::{
    bad, bit, network, Book, Column, Demand, Groups, Limits, Orientation, Probe, Shortcuts, State,
    Table, Transition, Work, ABSENT,
};
use std::io;

#[derive(Clone, Copy)]
struct Instruction {
    source: u32,
    expected: u32,
    backward: bool,
    turned: bool,
}
const _: () = assert!(size_of::<Instruction>() == size_of::<Probe>());

pub(super) struct Program {
    code: Vec<Instruction>,
    owners: Vec<usize>,
    lines: Vec<usize>,
}

impl Program {
    pub fn bound(q: usize, c: &Limits) -> usize {
        8 * c.groups.div_ceil(64) + size_of::<Instruction>() * q + 8 * c.moving + 9 * c.lines
    }
    pub fn emit(
        trace: &[Probe],
        demand: &Demand,
        g: &Groups,
        lines: &Book,
        cut: &network::Result,
        c: &Limits,
    ) -> (Self, usize, u128) {
        let mut owners = Table::allocate(c.moving.min(cut.chosen));
        let mut dirty = Table::filled(lines.len(), false);
        let mut manifest = Table::allocate(lines.len());
        let mut code = Table::allocate(trace.len());
        let mut lookups = 0u128;
        let mut chosen = |id: u32| {
            if id == ABSENT {
                return false;
            }
            lookups += 8;
            let i = id as usize;
            cut.tags[i / 64] & bit(i) != 0
        };
        for i in 0..g.len() {
            if chosen(i as u32) {
                g.collect(i, &mut owners, &mut dirty);
            }
        }
        for i in 0..lines.len() {
            if dirty.get(i) {
                manifest.push(lines.key(i));
            }
        }
        for p in trace {
            code.push(Instruction {
                source: p.source,
                expected: p.expected,
                backward: p.backward,
                turned: chosen(demand.assigned(p)),
            });
        }
        let peak = 8 * cut.tags.capacity()
            + code.bytes()
            + owners.bytes()
            + dirty.bytes()
            + manifest.bytes();
        let traffic =
            lookups + code.traffic() + owners.traffic() + dirty.traffic() + manifest.traffic();
        (
            Self {
                code: code.take(),
                owners: owners.take(),
                lines: manifest.take(),
            },
            peak,
            traffic,
        )
    }

    pub fn turn(
        &self,
        index: &Shortcuts,
        col: &mut Column,
        mut audit: impl FnMut(usize),
    ) -> Transition {
        let mut w = Work::default();
        let mut b = Transition::default();
        for &a in &self.owners {
            b.scratch_reads += 8;
            let group = index.gather(col, a, &mut w);
            if group.terminal() == a {
                b.cycles += 1;
            } else {
                b.gaps += 1;
            }
            b.eligible += 1;
            b.fields += group.members().len();
            group.rewrite(col, &mut w, |word| {
                b.writes += 8;
                audit(word / 8);
            });
            b.switched += 1;
        }
        // One logical invalidation per changed line. Execution
        // consumes the manifest generated before the first switch.
        for &line in &self.lines {
            std::hint::black_box(line);
            b.scratch_reads += 8;
            b.lines += 1;
        }
        b.reads = w.read_bytes;
        b.resident = self.code.capacity() * size_of::<Instruction>()
            + 8 * (self.owners.capacity() + self.lines.capacity());
        b.peak = b.resident;
        b
    }
    pub fn run(&self, index: &Shortcuts, col: &Column, repeats: u32) -> io::Result<u64> {
        let states = [
            State::default(),
            State {
                layout: Orientation::Subject,
                directions: Vec::new(),
            },
        ];
        let mut w = Work::default();
        if !self.code.is_empty() {
            for _ in 0..repeats {
                for item in &self.code {
                    let state = &states[usize::from(item.turned)];
                    let slot = item.source as usize;
                    let found = if item.backward {
                        index.incoming(state, col, slot, &mut w)
                    } else {
                        index.outgoing(state, col, slot, &mut w)
                    };
                    if found != item.expected as usize {
                        return Err(bad());
                    }
                }
            }
        }
        Ok(w.read_bytes)
    }
    #[cfg(test)]
    pub(super) fn turned(&self, id: usize) -> bool {
        self.code[id].turned
    }
    #[cfg(test)]
    pub(super) fn manifest(&self) -> &[usize] {
        &self.lines
    }
}
