//! A successful point read replaces an ordered seek and its degree.
//! A miss still performs the original seek. The two walks therefore
//! ask about exactly the same roots, including the final candidate.
use super::{Mode, Work};

pub(super) enum Lookahead {
    Ordered,
    // A complete mandatory join can spend one miss per prior alignment.
    AfterMatch,
    // With a singleton base, a skip, a shared seek, a known unary
    // weight or an earlier saved seek can pay for a failed point read.
    Limited(u128),
}

impl Lookahead {
    pub(super) fn new(mode: Mode, joined: bool) -> Self {
        if !matches!(mode, Mode::Follow) {
            Self::Ordered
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
    ) -> Option<u64> {
        let allowed = match *self {
            Self::Ordered => false,
            Self::AfterMatch => matched,
            Self::Limited(n) => n > 0,
        };
        if !allowed {
            return None;
        }
        let degree = read(work);
        work.point_reads += 1;
        if degree == 0 {
            if let Self::Limited(n) = self {
                *n -= 1;
            }
            return None;
        }
        if let Self::Limited(n) = self {
            *n += 1;
        }
        work.point_hits += 1;
        Some(degree)
    }
}
