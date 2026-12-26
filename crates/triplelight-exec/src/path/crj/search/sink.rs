//! Schedule demands from observed seed contacts. Before any cursor moves,
//! either commit one proof or find a sink of the live dependency graph.
//! This graph is implicit. Only arcs of the current DFS are retained.
mod classes;
mod prices;

use super::super::Verdict;
use super::spokes::{Fact, Facts, MAX_CONTACTS, Outcome, Plan, WIDTH};
use super::super::protocol::Contacts;
use super::{END, Mark, Mode, Meter, NonZeroU32, Pair, Proof, Searches, Side, Space, Table};
use std::ops::Range;

type Roots = (u32, u32);

/// Absence, unfinished and proved false have three different meanings.
/// Only unfinished demands in this same bag create arcs. A bounded probe
/// writes to the stack before any persistent scratch space is requested.
struct Links<'a> {
    table: &'a Table<Verdict>,
    pending: [u32; MAX_CONTACTS],
    len: usize,
}

impl<'a> Links<'a> {
    fn new(table: &'a Table<Verdict>) -> Self {
        Self { table, pending: [0; MAX_CONTACTS], len: 0 }
    }

    fn pending(&self) -> &[u32] { &self.pending[..self.len] }
}

impl Facts for Links<'_> {
    fn linked(&self) -> bool { self.len != 0 }

    fn singleton(&self, meter: &mut Meter) { meter.sink_round(2, 1) }

    fn probe(&mut self, pair: Pair, _: bool, meter: &mut Meter) -> Fact {
        let id = self.table.find(pair);
        let answer = id.and_then(|i| self.table.answer(i));
        meter.citation(answer);
        match (id, answer) {
            (_, Some(value)) => Fact::Known(value),
            (Some(i), None) => {
                meter.sink_link();
                self.pending[self.len] = i;
                self.len += 1;
                Fact::Pending
            }
            _ => Fact::Absent,
        }
    }
}

impl Side<'_> {
    fn tail_mark(&self, id: u32) -> Mark {
        NonZeroU32::new(self.roots.get(id).tail.wrapping_add(1))
    }

    fn crosses(&self, id: u32, mark: Mark, other: &Self, there: u32, space: &Space<'_>) -> bool {
        self.arrivals(Some(id), mark, space).any(|(_, v)| other.has(there, v))
    }
}

impl Searches<'_> {
    /// The first check scans the smaller side. Once disjointness is
    /// established, an intersection needs at least one fresh arrival.
    fn new_meeting(&self, (f,r): Roots, marks: &mut [Mark; 2], space: &Space<'_>) -> bool {
        let (a,b) = (&self.forward, &self.reverse);
        let hit = if *marks == [None, None] {
            a.intersects(f, b, r, space)
        } else {
            a.crosses(f, marks[0], b, r, space) || b.crosses(r, marks[1], a, f, space)
        };
        *marks = [a.tail_mark(f), b.tail_mark(r)];
        hit
    }
}

/// Numeric ordinals replace recursion and borrowed references. Until
/// the first pop all discovered demands, including completed children,
/// are on Tarjan's stack. The DFS call chain follows parent links.
struct Frame {
    ordinal: u32,
    roots: Roots,
    parent: u32,
    low: u32,
    children: Range<usize>,
    covered: bool,
}

#[derive(Clone, Copy)]
struct Memo {
    position: u32,
    marks: [Mark; 2],
}

struct Trail {
    memo: Vec<Memo>,
    stepped: Vec<[u64; 2]>,
    stack: Vec<Frame>,
    arcs: Vec<u32>,
    top: u32,
    depth: usize,
}

fn filled<T: Copy>(n: usize, value: T, space: &mut Space<'_>) -> Option<Vec<T>> {
    let mut items = Vec::new();
    space.grow(&mut items, n)?;
    while items.len() < n {
        space.check();
        items.resize(n.min(items.len() + 4096), value);
    }
    Some(items)
}

fn reserve<T>(v: &mut Vec<T>, add: usize, space: &mut Space<'_>) -> Option<()> {
    let needed = v.len().checked_add(add)?;
    if needed > v.capacity() {
        space.grow(v, needed.checked_next_power_of_two()?.max(4))?;
    }
    Some(())
}

enum Next {
    Inspect(u32),
    Closed,
    Sink(u32),
}

impl Trail {
    fn new(count: usize, space: &mut Space<'_>) -> Option<Self> {
        // There can be at most count distinct roots per role.
        Some(Self {
            memo: filled(count, Memo { position: END, marks: [None; 2] }, space)?,
            stepped: filled(count.div_ceil(64), [0; 2], space)?,
            stack: Vec::new(), arcs: Vec::new(), top: END, depth: 0,
        })
    }

    fn enter(&mut self, ordinal: u32, meter: &mut Meter, space: &mut Space<'_>) -> &mut [Mark; 2] {
        meter.sink_frame(self.depth + 1, space);
        &mut self.memo[ordinal as usize].marks
    }

    fn push(&mut self, ordinal: u32, roots: Roots, arcs: &[u32], covered: bool, space: &mut Space<'_>) -> Option<()> {
        reserve(&mut self.stack, 1, space)?;
        reserve(&mut self.arcs, arcs.len(), space)?;
        let start = self.arcs.len();
        self.arcs.extend_from_slice(arcs);
        let position = self.stack.len() as u32;
        self.stack.push(Frame {
            ordinal, roots, parent: self.top, low: position,
            children: start..self.arcs.len(), covered,
        });
        self.memo[ordinal as usize].position = position;
        self.top = position;
        self.depth += 1;
        Some(())
    }

