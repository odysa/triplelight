//! Only an alias return can leave a cached head at a pause. In that
//! case the head is strictly greater than the delivered literal.
use super::{Key, Pending};

pub(in super::super) trait Pause: Default {
    fn resume(&self) -> (Option<Pending>, Key);
    fn head(&mut self, id: u64);
    fn alias(&mut self, id: u64, head: u64, start: usize, end: usize, next: Key);
    fn cut(&self) -> Key {
        None
    }
}

#[derive(Default)]
pub(in super::super) struct Separate {
    pending: Option<Pending>,
    next: Key,
}

impl Pause for Separate {
    fn resume(&self) -> (Option<Pending>, Key) {
        (self.pending, self.next)
    }
    fn head(&mut self, id: u64) {
        self.pending = Some(Pending::Head(id));
        self.next = None;
    }
    fn alias(&mut self, _: u64, head: u64, start: usize, end: usize, next: Key) {
        self.pending = (start < end).then_some(Pending::Alias(start, end, head));
        self.next = next;
    }
}

/// Every live alias range is nonempty. Equal bounds are free to
/// distinguish a delayed head from an exhausted alias interval.
/// Absence of a cached head is relative to the delivered literal,
/// leaving the entire ID domain available, including zero and MAX.
#[derive(Default)]
pub(in super::super) struct Shared {
    from: usize,
    end: usize,
    head: u64,
    last: u64,
    next: u64,
}

impl Pause for Shared {
    fn resume(&self) -> (Option<Pending>, Key) {
        let pending = if self.from < self.end {
            Some(Pending::Alias(self.from, self.end, self.head))
        } else if self.from == 1 {
            Some(Pending::Head(self.head))
        } else {
            None
        };
        (pending, (self.next > self.last).then_some(self.next))
    }

    fn head(&mut self, id: u64) {
        *self = Self {
            from: 1,
            end: 1,
            head: id,
            last: id,
            next: id,
        };
    }

    fn alias(&mut self, id: u64, head: u64, start: usize, end: usize, next: Key) {
        debug_assert!(start <= end && next.is_none_or(|x| x > id));
        let (from, end) = if start < end { (start, end) } else { (0, 0) };
        *self = Self {
            from,
            end,
            head,
            last: id,
            next: next.unwrap_or(id),
        };
    }

    fn cut(&self) -> Key {
        Some(self.last)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cached_head_is_relative_even_at_the_last_possible_literal() {
        let mut paused = Shared::default();
        assert_eq!(paused.resume(), (None, None));
        paused.head(0);
        assert_eq!(paused.resume(), (Some(Pending::Head(0)), None));
        let max = u64::MAX;
        paused.alias(max - 1, 0, 2, usize::MAX, Some(max));
        assert_eq!(paused.cut(), Some(max - 1));
        assert_eq!(
            paused.resume(),
            (Some(Pending::Alias(2, usize::MAX, 0)), Some(max))
        );
        paused.alias(max, 0, usize::MAX, usize::MAX, None);
        assert_eq!(paused.cut(), Some(max));
        assert_eq!(paused.resume(), (None, None));
        paused.head(max);
        assert_eq!(paused.resume(), (Some(Pending::Head(max)), None));
    }

    #[test]
    fn every_continuation_survives_repeated_inspection() {
        for id in [0, 1, 17, u64::MAX - 1, u64::MAX] {
            for start in [0, 1, 2, usize::MAX - 1] {
                for end in [start, start + 1, usize::MAX] {
                    for next in [None, id.checked_add(1), (id < u64::MAX).then_some(u64::MAX)] {
                        let mut old = Separate::default();
                        let mut new = Shared::default();
                        old.alias(id, 0, start, end, next);
                        new.alias(id, 0, start, end, next);
                        for _ in 0..2 {
                            assert_eq!(old.resume(), new.resume());
                            assert_eq!(new.cut(), Some(id));
                        }
                    }
                }
            }
        }
    }
}
