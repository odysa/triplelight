//! Each observed contact is an implication from the smaller demand
//! back to the current one. Mutual implication preserves the sign, even
//! after a different demand has consumed more graph events. Record only
//! demands that have actually belonged to a nontrivial component.
use super::{Frame, Meter, Proof, Space, Table, Verdict};
use super::super::Record;
use super::super::super::protocol::Cycle;

struct Node {
    demand: u32,
    parent: u32,
    next: u32,
    size: u32,
}

impl Record for Node {
    type Key = u32;
    fn key(&self) -> u32 { self.demand }
}

/// A bounded union-by-size forest locates a class in logarithmic time.
/// Circular links enumerate exactly the class being discharged. No
/// traversal of an unrelated class is necessary, even for a singleton.
pub(super) struct Classes {
    rule: Option<Cycle>,
    nodes: Table<Node>,
}

impl Classes {
    pub(super) fn new(rule: Option<Cycle>) -> Self {
        Self { rule, nodes: Table::new() }
    }

    fn root(&mut self, demand: u32, space: &mut Space<'_>) -> Option<u32> {
        let index = self.nodes.len() as u32;
        let (mut i, _) = self.nodes.intern(Node { demand, parent: index, next: index, size: 1 }, space)?;
        while self.nodes.get(i).parent != i {
            i = self.nodes.get(i).parent;
        }
        Some(i)
    }

    fn join(&mut self, mut a: u32, mut b: u32) -> u32 {
        if a == b { return a }
        if self.nodes.get(a).size < self.nodes.get(b).size {
            std::mem::swap(&mut a, &mut b);
        }
        let next = self.nodes.get(a).next;
        self.nodes.edit(a).next = self.nodes.get(b).next;
        self.nodes.edit(b).next = next;
        self.nodes.edit(b).parent = a;
        self.nodes.edit(a).size += self.nodes.get(b).size;
        a
    }

    pub(super) fn commit(&self, id: u32, proof: Proof, table: &mut Table<Verdict>, meter: &mut Meter,
        space: &mut Space<'_>) -> Option<()> {
        meter.decide(table.demand(id), proof, space)?;
        table.commit(id, proof.yes());
        let Some(head) = self.nodes.find(id) else { return Some(()) };
        let mut i = self.nodes.get(head).next;
        while i != head {
            space.check();
            let node = self.nodes.get(i);
            meter.decide(table.demand(node.demand), Proof::Equivalent(proof.yes()), space)?;
            table.commit(node.demand, proof.yes());
            i = node.next;
        }
        Some(())
    }

    /// A sink contains all pending dependencies of every member.
    /// If every member independently has a complete conditional cut,
    /// a shortest positive path in the sink would imply a strictly
    /// shorter positive path in the same sink. Class equivalence alone
    /// is never a substitute for a missing cut in this argument.
    pub(super) fn close(&mut self, frames: &[Frame], table: &mut Table<Verdict>, meter: &mut Meter,
        space: &mut Space<'_>) -> Option<bool> {
        let Some(rule) = self.rule else { return Some(false) };
        if frames.len() < 2 { return Some(false) }
        let mut closed = rule != Cycle::Transfer;
        for frame in frames {
            space.check();
            closed &= frame.covered;
        }
        if closed {
            meter.descent();
            for frame in frames {
                space.check();
                if table.answer(frame.ordinal).is_none() {
                    self.commit(frame.ordinal, Proof::Descent, table, meter, space)?;
                }
            }
            return Some(true)
        }
        if rule != Cycle::Descent {
            let mut class = self.root(frames[0].ordinal, space)?;
            for frame in &frames[1..] {
                space.check();
                let other = self.root(frame.ordinal, space)?;
                if class != other {
                    class = self.join(class, other);
                    meter.union();
                }
            }
        }
        Some(false)
    }
}

/// Only a full round is guaranteed to charge a distinct token of
/// every chronological plan. Spend a representative pair out of
/// unused width in *earlier* full rounds. D F >= E by induction,
/// where D is the largest full round seen, F their count, and E
/// the total number of deliveries. The streak guard bounds latency
/// until the next full visit even when the accumulated slack is large.
pub(super) struct Cadence {
    rule: Option<Cycle>,
    full: u64,
    width: u64,
    events: u128,
    streak: u32,
}

impl Cadence {
    pub(super) fn new(rule: Option<Cycle>) -> Self {
        Self { rule, full: 0, width: 0, events: 0, streak: 0 }
    }

    pub(super) fn representative(&self, members: usize) -> bool {
        members > 1 && match self.rule {
            Some(Cycle::Anchor) => true,
            Some(Cycle::Reserve) => self.streak < 3 &&
                self.events + 2 <= u128::from(self.width) * u128::from(self.full),
            _ => false,
        }
    }

    pub(super) fn record(&mut self, anchor: bool, roles: u64, meter: &mut Meter) {
        if !matches!(self.rule, Some(Cycle::Reserve | Cycle::Anchor)) { return }
        self.events += u128::from(roles);
        if anchor {
            self.streak = self.streak.saturating_add(1);
            meter.anchor(self.streak);
        } else {
            self.full += 1;
            self.width = self.width.max(roles);
            self.streak = 0;
        }
        if self.rule == Some(Cycle::Reserve) {
            debug_assert!(self.events <= u128::from(self.width) * u128::from(self.full));
        }
    }
}
