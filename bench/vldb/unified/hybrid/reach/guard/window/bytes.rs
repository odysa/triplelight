//! A coarse code partitions *live* ranks. One possible rank needs
//! a full comparison. Two or more leave the Hull search unchanged.
use super::{Factor, Lookup, Roster};
use std::cmp::Ordering::{Equal, Less};

#[derive(Default, Debug, Eq, PartialEq)]
pub struct Filter {
    pub axes: usize,
    pub setup_id_reads: usize,
    pub filtered: u64,
    pub zones: [u64; 5],
    pub clear: u64,
    pub edge_miss: u64,
    pub edge_hit: u64,
    pub middle_miss: u64,
    pub middle_hit: u64,
    pub multiple: u64,
    pub long_axis: u64,
}

impl Filter {
    /// Both axes carry their fixed storage, even on a wide fallback.
    pub fn descriptor_bytes(&self) -> usize {
        2 * Factor::FILTER_BYTES
    }

    pub(in super::super::super) fn prepare(&mut self, axis: &mut Factor) {
        if let Some(reads) = axis.prepare_filter() {
            self.axes += 1;
            self.setup_id_reads += reads;
        }
    }
}

impl Lookup {
    pub(super) fn filtered(
        &mut self,
        roster: Roster<'_>,
        unseen: u128,
        live: u128,
        id: u64,
        cut: usize,
    ) -> (Option<usize>, usize) {
        if live == 0 || roster.len() > 16 {
            self.filter.long_axis += u64::from(live != 0);
            return self.search::<true>(roster, unseen, live, id);
        }
        let (bucket, right, zone) = roster.bounds(id);
        self.filter.filtered += 1;
        self.filter.zones[zone] += 1;
        let candidates = bucket & live;
        if candidates == 0 {
            self.filter.clear += 1;
            self.filtered_miss += 1;
            // Padding with code 127 can extend the cut past the roster.
            return (None, cut.max(right.min(roster.len())));
        }
        if !candidates.is_power_of_two() {
            self.filter.multiple += 1;
            return self.search::<true>(roster, unseen, live, id);
        }

        let rank = candidates.trailing_zeros() as usize;
        let order = id.cmp(&roster.id(rank));
        let hit = order == Equal;
        if candidates.trailing_zeros() == live.trailing_zeros()
            || candidates.leading_zeros() == live.leading_zeros()
        {
            self.comparisons += 1;
            self.boundary += u64::from(hit);
            self.filter.edge_hit += u64::from(hit);
            // The key can still be inside the hull of live IDs.
            self.filter.edge_miss += u64::from(!hit);
            self.filtered_miss += u64::from(!hit);
        } else {
            self.interior += 1;
            self.probes += 1;
            self.exact += u64::from(hit);
            self.filter.middle_hit += u64::from(hit);
            self.filter.middle_miss += u64::from(!hit);
        }
        (hit.then_some(rank), rank + usize::from(order != Less))
    }
}
