use crate::base::Axes;
use std::{cmp::Reverse, collections::BinaryHeap};
#[inline]
pub(crate) fn lower(n: usize, mut before: impl FnMut(usize) -> bool) -> usize {
    let (mut a, mut b) = (0, n);
    while a < b {
        let m = (a + b) / 2;
        if before(m) {
            a = m + 1;
        } else {
            b = m;
        }
    }
    a
}

// Stable, deterministic choice using at most k+1 counters, independent of G.
pub(crate) fn top(a: &Axes, k: usize) -> Vec<usize> {
    let mut heap = BinaryHeap::with_capacity(k + 1);
    for g in 0..a.groups() {
        let v = Reverse((a.degree(g), Reverse(g)));
        if heap.len() < k || v < *heap.peek().unwrap() {
            heap.push(v);
            if heap.len() > k {
                heap.pop();
            }
        }
    }
    heap.into_sorted_vec()
        .into_iter()
        .map(|Reverse((_, Reverse(g)))| g)
        .collect()
}
