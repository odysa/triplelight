//! A retained FIFO for one endpoint signature. All visits through the
//! depth of the next unexpanded head have already been discovered.
use super::super::{funded::Reader, steps::Stream};
use super::positions::{Positions, NIL};
use super::{links::Graph, Budget, Failure, Stats};
use crate::contract::Work;

#[derive(Clone, Copy)]
struct Visit {
    head: usize,
    depth: usize,
}
#[derive(Clone, Copy)]
struct Step {
    parent: usize,
    via: u64,
}
#[derive(Default)]
pub(super) struct Trace(Vec<Step>);
impl Trace {
    pub fn bytes(&self) -> usize {
        self.0.capacity() * std::mem::size_of::<Step>()
    }
    pub fn spell(&self, mut at: usize, forward: bool, out: &mut Vec<u64>) {
        let start = out.len();
        while self.0[at].parent != NIL {
            let v = self.0[at];
            out.push(v.via);
            at = v.parent;
        }
        if forward {
            out[start..].reverse();
        }
    }
}

pub(super) struct Cursor<'db> {
    backward: bool,
    queue: Vec<Visit>,
    trace: Option<Trace>,
    position: Option<Positions>,
    next: usize,
    residual: u64,
    largest: u64,
    partial: Vec<Stream>,
    reader: Option<Reader<'db>>,
    balance: u64,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Meeting {
    transitions: usize,
    head: usize,
    left: usize,
    right: usize,
    left_depth: usize,
}
impl Meeting {
    pub fn edges(self) -> usize {
        self.transitions + 1
    }
    pub fn sides(self) -> [usize; 2] {
        [self.left_depth, self.transitions - self.left_depth]
    }
    pub fn interior(self, left: &Trace, right: &Trace, out: &mut Vec<u64>) {
        left.spell(self.left, true, out);
        right.spell(self.right, false, out);
    }
}

impl<'db> Cursor<'db> {
    pub fn seed(
        heads: &[usize],
        backward: bool,
        trace: bool,
        budget: &mut Budget,
    ) -> Result<Self, Failure> {
        let mut cursor = Self {
            backward,
            queue: Vec::new(),
            trace: trace.then(Trace::default),
            position: None,
            next: 0,
            residual: 0,
            largest: 0,
            partial: Vec::new(),
            reader: None,
            balance: 0,
        };
        for &h in heads {
            cursor.insert(
                Visit { head: h, depth: 0 },
                Step {
                    parent: NIL,
                    via: 0,
                },
                budget,
            )?;
        }
        Ok(cursor)
    }

    /// Unexpanded, sorted seed rows are already searchable. A passive
    /// opposite side never needs an image-wide position directory.
    fn index(&mut self, n: usize, budget: &mut Budget) -> Result<(), Failure> {
        if self.position.is_none() {
            let mut positions = Positions::new(n, budget)?;
            for (i, v) in self.queue.iter().enumerate() {
                positions.claim(v.head, i, budget)?;
            }
            self.position = Some(positions);
        }
        Ok(())
    }
    fn locate(&self, head: usize) -> usize {
        match &self.position {
            Some(lookup) => lookup.read(head),
            None => self
                .queue
                .binary_search_by_key(&head, |v| v.head)
                .unwrap_or(NIL),
        }
    }
    fn insert(&mut self, v: Visit, step: Step, budget: &mut Budget) -> Result<(), Failure> {
        let fresh = match &mut self.position {
            Some(map) => map.claim(v.head, self.queue.len(), budget)?,
            None => self.queue.last().is_none_or(|prev| prev.head != v.head),
        };
        if fresh {
            budget.push(&mut self.queue, v)?;
            if let Some(trace) = &mut self.trace {
                budget.push(&mut trace.0, step)?;
            }
        }
        Ok(())
    }

    fn probe(&self, at: usize, peer: &Self, best: &mut Contacts) {
        let v = self.queue[at];
        let other = peer.locate(v.head);
        if other != NIL {
            let (left, right) = if self.backward {
                (other, at)
            } else {
                (at, other)
            };
            let hit = Meeting {
                transitions: v.depth + peer.queue[other].depth,
                head: v.head,
                left_depth: if self.backward {
                    peer.queue[other].depth
                } else {
                    v.depth
                },
                left,
                right,
            };
            best.add(hit);
        }
    }

