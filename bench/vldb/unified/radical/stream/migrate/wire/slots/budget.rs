//! Bound each phase before either source is touched. Terms may
//! span the full u64 range and every edge may carry its own PO key.
use super::{exceeded, PointPlan, PredicateMode};
use crate::{
    contract::Order,
    radical::{
        packed::HEADER,
        stair::{Breaks, PointIndex},
    },
};
use std::io;

const FIXED: u64 = 16 << 20;
const PER_PREDICATE: usize = 16640;
const _: () = assert!(super::super::merge::PER_RUN <= PER_PREDICATE);

fn packed(n: usize, extent: usize) -> usize {
    let bits = (usize::BITS - extent.leading_zeros()) as usize;
    8 * (n * bits).div_ceil(64)
}
impl PointPlan {
    /// Positive upper bounds for rows, subjects and predicates. Smaller
    /// and empty inputs are admitted. The temporary slot IDs are u32.
    pub fn new(n: usize, s: usize, p: usize) -> io::Result<Self> {
        if usize::BITS != 64
            || !(1..=u32::MAX as usize).contains(&n)
            || !(1..=n).contains(&s)
            || !(1..=n).contains(&p)
        {
            return Err(exceeded("unsupported point dimensions"));
        }
        Ok(Self { limits: [n, s, p] })
    }
    /// Requested vector storage and logical file length. Includes the
    /// output buffers and run tables. Excludes producer and process RSS.
    pub fn required(self) -> [u64; 2] {
        let [n, s, p] = self.limits;
        let words = n.div_ceil(64);
        let samples = 2 * n / 17;
        let direct = packed(n, n - 1);
        let inverse = 8 * words + packed(words, samples) + packed(samples, n - 1);
        let dirs = 2 * (8 * words + packed(words + 1, n));
        let keys = PredicateMode::Guarded.envelope(n, p);
        let tail = direct + inverse + dirs;
        let writer =
            24 * s + 12 * s.div_ceil(4) + 32 * words + 8 * samples + tail + p * PER_PREDICATE;
        let body = 8 * s + 8 * n + direct + tail;
        [
            writer as u64 + keys + FIXED,
            16 + 30 * HEADER + body as u64 + keys,
        ]
    }
    /// Open directly from a buffered stream. Cycle and order validation
    /// use their bitmaps successively. A scan's heap is also disjoint.
    pub fn read_limit(self, bytes: u64, order: Option<Order>) -> io::Result<u64> {
        if bytes > self.required()[1] {
            return Err(exceeded("point image exceeds envelope"));
        }
        let [n, s, p] = self.limits;
        let heap = order
            .map(|key| PointIndex::workspace(key, s, p))
            .transpose()?
            .unwrap_or_default();
        Ok(bytes + FIXED + heap.max(8 * n.div_ceil(64)) as u64)
    }
    /// At most one resident orientation map plus either scan scratch
    /// or visited slots and a bit per dirty 64-byte payload line.
    #[cfg(feature = "orientation")]
    pub fn orientation_limit(self, bytes: u64) -> io::Result<u64> {
        let n = self.limits[0];
        Ok(self.read_limit(bytes, None)?
            + 8 * n.div_ceil(64) as u64
            + 8 * packed(n, n - 1).div_ceil(4096) as u64)
    }
    #[cfg(feature = "placement")]
    pub fn placement_limit(
        self,
        bytes: u64,
        records: usize,
        repeats: u32,
        mode: crate::radical::placement::Mode,
    ) -> io::Result<u64> {
        let n = self.limits[0];
        let base = self.read_limit(bytes, None)?;
        let workspace = crate::radical::placement::Batch::workspace(mode, n, records, repeats)?;
        Ok(base + workspace.saturating_sub(8 * n.div_ceil(64)) as u64)
    }
    pub fn open(
        self,
        input: &mut dyn io::Read,
        bytes: u64,
        vectors: u64,
    ) -> io::Result<(PointIndex, Breaks)> {
        if vectors < self.read_limit(bytes, None)? {
            return Err(exceeded("insufficient point opening allowance"));
        }
        PointIndex::load(input, bytes, self.limits)
    }
}
