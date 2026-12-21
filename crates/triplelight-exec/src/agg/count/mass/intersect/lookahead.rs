//! Decide how to read a lagging posting at a known live root.
//! A failed point test can prove absence without positioning
//! when the next live target will come from the mandatory join.
use super::{Mode, Work};

pub(super) enum Read {
    Seek,
    Degree(u64),
    Absent,
}

pub(super) enum Lookahead {
    Ordered,
    // A complete mandatory join can spend one miss per prior alignment.
    AfterMatch,
    Deferred,
    // With a singleton base, a skip, a shared seek, a known unary
    // weight or an earlier saved seek can pay for a failed point read.
    Limited(u128),
}

impl Lookahead {
    pub(super) fn new(mode: Mode, joined: bool) -> Self {
        if !mode.follows() {
            Self::Ordered
        } else if joined && mode.defers() {
            Self::Deferred
        } else if joined {
            Self::AfterMatch
        } else {
            Self::Limited(0)
        }
    }

    pub(super) fn grant(&mut self, amount: u128, work: &mut Work) {
        if let Self::Limited(available) = self {
            *available += amount;
            work.credits += amount;
        }
    }

    pub(super) fn point(
        &mut self,
        matched: bool,
        work: &mut Work,
        read: impl FnOnce(&mut Work) -> u64,
    ) -> Read {
        let allowed = match *self {
            Self::Ordered => false,
            Self::AfterMatch | Self::Deferred => matched,
            Self::Limited(n) => n > 0,
        };
        if !allowed {
            return Read::Seek;
        }
        let degree = read(work);
        work.point_reads += 1;
        if degree == 0 {
            if let Self::Deferred = self {
                work.deferred_misses += 1;
                return Read::Absent;
            }
            if let Self::Limited(n) = self {
                *n -= 1;
            }
            return Read::Seek;
        }
        if let Self::Limited(n) = self {
            *n += 1;
        }
        work.point_hits += 1;
        Read::Degree(degree)
    }
}
