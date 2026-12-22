//! One heap on outer endpoint ranks. Only a tie with predicate last
//! needs a second heap, scoped to exactly those competing tails.
use super::{Part, Series, SweepBill, Triple, Work};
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

fn same(queue: &Queue, id: u64) -> bool {
    queue.peek().is_some_and(|&Reverse((next, _))| next == id)
}

pub(super) fn visit(
    parts: &[Part],
    side: usize,
    p: usize,
    turn: bool,
    w: &mut Work,
    bill: &mut SweepBill,
    emit: &mut dyn FnMut(Triple) -> bool,
) {
    let mut heads = Queue::with_capacity(parts.len());
    let mut tails = Queue::with_capacity(if p == 2 { parts.len() } else { 0 });
    let mut lanes = Vec::with_capacity(parts.len());
    for (i, part) in parts.iter().enumerate() {
        let lane = Series::new(part, side, turn);
        offer(&mut heads, lane.peek(w), i, w, &mut bill.heads);
        lanes.push(lane);
        w.buffered += 1;
    }
    bill.controls = lanes.capacity() * size_of::<Series>()
        + (heads.capacity() + tails.capacity()) * size_of::<Reverse<(u64, usize)>>();
    while let Some(Reverse((first, i))) = heads.pop() {
        if p != 2 || !same(&heads, first) {
            let lane = &mut lanes[i];
            lane.start(first, w, &mut bill.space);
            while let Some(last) = lane.tail(w, &mut bill.space) {
                if !emit(lane.row(first, last)) {
                    return;
                }
            }
            offer(&mut heads, lane.peek(w), i, w, &mut bill.heads);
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
                offer(&mut heads, lane.peek(w), j, w, &mut bill.heads);
            }
            if !same(&heads, first) {
                break;
            }
            let Reverse((_, k)) = heads.pop().unwrap();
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
                offer(&mut heads, lane.peek(w), j, w, &mut bill.heads);
            }
        }
    }
}
