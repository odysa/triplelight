//! Request pricing for one separate whole stream per (predicate,object).
//! Keep only the coalescer state for the last key in the previous frame.
//! Every other key in that frame has already ended.
use super::shared;
use crate::disk_index::reader::READ_BYTES;

#[derive(Clone, Default)]
pub(super) struct Cost {
    stored: u64,
    primary: u64,
    extents: u64,
    donor: u64,
    requests: u64,
    references: u64,
    suffix: usize,
}

impl Cost {
    /// m keys pay for m full frames. Only the first key can share a
    /// primary read with the preceding frame. A different final key
    /// always starts its own read with the entire current frame.
    pub(super) fn add(&mut self, keys: u16, size: u16, donor: u16, contiguous: bool) {
        self.account(keys, size, donor);
        self.coalesce(size, keys > 1, contiguous);
    }

    /// Frame charges commute. Pay for every read first, even if the
    /// consumer may later be able to extend its preceding request.
    pub(super) fn account(&mut self, keys: u16, size: u16, donor: u16) {
        let m = u64::from(keys);
        self.stored += u64::from(size);
        self.primary += m * u64::from(size);
        self.extents += m;
        self.references += u64::from(donor != 0);
        self.donor += m * u64::from(donor);
        self.requests += if donor != 0 { m } else { 0 };
    }

    /// Refund a primary read at each legal join, now in logical order.
    pub(super) fn coalesce(&mut self, size: u16, mixed: bool, contiguous: bool) {
        let bytes = usize::from(size);
        let joins = contiguous && self.suffix + bytes <= READ_BYTES;
        self.extents -= u64::from(joins);
        if !joins || mixed {
            self.suffix = 0;
        }
        self.suffix += bytes;
    }

    pub(super) fn trace(&self, label: &str, price: Price) {
        eprintln!(
            "pos_cost arm={label} stored={} primary={} extents={} references={} donor={} requests={} score={}",
            self.stored,
            self.primary,
            self.extents,
            self.references,
            self.donor,
            self.requests,
            price.total(self)
        );
    }
}

/// Storage plus expected request bytes and a cost per read. An absent
/// weight means the all-reference experiment with no whole-plan veto.
#[derive(Clone, Copy)]
pub(super) struct Price {
    weight: Option<u32>,
    call: u32,
}

impl Price {
    pub(super) fn configured() -> std::io::Result<Self> {
        Ok(Self::new(
            number("TL_POS_WEIGHT")?,
            number("TL_POS_CALL_BYTES")?.unwrap_or(0),
        ))
    }

    pub(super) fn new(weight: Option<u32>, call: u32) -> Self {
        Self { weight, call }
    }

    /// Make a decision without assuming *any* primary coalescing gains.
    /// On an ordered file reducing a frame cannot increase the minimum
    /// number of adjacent groups under the byte cap. The subsequent
    /// whole-plan check explicitly prices breaks in scatter order.
    pub(super) fn borrow(self, keys: u16, local: usize, donor: usize) -> bool {
        let Some(weight) = self.weight else {
            return true;
        };
        let copies = u128::from(keys) * u128::from(weight);
        let saved = (local - shared::REFERENCE) as u128;
        (1000 + copies) * saved > copies * (donor as u128 + u128::from(self.call))
    }

    fn total(self, cost: &Cost) -> u128 {
        // Fewer than 2^32 frames, 256 keys/frame, two reads/key and
        // 32-bit prices keep even the weighted sum below 2^107.
        let calls = u128::from(cost.extents + cost.requests);
        let reads = u128::from(cost.primary + cost.donor) + calls * u128::from(self.call);
        1000 * u128::from(cost.stored) + u128::from(self.weight.unwrap_or(0)) * reads
    }

    pub(super) fn accepts(self, selected: &Cost, independent: &Cost) -> bool {
        self.weight.is_none() || self.total(selected) < self.total(independent)
    }
}

pub(super) fn number(name: &str) -> std::io::Result<Option<u32>> {
    match std::env::var(name) {
        Ok(s) => s
            .parse()
            .map(Some)
            .map_err(|_| super::invalid("invalid POS output setting")),
        Err(std::env::VarError::NotPresent) => Ok(None),
        Err(_) => Err(super::invalid("invalid POS output setting")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn coalescer_matches_separate_scans_including_shared_boundaries() {
        let mut cost = Cost::default();
        let mut calls = 0;
        let mut bytes = 0;
        let mut donors = 0;
        let mut requests = 0;
        let mut scans: Vec<Vec<(usize, usize, usize)>> = Vec::new();
        // Long runs cross the cap, then mix one, two and three prefixes.
        for i in 0..601 {
            let keys = if i % 100 < 95 { 1 } else { 1 + i % 3 };
            let follows = i % 137 != 0;
            let adjacent = i % 83 != 0;
            let (size, donor) = if i % 7 == 0 { (22, 6000) } else { (5101, 0) };
            cost.add(keys, size, donor, follows && adjacent);
            for key in 0..keys {
                if key != 0 || !follows {
                    scans.push(Vec::new());
                }
                scans
                    .last_mut()
                    .unwrap()
                    .push((usize::from(i / 83), size.into(), donor.into()));
            }
        }
        for scan in scans {
            let mut previous = None;
            let mut accumulated = 0;
            for (run, length, donor) in scan {
                if previous != Some(run) || accumulated + length > READ_BYTES {
                    calls += 1;
                    accumulated = 0;
                }
                previous = Some(run);
                accumulated += length;
                bytes += length as u64;
                donors += donor as u64;
                requests += u64::from(donor != 0);
            }
        }
        assert_eq!(
            (cost.primary, cost.extents, cost.donor, cost.requests),
            (bytes, calls, donors, requests)
        );
    }

    #[test]
    fn ties_favor_local_and_weight_counts_all_overlapping_scans() {
        let price = Price::new(Some(1000), 6);
        assert!(!price.borrow(1, 100, 150));
        assert!(price.borrow(1, 100, 149));
        assert!(!price.borrow(2, 100, 149));
        let max = Price::new(Some(u32::MAX), u32::MAX);
        assert!(!max.borrow(256, 6171, 12342));
        assert!(Price::new(None, u32::MAX).borrow(256, 27, 12342));
    }
}