    /// Only the first pop is guaranteed to be a sink in the current
    /// graph. Transfer signs or close the component at that exact
    /// boundary, before exposing any new cursor position.
    fn next(&mut self, classes: &mut classes::Classes, table: &mut Table<Verdict>,
        meter: &mut Meter, space: &mut Space<'_>) -> Option<Next> {
        loop {
            let top = self.top;
            let frame = &mut self.stack[top as usize];
            for edge in frame.children.by_ref() {
                let id = self.arcs[edge];
                let pos = self.memo[id as usize].position;
                if pos == END { return Some(Next::Inspect(id)) }
                frame.low = frame.low.min(pos);
            }
            if frame.low == top {
                let closed = classes.close(&self.stack[top as usize..], table, meter, space)?;
                return Some(if closed { Next::Closed } else { Next::Sink(top) })
            }
            if self.depth.is_multiple_of(1024) { space.check() }
            self.depth -= 1;
            self.top = frame.parent;
            let low = frame.low;
            let parent = &mut self.stack[self.top as usize];
            parent.low = parent.low.min(low);
        }
    }

    /// Pop in reverse discovery order. The same term in two directions
    /// denotes two separate cursors. A shared target is paid only once.
    fn advance(
        &mut self, start: u32, cadence: &mut classes::Cadence, meter: &mut Meter, space: &mut Space<'_>,
        mut step: impl FnMut(u32, u32, bool, &mut Meter, &mut Space<'_>) -> Option<()>,
    ) -> Option<()> {
        meter.round(space);
        let mut roles = 0;
        let members = &self.stack[start as usize..];
        // A single representative can save repeated negative searches,
        // at the risk of overlooking a cheap exit at another member.
        let anchor = cadence.representative(members.len());
        let active = if anchor { &members[..1] } else { members };
        for (i, frame) in active.iter().rev().enumerate() {
            if i.is_multiple_of(1024) { space.check() }
            for (id, reverse) in [(frame.roots.0, false), (frame.roots.1, true)] {
                let word = &mut self.stepped[id as usize / 64][usize::from(reverse)];
                let mask = 1 << (id % 64);
                if *word & mask == 0 {
                    *word |= mask;
                    step(frame.ordinal, id, reverse, meter, space)?;
                    roles += 1;
                }
            }
        }
        cadence.record(anchor, roles, meter);
        meter.sink_round(roles, members.len());
        Some(())
    }

    fn restart(&mut self, space: &Space<'_>) {
        // A new proof or posting changes live arcs. Forget the graph,
        // keeping only the per-demand disjoint-prefix certificates.
        for (i, frame) in self.stack.drain(..).enumerate() {
            if i.is_multiple_of(1024) { space.check() }
            self.memo[frame.ordinal as usize].position = END;
            self.stepped[frame.roots.0 as usize / 64][0] = 0;
            self.stepped[frame.roots.1 as usize / 64][1] = 0;
        }
        self.arcs.clear();
        self.top = END;
        self.depth = 0;
    }
}

impl Searches<'_> {
    pub(super) fn schedule_sink(
        &mut self, table: &mut Table<Verdict>, mode: Mode, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<()> {
        let (wide, solo, rule) = match mode {
            Mode::Sink { wide, solo } => (wide, solo, None),
            Mode::Bid { wide, .. } => (wide, false, None),
            Mode::Cycle { wide, rule } => (wide, false, Some(rule)),
            _ => return None,
        };
        let mut cadence = classes::Cadence::new(rule);
        let mut classes = classes::Classes::new(rule);
        let mut bids = mode.tariff().map(prices::Round::new);
        let mut trail = Trail::new(table.len(), space)?;
        let width = if wide { WIDTH } else { 1 };
        let mut start = 0;
        while start < table.len() as u32 {
            if start.is_multiple_of(4096) { space.check() }
            if table.answer(start).is_some() { start += 1; continue }
            let mut ordinal = start;
            loop {
                space.check();
                let pair = table.demand(ordinal);
                let marks = trail.enter(ordinal, meter, space);
                let f = self.forward.open(pair.0, false, space)?;
                let r = self.reverse.open(pair.1, false, space)?;
                let roots = (f,r);
                let mut links = Links::new(table);
                let mut covered = false;
                let mut proof = self.trivial(pair, meter)
                    .or_else(|| self.known(pair, (f, r), None, &mut None, space))
                    .or_else(|| self.new_meeting(roots, marks, space).then_some(Proof::Meet));
                if proof.is_none() {
                    let plan = Plan::new(pair, self.p?, roots, wide, Contacts::Both);
                    match self.survey(plan, &mut links, solo, meter, space)? {
                        Outcome::Proven(answer) => proof = Some(answer),
                        Outcome::Restart => break,
                        Outcome::Pending { covered: pending } => covered = pending,
                    }
                }
                if let Some(proof) = proof {
                    classes.commit(ordinal, proof, table, meter, space)?;
                    break
                }
                trail.push(ordinal, roots, links.pending(), covered, space)?;
                match trail.next(&mut classes, table, meter, space)? {
                    Next::Closed => break,
                    Next::Inspect(id) => ordinal = id,
                    Next::Sink(first) => {
                        let posting = (self.p?, width);
                        trail.advance(first, &mut cadence, meter, space, |id, root, reverse, meter, space| {
                            let side = if reverse { &mut self.reverse } else { &mut self.forward };
                            if let Some(round) = &mut bids {
                                round.offer(side, root, id, reverse, space)
                            } else {
                                side.step_seed(root, posting, table.demand(id), reverse, meter, space)?;
                                Some(())
                            }
                        })?;
                        if let Some(round) = &mut bids {
                            round.settle([&mut self.forward, &mut self.reverse], posting, table, meter, space)?;
                        }
                        break
                    }
                }
            }
            trail.restart(space);
        }
        Some(())
    }
}
