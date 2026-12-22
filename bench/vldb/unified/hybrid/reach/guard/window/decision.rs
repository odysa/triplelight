//! The decision tree depends only on physical spans, never on graph IDs.
//! Shape construction and the two encodings are verified independently in
//! docs.vldb.role_safe_table and docs.vldb.role_selective_table.
use super::{Guard, Lookup, Roster};
use std::cmp::Ordering::{Equal, Greater, Less};

static SAFE: &[u8; 88_977] = include_bytes!("safe.bin");
static ALIGNED: &[u8; 63_700] = include_bytes!("aligned.bin");
static DENSE: &[u8; 49_751] = include_bytes!("dense.bin");

fn index(bytes: &[u8], at: usize) -> usize {
    usize::from(u16::from_le_bytes([bytes[at], bytes[at + 1]]))
}

#[derive(Debug, Default, Eq, PartialEq)]
pub(super) struct Visits {
    codes: u64,
    roots: u64,
    nodes: u64,
    directories: u64,
}

pub struct Charges {
    pub size: usize,
    pub codes: u64,
    pub roots: u64,
    pub nodes: u64,
    pub directories: u64,
    pub bytes: u128,
}

impl Visits {
    fn directory(&mut self, width: usize) -> usize {
        self.directories += 1;
        index(ALIGNED, 7142 + 2 * width)
    }

    // Only a zero *root code* means "use Clipped". Child index zero
    // is legal. Empty subproblems terminate on the width instead.
    fn root(&mut self, policy: Guard, n: usize, m: usize) -> Option<usize> {
        if policy == Guard::Safe {
            return Some(index(SAFE, (n - 3) * (n - 2) + 2 * (m - 3)));
        }
        if n < 11 || m < 9 || m == n {
            return None;
        }
        let slot = (n - 10) * (n - 9) / 2 - 1 + (m - 9);
        self.codes += 1;
        if policy == Guard::Aligned {
            let ordinal = ALIGNED[slot].checked_sub(1)?;
            Some(self.directory(m) + usize::from(ordinal))
        } else {
            debug_assert_eq!(policy, Guard::Dense);
            DENSE[slot].checked_sub(1).map(usize::from)
        }
    }

    /// Pivot relative to the current base, left child and right child.
    /// An aligned right child is still local to its new width. Only
    /// resolve it when the branch is followed and is nonempty.
    fn split(&mut self, policy: Guard, node: usize, width: usize) -> (usize, usize, usize) {
        self.nodes += 1;
        match policy {
            Guard::Safe => {
                let at = 16002 + 5 * node;
                (
                    usize::from(SAFE[at]),
                    index(SAFE, at + 1),
                    index(SAFE, at + 3),
                )
            }
            Guard::Aligned => {
                let at = 7400 + 4 * node;
                let low = index(ALIGNED, at);
                (low & 127, index(ALIGNED, at + 2), low >> 7)
            }
            Guard::Dense => {
                self.directories += 1;
                let start = 7139 + 3 * width;
                let bias = usize::from(DENSE[start + 2]);
                let at = 7526 + 3 * (index(DENSE, start) + node);
                let bits = index(DENSE, at) | (usize::from(DENSE[at + 2]) << 16);
                let p = (bits & 63) + bias;
                (
                    if p < width { p } else { p - width },
                    (bits >> 6) & 511,
                    bits >> 15,
                )
            }
            _ => unreachable!(),
        }
    }
}

impl Lookup {
    /// Immutable size and nominal record traffic. A node comparison
    /// is already counted as either an endpoint or an interior test.
    pub fn charges(&self, policy: Guard) -> Option<Charges> {
        let Visits {
            codes,
            roots,
            nodes,
            directories,
        } = self.visits;
        let (r, v, d) = (
            u128::from(roots),
            u128::from(nodes),
            u128::from(directories),
        );
        let (size, cost) = match policy {
            Guard::Safe => (SAFE.len(), 2 * r + 5 * v),
            Guard::Aligned => (ALIGNED.len(), 2 * d + 4 * v),
            Guard::Dense | Guard::DenseHull => (DENSE.len(), 3 * d + 3 * v),
            _ => return None,
        };
        Some(Charges {
            size,
            codes,
            roots,
            nodes,
            directories,
            bytes: u128::from(codes) + cost,
        })
    }

    pub(super) fn scheduled<const PROJECT: bool>(
        &mut self,
        policy: Guard,
        roster: Roster<'_>,
        unseen: u128,
        live: u128,
        id: u64,
    ) -> (Option<usize>, usize) {
        debug_assert!(live.count_ones() >= 3);
        let lo = live.trailing_zeros() as usize;
        let hi = (127 - live.leading_zeros()) as usize;
        let n = hi + 1 - unseen.trailing_zeros() as usize;
        let mut width = hi + 1 - lo;
        let Some(mut node) = self.visits.root(policy, n, width) else {
            return self.search::<PROJECT>(roster, unseen, live, id);
        };
        self.visits.roots += 1;
        let mut base = lo;
        let mut remaining = super::hull::Candidates::new(live, lo, hi + 1);
        let cut = loop {
            if PROJECT {
                if let Some(cut) = remaining.settled() {
                    break cut;
                }
            } else if width == 0 {
                break base;
            }
            debug_assert!(width > 0);
            let (offset, left, right) = self.visits.split(policy, node, width);
            debug_assert!(offset < width);
            let pivot = base + offset;
            let (paid, order) = if PROJECT {
                remaining.compare::<true>(pivot, (lo, hi), self, roster, id)
            } else {
                let boundary = pivot == lo || pivot == hi;
                self.comparisons += u64::from(boundary);
                self.probes += u64::from(!boundary);
                (pivot, id.cmp(&roster.id(pivot)))
            };
            match order {
                Less => {
                    width = offset;
                    node = left;
                }
                Greater => {
                    base = pivot + 1;
                    width -= offset + 1;
                    node = if policy == Guard::Aligned && width != 0 {
                        self.visits.directory(width) + right
                    } else {
                        right
                    };
                }
                Equal => {
                    if paid == lo || paid == hi {
                        self.boundary += 1;
                    } else {
                        self.interior += 1;
                        self.exact += 1;
                    }
                    let found = (live & (1 << paid) != 0).then_some(paid);
                    let cut = if paid == hi { roster.len() } else { paid + 1 };
                    return (found, cut);
                }
            }
        };
        if cut == lo || cut > hi {
            self.exterior += 1;
        } else {
            self.interior += 1;
        }
        (None, if cut > hi { roster.len() } else { cut })
    }
}
