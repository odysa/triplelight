//! A retired column has already paid every reachable unvisited demand.
//! The variants separate endpoint filtering from each release certificate.

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Support {
    #[default]
    All,
    Pending,
    Last,
    Exhaust,
    Saturate,
    Either,
}

impl Support {
    pub(super) fn trims(self) -> bool {
        self != Self::All
    }

    pub(super) fn release(self, remaining: usize, hits: usize, exhausted: bool) -> bool {
        if matches!(self, Self::All | Self::Pending) {
            return false;
        }
        debug_assert!(hits <= remaining);
        remaining == 0
            || (exhausted && matches!(self, Self::Exhaust | Self::Either))
            || (hits == remaining && matches!(self, Self::Saturate | Self::Either))
    }
}
