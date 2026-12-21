//! A retained FIFO for one endpoint signature. All visits through the
//! depth of the next unexpanded head have already been discovered.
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

pub(super) struct Cursor {
    backward: bool,
    queue: Vec<Visit>,
    trace: Option<Trace>,
    position: Option<Positions>,
    next: usize,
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

impl Cursor {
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
        search: &mut Search<'_>,
        best: &mut Contacts,
    ) -> Result<(), Failure> {
        self.index(search.graph.len(), search.budget)?;
        let mark = self.queue.len();
        let parent = self.next;
        let node = self.queue[parent];
        self.next += 1;
        let side = usize::from(self.backward);
        search.stats.expanded[side] += 1;
        let mut status = Ok(());
        let before = search.work.read_bytes;
        search.graph.expand(
            node.head,
            self.backward,
            &mut |head, via| {
                let v = Visit {
                    head,
                    depth: node.depth + 1,
                };
                status = self.insert(v, Step { parent, via }, search.budget);
                status.is_ok()
            },
            &mut search.stats.explored[side],
            search.work,
        );
        search.stats.expansion_bytes[side] += search.work.read_bytes - before;
        status?;
        search.stats.contacts[1] += (self.queue.len() - mark) as u64;
        for i in mark..self.queue.len() {
            self.probe(i, peer, best);
        }
        Ok(())
    }

    fn depth(&self) -> Option<usize> {
        self.queue.get(self.next).map(|v| v.depth)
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

pub(super) struct Search<'a> {
    graph: &'a Graph<'a>,
    lanes: [bool; 2],
    stats: &'a mut Stats,
    budget: &'a mut Budget,
    work: &'a mut Work,
}
impl<'a> Search<'a> {
    pub fn new(
        graph: &'a Graph,
        lanes: [bool; 2],
        stats: &'a mut Stats,
        budget: &'a mut Budget,
        work: &'a mut Work,
    ) -> Self {
        Self {
            graph,
            lanes,
            stats,
            budget,
            work,
        }
    }
    pub fn meet(
        &mut self,
        left: &mut Cursor,
        right: &mut Cursor,
    ) -> Result<Option<Meeting>, Failure> {
        let mut hit = Contacts::default();
        let (short, long) = if left.queue.len() <= right.queue.len() {
            (&*left, &*right)
        } else {
            (&*right, &*left)
        };
        let expanded = self.stats.expanded;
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
            if self.lanes[0] {
                left.advance(right, self, &mut hit)?;
            }
            if self.lanes[1] {
                right.advance(left, self, &mut hit)?;
            }
        }
        self.stats.reused += u64::from(expanded == self.stats.expanded);
        self.stats.improved += u64::from(hit.improved);
        Ok(hit.best)
    }
}
