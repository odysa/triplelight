//! A queue entry has one predecessor and one concrete bridge ID.
//! Persistent witness chains share the retained prefixes of the BFS tree.
use super::{budget::Pages, neighbors::Exploration, support::Targets, Budget, Failure};
use crate::contract::Work;

const NIL: usize = usize::MAX;
struct Node {
    h: usize,
    parent: usize,
    via: u64,
    trace: usize,
}

#[derive(Default, Debug)]
pub(super) struct Paths(Vec<(usize, u64)>);
impl Paths {
    pub fn len(&self) -> usize {
        self.0.len()
    }
    pub fn reverse(&self, mut i: usize, out: &mut Vec<u64>) {
        while i != NIL {
            let (parent, via) = self.0[i];
            out.push(via);
            i = parent;
        }
    }
    fn retain(
        &mut self,
        mut i: usize,
        queue: &mut [Node],
        budget: &mut Budget,
    ) -> Result<usize, Failure> {
        let first = self.0.len();
        while queue[i].parent != NIL && queue[i].trace == NIL {
            let next = self.0.len();
            queue[i].trace = next;
            budget.push(&mut self.0, (next + 1, queue[i].via))?;
            i = queue[i].parent;
        }
        if first == self.0.len() {
            Ok(queue[i].trace)
        } else {
            self.0.last_mut().unwrap().0 = queue[i].trace;
            Ok(first)
        }
    }
}

#[derive(Default, Debug)]
pub struct Search {
    pub scheduled: u64,
    pub expanded: u64,
    pub exploration: Exploration,
}

pub(super) struct Frontier {
    visited: Pages<usize>,
    found: Vec<usize>,
    answers: Vec<(usize, usize)>,
    queue: Vec<Node>,
    pub work: Search,
}

impl Frontier {
    pub fn new(n: usize, t: usize, budget: &mut Budget) -> Result<Self, Failure> {
        Ok(Self {
            visited: Pages::new(n, NIL, budget)?,
            found: budget.blank(t, NIL)?,
            answers: Vec::new(),
            queue: Vec::new(),
            work: Search::default(),
        })
    }

    fn offer(
        &mut self,
        epoch: usize,
        h: usize,
        parent: usize,
        via: u64,
        targets: &Targets,
        budget: &mut Budget,
    ) -> Result<(), Failure> {
        if !self.visited.first(h, epoch, budget)? {
            return Ok(());
        }
        let i = self.queue.len();
        budget.push(
            &mut self.queue,
            Node {
                h,
                parent,
                via,
                trace: NIL,
            },
        )?;
        self.work.scheduled += 1;
        for t in targets.at(h) {
            if self.found[t] != epoch {
                self.found[t] = epoch;
                budget.push(&mut self.answers, (t, i))?;
            }
        }
        Ok(())
    }

    pub fn explore(
        &mut self,
        epoch: usize,
        starts: &[usize],
        targets: &Targets,
        mut follow: impl FnMut(
            usize,
            &mut dyn FnMut(usize, u64, &mut Budget) -> bool,
            &mut Exploration,
            &mut Budget,
            &mut Work,
        ) -> Result<(), Failure>,
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<(), Failure> {
        self.queue.clear();
        self.answers.clear();
        for &h in starts {
            if self.answers.len() == targets.active() {
                break;
            }
            self.offer(epoch, h, NIL, 0, targets, budget)?;
        }
        let mut i = 0;
        let mut stats = std::mem::take(&mut self.work.exploration);
        while i < self.queue.len() && self.answers.len() < targets.active() {
            let mut status = Ok(());
            self.work.expanded += 1;
            follow(
                self.queue[i].h,
                &mut |h, x, budget| {
                    status = self.offer(epoch, h, i, x, targets, budget);
                    status.is_ok() && self.answers.len() < targets.active()
                },
                &mut stats,
                budget,
                w,
            )?;
            status?;
            i += 1;
        }
        self.work.exploration = stats;
        self.answers.sort_unstable();
        w.sorted += self.answers.len() as u64;
        Ok(())
    }

    pub fn matches(
        &mut self,
        paths: &mut Paths,
        budget: &mut Budget,
        mut emit: impl FnMut(usize, usize, usize, &mut Budget) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        for &(target, i) in &self.answers {
            let chain = paths.retain(i, &mut self.queue, budget)?;
            emit(target, self.queue[i].h, chain, budget)?;
        }
        Ok(())
    }
}
