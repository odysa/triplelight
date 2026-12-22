//! Ordered deadline schedule for an unseen hull of at most 128 ranks.
//! The immutable table is compiled by docs.vldb.role_safe_table. No
//! graph ID, workload statistic, or per-query pointer is encoded here.
use super::{Lookup, Roster};
use std::cmp::Ordering::{Equal, Greater, Less};

const ROOT_BYTES: usize = 2 * 8001;
const WIDTH: usize = 5;
static PLAN: &[u8; 88977] = include_bytes!("safe.bin");

fn index(offset: usize) -> usize {
    usize::from(u16::from_le_bytes([PLAN[offset], PLAN[offset + 1]]))
}

#[derive(Debug, Default, Eq, PartialEq)]
pub(super) struct Visits {
    roots: u64,
    nodes: u64,
}

impl Lookup {
    /// Size of the immutable policy, root reads and node reads. A root
    /// is two bytes, a node five. Node tests are already in ID work.
    pub fn schedule(&self) -> (usize, u64, u64) {
        (PLAN.len(), self.visits.roots, self.visits.nodes)
    }

    pub(super) fn scheduled(
        &mut self,
        roster: Roster<'_>,
        unseen: u128,
        live: u128,
        id: u64,
    ) -> (Option<usize>, usize) {
        debug_assert!(live.count_ones() >= 3);
        let lo = live.trailing_zeros() as usize;
        let hi = (127 - live.leading_zeros()) as usize;
        let n = hi + 1 - unseen.trailing_zeros() as usize;
        let m = hi + 1 - lo;
        let shape = (n - 3) * (n - 2) / 2 + m - 3;
        self.visits.roots += 1;
        let mut node = index(2 * shape);
        let mut base = lo;
        while node != 0 {
            self.visits.nodes += 1;
            let at = ROOT_BYTES + WIDTH * node;
            let pivot = base + usize::from(PLAN[at]);
            let (left, right) = (index(at + 1), index(at + 3));
            let boundary = pivot == lo || pivot == hi;
            self.comparisons += u64::from(boundary);
            self.probes += u64::from(!boundary);
            match id.cmp(&roster.id(pivot)) {
                Less => node = left,
                Greater => {
                    base = pivot + 1;
                    node = right;
                }
                Equal => {
                    if boundary {
                        self.boundary += 1;
                    } else {
                        self.interior += 1;
                        self.exact += 1;
                    }
                    let found = (live & (1 << pivot) != 0).then_some(pivot);
                    let cut = if pivot == hi { roster.len() } else { pivot + 1 };
                    return (found, cut);
                }
            }
        }
        if base == lo || base > hi {
            self.exterior += 1;
        } else {
            self.interior += 1;
        }
        (None, if base > hi { roster.len() } else { base })
    }
}
