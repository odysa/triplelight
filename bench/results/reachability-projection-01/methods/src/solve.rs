//! Physical reader, metered base and role-restricted access.
use super::{
    format::{
        Table,
        project::{Bridge, Domain},
    },
    join::{self, Graph, Outcome},
};
use std::{cell::Cell, mem::size_of};

type Pair = (u64, u64);
pub const MODES: usize = 12;
pub const POLICIES: [&str; 4] = ["S", "O", "CS", "CO"];

pub struct ResultSet {
    pub result: Outcome,
    pub reads: u64,
    pub labels: u64,
    pub degrees: u64,
}

struct Input<'a> {
    table: &'a Table<'a>,
    flip: bool,
    reads: Cell<u64>,
    labels: Cell<u64>,
    degrees: Cell<u64>,
}
impl Graph for Input<'_> {
    fn degree(&self, rev: bool, x: u64) -> u32 {
        self.degrees.set(self.degrees.get() + 1);
        self.table.degree(rev ^ self.flip, x)
    }
    fn visit(&self, rev: bool, x: u64, lo: u64, mut f: impl FnMut(u64) -> bool) {
        self.reads.set(self.reads.get() + 1);
        self.table.visit(rev ^ self.flip, x, lo, |v| {
            self.labels.set(self.labels.get() + 1);
            f(v)
        });
    }
}

pub fn run(
    table: &Table,
    bridge: &Bridge,
    flip: bool,
    pairs: &[Pair],
    mode: usize,
    oracle: bool,
) -> ResultSet {
    assert!(mode < MODES);
    if mode <= 5 {
        let g = Input {
            table,
            flip,
            reads: Cell::default(),
            labels: Cell::default(),
            degrees: Cell::default(),
        };
        let run = match mode {
            4 => 4 + u8::from(oracle),
            5 => 6 + u8::from(oracle),
            _ => mode as u8,
        };
        let result = join::solve(&g, pairs, run);
        return ResultSet {
            result,
            reads: g.reads.get(),
            labels: g.labels.get(),
            degrees: g.degrees.get(),
        };
    }
    // Translation, temporary capacity and drop are inside the measured call.
    let g = Domain::prepare(table, bridge, flip, mode != 6, pairs);
    let local = g.local(pairs);
    let shortcut = bridge.len() == 0 && mode >= 9;
    let mut result = if shortcut {
        let answers = match mode {
            9 => g.edge_mask(&local),
            10 | 11 => g.terminal(&local, mode == 11),
            _ => unreachable!(),
        };
        Outcome {
            work: 0,
            visits: 0,
            peak_bytes: answers.capacity() as u64,
            answers,
            opt: None,
        }
    } else {
        join::solve(&g, &local, if mode == 8 { 0 } else { 4 + u8::from(oracle) })
    };
    let (reads, labels, extra) = g.stats();
    result.peak_bytes += extra + (local.capacity() * size_of::<Pair>()) as u64;
    ResultSet {
        result,
        reads,
        labels,
        degrees: g.meta(),
    }
}
