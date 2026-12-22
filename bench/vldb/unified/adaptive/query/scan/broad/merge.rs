//! One heap on outer endpoint ranks. Only a tie with predicate last
//! needs a second heap, scoped to exactly those competing tails.
use super::{
    chains::Chains,
    window::{Cost, Window},
    Part, Series, SweepBill, SweepPlan, Triple, Work,
};
use std::{cmp::Reverse, collections::BinaryHeap};

type Queue = BinaryHeap<Reverse<(u64, usize)>>;

fn offer(q: &mut Queue, id: Option<u64>, i: usize, w: &mut Work, total: &mut u64) {
    if let Some(key) = id {
        q.push(Reverse((key, i)));
        w.buffered += 1;
        w.sorted += 1;
        *total += 1;
    }
}

trait Outer {
    fn insert(
        &mut self,
        id: Option<u64>,
        i: usize,
        lanes: &mut [Series<'_>],
        w: &mut Work,
        bill: &mut SweepBill,
    );
    fn next(&mut self, lanes: &mut [Series<'_>], bill: &mut SweepBill) -> Option<(u64, usize)>;
    fn contains_first(&self, id: u64) -> bool;
}

impl Outer for Queue {
    fn insert(
        &mut self,
        id: Option<u64>,
        i: usize,
        _: &mut [Series<'_>],
        w: &mut Work,
        bill: &mut SweepBill,
    ) {
        offer(self, id, i, w, &mut bill.heads)
    }

    fn next(&mut self, _: &mut [Series<'_>], _: &mut SweepBill) -> Option<(u64, usize)> {
        self.pop().map(|Reverse(key)| key)
    }

    fn contains_first(&self, id: u64) -> bool {
        self.peek().is_some_and(|&Reverse((other, _))| other == id)
    }
}

trait Followers {
    fn same_window(&self, x: u64, next: u64) -> bool;
    fn put(&mut self, x: u64, i: usize, lanes: &mut [Series<'_>], cost: &mut Cost);
    fn poll(
        &mut self,
        rival: Option<(u64, usize)>,
        lanes: &mut [Series<'_>],
        cost: &mut Cost,
    ) -> Option<(u64, usize)>;
    fn first(&self) -> Option<u64>;
}

impl Followers for Window {
    fn same_window(&self, x: u64, next: u64) -> bool {
        self.same_window(x, next)
    }
    fn put(&mut self, x: u64, i: usize, _: &mut [Series<'_>], cost: &mut Cost) {
        self.add(x, i, cost);
    }
    fn poll(
        &mut self,
        rival: Option<(u64, usize)>,
        _: &mut [Series<'_>],
        cost: &mut Cost,
    ) -> Option<(u64, usize)> {
        self.pop_before(rival, cost)
    }
    fn first(&self) -> Option<u64> {
        self.first()
    }
}

impl Followers for Chains {
    fn same_window(&self, x: u64, next: u64) -> bool {
        self.same_window(x, next)
    }
    fn put(&mut self, x: u64, i: usize, lanes: &mut [Series<'_>], cost: &mut Cost) {
        self.add(x, i, |j, next| lanes[j].attach(next), cost);
    }
    fn poll(
        &mut self,
        rival: Option<(u64, usize)>,
        lanes: &mut [Series<'_>],
        cost: &mut Cost,
    ) -> Option<(u64, usize)> {
        self.pop_before(rival, |j| lanes[j].unlink(), cost)
    }
    fn first(&self) -> Option<u64> {
        self.first()
    }
}

struct Split<F> {
    far: Queue,
    near: F,
    last: Option<u64>,
}

impl<F: Followers> Outer for Split<F> {
    fn insert(
        &mut self,
        id: Option<u64>,
        i: usize,
        lanes: &mut [Series<'_>],
        w: &mut Work,
        bill: &mut SweepBill,
    ) {
        let Some(x) = id else { return };
        if self.last.is_some_and(|last| self.near.same_window(last, x)) {
            self.near.put(x, i, lanes, &mut bill.window);
            w.buffered += 1;
            w.sorted += 1;
        } else {
            self.far.insert(Some(x), i, lanes, w, bill);
        }
    }

    fn next(&mut self, lanes: &mut [Series<'_>], bill: &mut SweepBill) -> Option<(u64, usize)> {
        let rival = self.far.peek().map(|&Reverse(key)| key);
        let key = self
            .near
            .poll(rival, lanes, &mut bill.window)
            .or_else(|| self.far.next(lanes, bill))?;
        self.last = Some(key.0);
        Some(key)
    }

    fn contains_first(&self, id: u64) -> bool {
        self.far.contains_first(id) || self.near.first() == Some(id)
    }
}

pub(super) fn visit(
    parts: &[Part],
    side: usize,
    p: usize,
    plan: SweepPlan,
    w: &mut Work,
    bill: &mut SweepBill,
    emit: &mut dyn FnMut(Triple) -> bool,
) {
    let far = Queue::with_capacity(parts.len());
    let tails = Queue::with_capacity(if p == 2 { parts.len() } else { 0 });
    bill.controls = (far.capacity() + tails.capacity()) * size_of::<Reverse<(u64, usize)>>();
    let input = Scan {
        parts,
        side,
        p,
        turn: plan != SweepPlan::Ranks,
    };
    if let Some(near) = plan
        .chain()
        .and_then(|(width, mode)| Chains::new(parts.len(), width, mode, &mut bill.window))
    {
        bill.controls += bill.window.bytes;
        bill.window.fixed = size_of::<Split<Chains>>() - size_of::<Queue>();
        input.run(
            Split {
                far,
                near,
                last: None,
            },
            tails,
            w,
            bill,
            emit,
        )
    } else if let Some(near) = plan
        .window()
        .and_then(|(width, owners)| Window::new(parts.len(), width, owners, &mut bill.window))
    {
        bill.controls += bill.window.bytes;
        bill.window.fixed = size_of::<Split<Window>>() - size_of::<Queue>();
        input.run(
            Split {
                far,
                near,
                last: None,
            },
            tails,
            w,
            bill,
            emit,
        )
    } else {
        input.run(far, tails, w, bill, emit)
    }
}

struct Scan<'a> {
    parts: &'a [Part],
    side: usize,
    p: usize,
    turn: bool,
}

impl Scan<'_> {
    fn run(
        self,
        mut heads: impl Outer,
        mut tails: Queue,
        w: &mut Work,
        bill: &mut SweepBill,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let Self {
            parts,
            side,
            p,
            turn,
        } = self;

        let mut lanes = Vec::with_capacity(parts.len());
        for (i, part) in parts.iter().enumerate() {
            let lane = Series::new(part, side, turn);
            heads.insert(lane.peek(w), i, &mut lanes, w, bill);
            lanes.push(lane);
            w.buffered += 1;
        }
        bill.controls += lanes.capacity() * size_of::<Series>();
        while let Some((first, i)) = heads.next(&mut lanes, bill) {
            if p != 2 || !heads.contains_first(first) {
                let lane = &mut lanes[i];
                lane.start(first, w, &mut bill.space);
                while let Some(last) = lane.tail(w, &mut bill.space) {
                    if !emit(lane.row(first, last)) {
                        return;
                    }
                }
                heads.insert(lane.peek(w), i, &mut lanes, w, bill);
                continue;
            }
            bill.ties += 1;
            let mut j = i;
            loop {
                let lane = &mut lanes[j];
                lane.start(first, w, &mut bill.space);
                let last = lane.tail(w, &mut bill.space);
                if last.is_some() {
                    offer(&mut tails, last, j, w, &mut bill.tails);
                } else {
                    heads.insert(lane.peek(w), j, &mut lanes, w, bill);
                }
                if !heads.contains_first(first) {
                    break;
                }
                let (_, k) = heads.next(&mut lanes, bill).unwrap();
                j = k;
            }
            while let Some(Reverse((last, j))) = tails.pop() {
                let lane = &mut lanes[j];
                if !emit(lane.row(first, last)) {
                    return;
                }
                if let Some(next) = lane.tail(w, &mut bill.space) {
                    offer(&mut tails, Some(next), j, w, &mut bill.tails);
                } else {
                    heads.insert(lane.peek(w), j, &mut lanes, w, bill);
                }
            }
        }
    }
}
