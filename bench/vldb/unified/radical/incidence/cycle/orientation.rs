//! Independent reversals inside immutable shortcut gaps. The stored
//! successor on each long cycle always goes through the canonical
//! marks in their canonical order. Only the interior of a gap moves.
//! A cycle with no marks is reversible in its entirety.
#[cfg(feature = "directory")]
mod compact;
mod movement;
#[cfg(feature = "placement")]
pub mod placement;

use super::{bit, rank, Column, Shortcuts, Work, STRIDE};
pub use movement::Transition;

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum Orientation {
    #[default]
    Posting,
    Subject,
    Even,
}

#[derive(Default)]
pub(in super::super) struct State {
    layout: Orientation,
    directions: Vec<u64>,
    #[cfg(feature = "directory")]
    compact: Option<compact::Map>,
}

impl State {
    pub(in super::super) fn layout(&self) -> Orientation {
        self.layout
    }
    fn bytes(&self) -> usize {
        #[cfg(feature = "directory")]
        if let Some(map) = &self.compact {
            return map.bytes();
        }
        self.directions.len() * 8
    }
    #[cfg(feature = "directory")]
    fn compress(&mut self, shape: compact::Shape) -> compact::Construction {
        assert_eq!(self.layout, Orientation::Even);
        let (map, bill) = compact::Map::build(shape, &self.directions);
        self.directions = Vec::new();
        self.compact = Some(map);
        bill
    }
    fn reversed(&self, i: usize, w: &mut Work) -> bool {
        match self.layout {
            Orientation::Posting => false,
            Orientation::Subject => true,
            Orientation::Even => {
                #[cfg(feature = "directory")]
                if let Some(map) = &self.compact {
                    return map.reversed(i, w);
                }
                w.read_bytes += 8;
                self.directions[i / 64] & bit(i) != 0
            }
        }
    }
}

impl Shortcuts {
    /// The incoming gap of a marked target belongs to its previous
    /// mark. Its outgoing gap belongs to the target itself.
    fn mark(&self, i: usize, w: &mut Work) -> Option<u64> {
        if self.previous.len() == 0 {
            return None;
        }
        let word = self.marked.get(i / 64, w);
        (word & bit(i) != 0).then_some(word)
    }
    fn anchor(&self, i: usize, mask: u64, w: &mut Work) -> usize {
        let before = self.prefix.get(i / 64, w);
        self.previous.get(rank(before, mask, i), w) as usize
    }

    /// Logical forward. In a flipped outgoing gap A ... B, a query at
    /// A must find the last interior value. Else the answer is the
    /// physical predecessor, except when it would be A. In that case
    /// the retained terminal B is the logical successor.
    pub(in super::super) fn outgoing(
        &self,
        state: &State,
        col: &Column,
        target: usize,
        w: &mut Work,
    ) -> usize {
        if !state.reversed(target, w) {
            return col.get(target, w) as usize;
        }
        let mut i = target;
        if self.mark(target, w).is_some() {
            for _ in 0..STRIDE {
                let j = col.get(i, w) as usize;
                if self.mark(j, w).is_some() {
                    return if i == target { j } else { i };
                }
                i = j;
            }
        } else {
            let mut terminal = None;
            let mut jumped = false;
            for _ in 0..STRIDE {
                let j = col.get(i, w) as usize;
                if j == target {
                    return terminal.unwrap_or(i);
                }
                if !jumped {
                    if let Some(mark) = self.mark(j, w) {
                        i = self.anchor(j, mark, w);
                        terminal = Some(j);
                        jumped = true;
                        continue;
                    }
                }
                terminal = None;
                i = j;
            }
        }
        unreachable!("validated gap exceeded its stride")
    }

    /// Logical inverse. The first physical interior value after A is
    /// the logical predecessor of B in a flipped gap. At interior
    /// positions, replace a physical edge to B by a jump back to A.
    pub(in super::super) fn incoming(
        &self,
        state: &State,
        col: &Column,
        target: usize,
        w: &mut Work,
    ) -> usize {
        if state.layout == Orientation::Posting {
            return self.within(col, target, 0, w);
        }
        if let Some(mark) = self.mark(target, w) {
            let anchor = self.anchor(target, mark, w);
            let mut i = anchor;
            let reversed = state.reversed(anchor, w);
            for _ in 0..STRIDE {
                let j = col.get(i, w) as usize;
                if j == target {
                    return i;
                }
                if reversed {
                    return j;
                }
                i = j;
            }
        } else if state.reversed(target, w) {
            let j = col.get(target, w) as usize;
            return self.mark(j, w).map_or(j, |mark| self.anchor(j, mark, w));
        } else {
            return self.within(col, target, 0, w);
        }
        unreachable!("validated gap exceeded its stride")
    }
}

#[cfg(test)]
mod tests;
