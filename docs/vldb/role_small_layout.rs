//! Independent layout probe. This is not a cursor implementation.
use std::mem::{align_of, size_of};

pub struct Window {
    pub resume: bool,
    pub next: u8,
}

pub struct Register<T> {
    pub prior: T,
    pub recent: T,
    pub last: u64,
    pub window: Option<Window>,
}

fn layout<T>() -> (usize, usize) {
    (size_of::<Register<T>>(), align_of::<Register<T>>())
}

fn main() {
    let layouts = [
        layout::<u16>(),
        layout::<u32>(),
        layout::<u64>(),
        layout::<u128>(),
    ];
    println!("{layouts:?}");
    assert_eq!(size_of::<Option<Window>>(), 2);
    assert_eq!(layouts, [(16, 8), (24, 8), (32, 8), (48, 16)]);
}
