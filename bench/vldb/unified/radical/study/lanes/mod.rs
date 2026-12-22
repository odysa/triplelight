//! Fixed-width experiment on the slot permutation alone. Keep the
//! mapping from external RDF terms to slots constant throughout.
mod budget;
mod chains;
mod frontier;
mod index;
mod prices;
#[cfg(test)]
mod tests;
mod wire;

pub(crate) use budget::{Plan, Search};
pub(crate) use index::Image;
use std::io;

const STRIDE: usize = 16;
pub(crate) const LIMIT: usize = 4096;
const fn marks(n: usize) -> usize {
    if n > STRIDE {
        n.div_ceil(STRIDE)
    } else {
        0
    }
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Ord, PartialOrd)]
enum Policy {
    Posting,
    Subject,
    Mixed,
    Dual,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Ord, PartialOrd)]
struct Shape {
    n: usize,
    width: usize,
    policy: Policy,
    r: usize,
    m: usize,
}

impl Shape {
    fn marker_words(self) -> usize {
        if self.m == 0 {
            0
        } else {
            self.r.div_ceil(64)
        }
    }
    fn variable_words(self) -> usize {
        if self.width != 0 {
            0
        } else {
            self.n.div_ceil(64)
        }
    }
    fn tag_words(self) -> usize {
        if self.policy == Policy::Mixed {
            self.r.div_ceil(64)
        } else {
            0
        }
    }
    fn selects(self) -> usize {
        if self.width == 0 {
            self.r
        } else {
            0
        }
    }
    fn copies(self) -> usize {
        if self.policy == Policy::Dual {
            self.r
        } else {
            0
        }
    }
    fn bytes(self) -> usize {
        4 * (self.r + self.m + self.selects() + self.copies())
            + 12 * (self.marker_words() + self.variable_words())
            + 8 * self.tag_words()
    }
}
