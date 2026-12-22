//! Eager batch merge versus withheld endpoint tails. A pending rank
//! sorts ahead of any materialized tail for the same endpoint. Pop a
//! pending rank before accessing its band. This bounds the lifetime
//! of a released forward slab by the endpoint interval of its band.
use super::{Order, Part, Series, SweepBill, SweepPlan, Triple, Work};
use std::{cmp::Reverse, collections::BinaryHeap};

/// Removing the winner also fixes a bound valid until the next
/// insertion. Heap operations and capacity have the same charge for
/// projected and eager keys.
struct Contest<T>(BinaryHeap<Reverse<T>>);
impl<T: Ord + Copy> Contest<T> {
    fn new(count: usize, bill: &mut SweepBill) -> Self {
        let queue = BinaryHeap::with_capacity(count);
        bill.controls += queue.capacity() * size_of::<Reverse<T>>();
        Self(queue)
    }
    fn offer(&mut self, key: T, w: &mut Work) {
        self.0.push(Reverse(key));
        w.sorted += 1;
        w.buffered += 1;
    }
    fn winner(&mut self) -> Option<(T, Option<T>)> {
        let Reverse(key) = self.0.pop()?;
        Some((key, self.0.peek().map(|&Reverse(rival)| rival)))
    }
}

pub(super) fn visit(
    parts: &[Part],
    side: usize,
    order: Order,
    plan: SweepPlan,
    w: &mut Work,
    bill: &mut SweepBill,
    emit: &mut dyn FnMut(Triple) -> bool,
) {
    let mut lanes: Vec<_> = parts
        .iter()
        .map(|part| Series::new(part, side, true))
        .collect();
    bill.controls = lanes.capacity() * size_of::<Series>();
    w.buffered += lanes.len() as u64;
    if plan == SweepPlan::Batch {
        batch(&mut lanes, order, w, bill, emit);
    } else {
        deferred(
            &mut lanes,
            order[2] == 1,
            plan == SweepPlan::Released,
            w,
            bill,
            emit,
        );
    }
}

/// Eager control. Each pop emits one maximal constant-predicate run.
fn batch(
    lanes: &mut [Series<'_>],
    order: Order,
    w: &mut Work,
    bill: &mut SweepBill,
    emit: &mut dyn FnMut(Triple) -> bool,
) {
    let mut queue = Contest::new(lanes.len(), bill);
    for (i, lane) in lanes.iter_mut().enumerate() {
        if let Some(row) = lane.advance(w, &mut bill.space) {
            queue.offer((order.map(|c| row[c]), i), w);
        }
    }
    while let Some(((mut key, i), runner)) = queue.winner() {
        let lane = &mut lanes[i];
        let stop = runner.map(|(k, _)| k);
        bill.runs += 1;
        bill.bursts += 1;
        loop {
            let mut row = [0; 3];
            for (j, c) in order.into_iter().enumerate() {
                row[c] = key[j];
            }
            if !emit(row) {
                return;
            }
            let Some(row) = lane.advance(w, &mut bill.space) else {
                break;
            };
            key = order.map(|c| row[c]);
            if stop.is_some_and(|rival| key > rival) {
                queue.offer((key, i), w);
                break;
            }
        }
    }
}

type Front = (u64, Option<u64>, usize);

fn deferred(
    lanes: &mut [Series<'_>],
    last_predicate: bool,
    release: bool,
    w: &mut Work,
    bill: &mut SweepBill,
    emit: &mut dyn FnMut(Triple) -> bool,
) {
    let mut queue = Contest::<Front>::new(lanes.len(), bill);
    for (i, lane) in lanes.iter().enumerate() {
        if let Some(first) = lane.peek(w) {
            queue.offer((first, None, i), w);
            bill.heads += 1;
        }
    }
    let mut prior = None;
    while let Some(((mut first, mut pending, i), stop)) = queue.winner() {
        let lane = &mut lanes[i];
        let mut wrote = false;
        'winner: loop {
            let contested = last_predicate && stop.is_some_and(|(x, _, _)| x == first);
            if pending.is_none() {
                lane.start(first, w, &mut bill.space);
                bill.ties += u64::from(contested);
            }
            while let Some(tail) = pending.take().or_else(|| lane.tail(w, &mut bill.space)) {
                let candidate = (first, Some(tail), i);
                if contested && stop.is_some_and(|rival| candidate > rival) {
                    queue.offer(candidate, w);
                    bill.tails += 1;
                    break 'winner;
                }
                if !wrote {
                    bill.runs += u64::from(prior != Some(i));
                    prior = Some(i);
                    bill.bursts += 1;
                    wrote = true;
                }
                if !emit(lane.row(first, tail)) {
                    return;
                }
            }
            let Some(next) = lane.resume(release, w, bill) else {
                break;
            };
            first = next;
            let candidate = (first, None, i);
            if stop.is_some_and(|rival| candidate > rival) {
                queue.offer(candidate, w);
                bill.heads += 1;
                break;
            }
        }
        bill.empty += u64::from(!wrote);
    }
}
