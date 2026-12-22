//! Keep a traversal inline, or let its terminal certificate outlive it.
//! The slot policy is fixed once per request. A dormant inline frontier
//! has neither a tag nor an extra allocation.
pub(in super::super) trait Lifetime: Default {
    type Slot<T>;
    const DETACH: bool;
    fn start<T>(value: T) -> Self::Slot<T>;
    fn read<T>(slot: &Self::Slot<T>) -> Option<&T>;
    fn live<T>(slot: &mut Self::Slot<T>) -> &mut T;
    fn close<T>(slot: &mut Self::Slot<T>);
}

#[derive(Default)]
pub(in super::super) struct Inline;

impl Lifetime for Inline {
    type Slot<T> = T;
    const DETACH: bool = false;

    fn start<T>(value: T) -> T {
        value
    }
    fn read<T>(slot: &T) -> Option<&T> {
        Some(slot)
    }
    fn live<T>(slot: &mut T) -> &mut T {
        slot
    }
    fn close<T>(_: &mut T) {
        unreachable!("an inline frontier stays resident")
    }
}

#[derive(Default)]
pub(in super::super) struct Detachable;

impl Lifetime for Detachable {
    type Slot<T> = Option<Box<T>>;
    const DETACH: bool = true;

    fn start<T>(value: T) -> Self::Slot<T> {
        Some(Box::new(value))
    }
    fn read<T>(slot: &Self::Slot<T>) -> Option<&T> {
        slot.as_deref()
    }
    fn live<T>(slot: &mut Self::Slot<T>) -> &mut T {
        slot.as_deref_mut().expect("sealed cursors cannot advance")
    }
    fn close<T>(slot: &mut Self::Slot<T>) {
        *slot = None;
    }
}
