//! One overlap can fund only the first endpoint to activate.
//!
//! The two clocks charge different private work. They agree on when a
//! shared reserve interval can be claimed. This module owns that decision
//! and stages any change to a parent outside the selected pair.
use super::basis::{Checked, Error, NONE, Phase, Role};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(C)]
pub(super) struct Overlap {
    parent: u32,
    outgoing: u32,
    // Available incoming weight until activation, awarded total afterwards.
    amount: u32,
}

impl Default for Overlap {
    fn default() -> Self {
        Self {
            parent: NONE,
            outgoing: 0,
            amount: 0,
        }
    }
}

pub(super) trait Endpoint: Copy {
    fn position(&self) -> (u32, Role, Phase);
    fn account(&mut self) -> &mut Overlap;
}

impl Overlap {
    pub(super) fn amount(self) -> u32 {
        self.amount
    }

    #[cfg(test)]
    pub(super) fn outgoing(self) -> u32 {
        self.outgoing
    }

    /// Both sides just paid from the reserve. At least one drained.
    /// The first drained position is the child, forward on exact ties.
    pub(super) fn link<C: Endpoint>(pair: &mut [C; 2], dt: u32, ticks: u32) -> Checked<()> {
        let child = usize::from(pair[0].position().2 == Phase::Reserve);
        let parent = 1 - child;
        let (id, role, phase) = pair[child].position();
        let (to, owner, _) = pair[parent].position();
        if dt == 0
            || phase != Phase::Private
            || id == to
            || owner == role
            || pair[child].account().parent != NONE
        {
            return Err(Error::Invariant);
        }
        let incoming = pair[parent]
            .account()
            .amount
            .checked_add(dt)
            .ok_or(Error::Overflow)?;
        if incoming > ticks {
            return Err(Error::Invariant);
        }
        let edge = pair[child].account();
        edge.parent = to;
        edge.outgoing = dt;
        pair[parent].account().amount = incoming;
        Ok(())
    }

    /// The caller publishes activation in role order before any delivery.
    /// A simultaneous local parent must see the debit immediately. An
    /// external parent cannot activate during this bid. Return its staged
    /// state so that an arithmetic refusal can still abort the operation.
    pub(super) fn claim<C: Endpoint>(
        pair: &mut [C; 2],
        side: usize,
        ticks: u32,
        lookup: impl FnOnce(u32) -> Checked<C>,
    ) -> Checked<(bool, Option<C>)> {
        let (_, role, phase) = pair[side].position();
        let edge = *pair[side].account();
        if phase != Phase::Private || edge.amount > ticks {
            return Err(Error::Invariant);
        }
        if edge.parent == NONE {
            return Ok((false, None));
        }
        let local = pair[1 - side].position().0 == edge.parent;
        let mut parent = if local {
            pair[1 - side]
        } else {
            lookup(edge.parent)?
        };
        let (id, owner, status) = parent.position();
        if id != edge.parent || role == owner {
            return Err(Error::Invariant);
        }
        if status == Phase::Active {
            return Ok((false, None));
        }
        let awarded = edge
            .amount
            .checked_add(edge.outgoing)
            .ok_or(Error::Overflow)?;
        if awarded > ticks {
            return Err(Error::Invariant);
        }
        let account = parent.account();
        account.amount = account
            .amount
            .checked_sub(edge.outgoing)
            .ok_or(Error::Invariant)?;
        pair[side].account().amount = awarded;
        if local {
            pair[1 - side] = parent;
            Ok((true, None))
        } else {
            Ok((true, Some(parent)))
        }
    }
}
