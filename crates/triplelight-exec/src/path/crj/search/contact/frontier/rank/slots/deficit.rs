//! Keep the R+1 largest pending supports when R exact bits remain.
//! Counts only rise. Inserting an increased support may displace a
//! smaller one. Deleting a granted owner costs a bit, so R falls too
//! and the evicted tail never needs to be reconstructed.
use super::{Owner, WIDTH};
use std::cmp::Reverse;

const KEEP: usize = WIDTH as usize + 1;

pub(super) struct Shortlist(Vec<u32>);

impl Shortlist {
    pub(super) const BYTES: u64 = (KEEP * size_of::<u32>()) as u64;

    pub(super) fn new() -> Option<Self> {
        let mut top = Vec::new();
        top.try_reserve_exact(KEEP).ok()?;
        Some(Self(top))
    }

    pub(super) fn remove(&mut self, index: usize) {
        if let Some(pos) = self.0.iter().position(|&v| v as usize == index) {
            self.0.remove(pos);
        }
    }

    pub(super) fn increase(&mut self, owners: &[Owner], index: usize) {
        self.remove(index);
        let key = |k: u32| (Reverse(owners[k as usize].count), k);
        let candidate = key(index as u32);
        let pos = self.0.partition_point(|&k| key(k) < candidate);
        if pos < KEEP {
            if self.0.len() == KEEP {
                self.0.pop();
            }
            self.0.insert(pos, index as u32);
        }
    }

    /// After taking the largest support now, R other owners could
    /// overflow the remaining R-1 slots. Their least total cost is
    /// the sum of the next R deficits, including zero-support owners.
    /// Equality is unsafe, since the entire remaining mass may arrive.
    pub(super) fn safe(
        &self,
        owners: &[Owner],
        size: u32,
        free: u32,
        remaining: u32,
    ) -> Option<usize> {
        let (&first, rest) = self.0.split_first()?;
        let promised: u32 = rest
            .iter()
            .take(free as usize)
            .map(|&j| owners[j as usize].count)
            .sum();
        let threshold = size / (WIDTH + 1) + 1;
        let cost = free * threshold - promised;
        (remaining < cost).then_some(first as usize)
    }
}
