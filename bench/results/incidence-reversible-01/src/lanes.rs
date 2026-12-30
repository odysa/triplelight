pub(super) fn width(n: usize) -> usize {
    (usize::BITS - n.saturating_sub(1).leading_zeros()) as usize
}
#[inline(always)]
pub(super) fn before(lane: usize) -> u64 {
    if lane >= 64 {
        u64::MAX
    } else {
        (1u64 << lane) - 1
    }
}