    fn advance(
        &mut self,
        peer: &Self,
        search: &mut Search<'_, 'db>,
        best: &mut Contacts,
    ) -> Result<(), Failure> {
        self.index(search.graph.len(), search.budget)?;
        let mark = self.queue.len();
        let parent = self.next;
        let node = self.queue[parent];
        let side = usize::from(self.backward);
        let before = search.work.read_bytes;
        let mut status = Ok(());
        let v = |head| Visit {
            head,
            depth: node.depth + 1,
        };
        let complete = if search.stats.funded {
            if self.reader.is_none() {
                self.reader = Some(search.graph.reader(self.backward, search.budget)?);
            }
            let reader = self.reader.as_mut().unwrap();
            search.stats.expanded[side] += u64::from(reader.idle());
            let found = reader.poll(
                node.head,
                std::mem::take(&mut self.balance),
                &mut search.stats.explored[side],
                search.work,
            );
            let done = reader.idle();
            if let Some((head, via)) = found {
                status = self.insert(v(head), Step { parent, via }, search.budget);
            }
            done
        } else if search.stats.sliced {
            if self.partial.is_empty() {
                self.partial = search.budget.blank(1, Stream::default())?;
            }
            let st = &mut self.partial[0];
            search.stats.expanded[side] += u64::from(st.idle());
            let found = search.graph.step(
                st,
                node.head,
                self.backward,
                &mut search.stats.explored[side],
                search.work,
            );
            let done = st.idle();
            if let Some((head, via)) = found {
                status = self.insert(v(head), Step { parent, via }, search.budget);
            }
            done
        } else {
            search.stats.expanded[side] += 1;
            search.graph.expand(
                node.head,
                self.backward,
                &mut |head, via| {
                    status = self.insert(v(head), Step { parent, via }, search.budget);
                    status.is_ok()
                },
                &mut search.stats.explored[side],
                search.work,
            );
            true
        };
        if complete {
            self.next += 1;
            search.stats.completed[side] += 1;
        }
        let charged = search.work.read_bytes - before;
        debug_assert!(!search.stats.sliced || charged <= 3168);
        debug_assert!(!search.stats.funded || charged <= 24);
        search.stats.expansion_bytes[side] += charged;
        self.largest = self.largest.max(charged);
        if matches!(search.schedule, Schedule::Charge { .. }) {
            debug_assert_eq!(self.residual, 0);
            self.residual = charged;
        }
        search.stats.units[side] += 1;
        status?;
        search.stats.contacts[1] += (self.queue.len() - mark) as u64;
        for i in mark..self.queue.len() {
            self.probe(i, peer, best);
        }
        Ok(())
    }

    fn remaining(&self) -> u64 {
        self.reader.as_ref().map_or(0, Reader::price) - self.balance
    }
    fn depth(&self) -> Option<usize> {
        self.queue.get(self.next).map(|v| v.depth)
    }
    pub fn account(&self, side: usize, stats: &mut Stats) {
        stats.pending[side] += self.balance;
        stats.residual[side] += self.residual;
        stats.allowance[side] += self.largest;
        stats.maximum[side] = stats.maximum[side].max(self.largest);
    }
    pub fn visits(&self) -> u64 {
        self.queue.len() as u64
    }
    pub fn trace(self) -> Trace {
        self.trace.expect("witness policy requested traces")
    }
}

#[derive(Default)]
struct Contacts {
    best: Option<Meeting>,
    improved: bool,
}
impl Contacts {
    fn add(&mut self, hit: Meeting) {
        if self.best.is_none_or(|prior| hit < prior) {
            self.improved |= self
                .best
                .is_some_and(|old| old.transitions > hit.transitions);
            self.best = Some(hit);
        }
    }
}

#[derive(Clone, Copy)]
pub(super) enum Schedule {
    Fixed([bool; 2]),
    Charge { sliced: bool },
    Funded,
}

pub(super) struct Search<'a, 'db> {
    graph: &'a Graph<'db>,
    schedule: Schedule,
    stats: &'a mut Stats,
    budget: &'a mut Budget,
    work: &'a mut Work,
}
impl<'a, 'db> Search<'a, 'db> {
    pub fn new(
        graph: &'a Graph<'db>,
        schedule: Schedule,
        stats: &'a mut Stats,
        budget: &'a mut Budget,
        work: &'a mut Work,
    ) -> Self {
        Self {
            graph,
            schedule,
            stats,
            budget,
            work,
        }
    }
    pub fn meet(
        &mut self,
        left: &mut Cursor<'db>,
        right: &mut Cursor<'db>,
    ) -> Result<Option<Meeting>, Failure> {
        let mut hit = Contacts::default();
        let (short, long) = if left.queue.len() <= right.queue.len() {
            (&*left, &*right)
        } else {
            (&*right, &*left)
        };
        let expanded = self.stats.units;
        for (i, visit) in short.queue.iter().enumerate() {
            if hit
                .best
                .is_some_and(|m| m.transitions == 0 || visit.depth > m.transitions)
            {
                break;
            }
            self.stats.contacts[0] += 1;
            short.probe(i, long, &mut hit);
        }
        while let (Some(f), Some(r)) = (left.depth(), right.depth()) {
            // Every head path with <=f+r transitions intersects the two
            // discovered balls. A best candidate one longer is also exact.
            if hit.best.is_some_and(|m| m.transitions <= f + r + 1) {
                break;
            }
            match self.schedule {
                Schedule::Fixed(active) => {
                    if active[0] {
                        left.advance(right, self, &mut hit)?;
                    }
                    if active[1] {
                        right.advance(left, self, &mut hit)?;
                    }
                }
                Schedule::Funded => {
                    // Both next prices are known before either lookup.
                    // Finish free events before adding more credit.
                    let amount = left.remaining().min(right.remaining());
                    self.stats.service += amount;
                    left.balance += amount;
                    right.balance += amount;
                    if left.remaining() == 0 {
                        left.advance(right, self, &mut hit)?;
                    } else {
                        right.advance(left, self, &mut hit)?;
                    }
                }
                Schedule::Charge { .. } => {
                    // The pair is still unresolved. Equal depletion fits
                    // an offline deficit on at least one coordinate.
                    let common = left.residual.min(right.residual);
                    self.stats.service += common;
                    left.residual -= common;
                    right.residual -= common;
                    if left.residual == 0 {
                        left.advance(right, self, &mut hit)?;
                    } else {
                        right.advance(left, self, &mut hit)?;
                    }
                }
            }
        }
        self.stats.reused += u64::from(expanded == self.stats.units);
        self.stats.improved += u64::from(hit.improved);
        Ok(hit.best)
    }
}
