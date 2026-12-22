//! A batch stores each leading head once. Its associated vertex
//! can be copied into the lane or read from a retained queue slot.
mod window;

use super::super::frontier::Queue;
use crate::limits::component::Attempt;
use crate::{TermId, UNBOUND};
pub(super) use window::Window;

pub(super) struct Cursor<T> {
    vertex: T,
    // Valid storage IDs are nonzero. UNBOUND marks exhaustion.
    pub(super) head: TermId,
}

impl<T> Cursor<T> {
    fn new(vertex: T) -> Self {
        Self {
            vertex,
            head: UNBOUND,
        }
    }
}

pub(super) trait Owners {
    type Saved;

    fn gather(
        &mut self,
        queue: &mut Queue<'_>,
        meter: &mut Attempt<'_>,
        cursors: &mut Vec<Cursor<Self::Saved>>,
    );

    fn vertex(
        &self,
        queue: &Queue<'_>,
        meter: &mut Attempt<'_>,
        i: usize,
        cursor: &Cursor<Self::Saved>,
    ) -> TermId;
}

pub(super) struct Copied;

impl Owners for Copied {
    type Saved = TermId;

    fn gather(
        &mut self,
        queue: &mut Queue<'_>,
        _: &mut Attempt<'_>,
        cursors: &mut Vec<Cursor<TermId>>,
    ) {
        // Only the initial batch starts empty. The caller terminates
        // as soon as gather fails to find a ready vertex.
        if cursors.is_empty() {
            cursors.push(Cursor::new(queue.anchor()));
        } else {
            cursors.clear();
        }
        while cursors.len() < cursors.capacity() {
            let Some(vertex) = queue.pop() else { break };
            cursors.push(Cursor::new(vertex));
        }
    }

    fn vertex(
        &self,
        _: &Queue<'_>,
        _: &mut Attempt<'_>,
        _: usize,
        cursor: &Cursor<TermId>,
    ) -> TermId {
        cursor.vertex
    }
}

impl Owners for Window {
    type Saved = ();

    fn gather(
        &mut self,
        queue: &mut Queue<'_>,
        meter: &mut Attempt<'_>,
        cursors: &mut Vec<Cursor<()>>,
    ) {
        *self = self.advance(cursors.capacity(), |part| {
            meter.directory();
            queue.resident_len(part)
        });
        cursors.clear();
        cursors.resize_with(self.len(), || Cursor::new(()));
    }

    fn vertex(
        &self,
        queue: &Queue<'_>,
        meter: &mut Attempt<'_>,
        i: usize,
        _: &Cursor<()>,
    ) -> TermId {
        if let Some((part, offset)) = self.position(i) {
            meter.replay();
            queue.resident(part, offset)
        } else {
            queue.anchor()
        }
    }
}
