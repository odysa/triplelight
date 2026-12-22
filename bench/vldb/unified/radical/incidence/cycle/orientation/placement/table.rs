//! Count complete element accesses to planner vectors. Clear and
//! initialization charge their writes. Unused reserved slots charge
//! capacity but no logical writes.
use std::cell::Cell;

pub(super) struct Table<T> {
    items: Vec<T>,
    count: Cell<u128>,
}
impl<T: Copy> Table<T> {
    pub fn allocate(cap: usize) -> Self {
        Self {
            items: Vec::with_capacity(cap),
            count: Cell::new(0),
        }
    }
    pub fn filled(n: usize, item: T) -> Self {
        Self {
            items: vec![item; n],
            count: Cell::new(n as u128),
        }
    }
    pub fn push(&mut self, item: T) -> usize {
        let id = self.items.len();
        assert!(id < self.items.capacity());
        self.items.push(item);
        self.count.set(self.count.get() + 1);
        id
    }
    pub fn len(&self) -> usize {
        self.items.len()
    }
    pub fn clear(&mut self) {
        self.items.clear();
    }
    pub fn get(&self, i: usize) -> T {
        self.count.set(self.count.get() + 1);
        self.items[i]
    }
    pub fn set(&mut self, i: usize, item: T) {
        self.count.set(self.count.get() + 1);
        self.items[i] = item;
    }
    pub fn traffic(&self) -> u128 {
        self.count.get() * size_of::<T>() as u128
    }
    pub fn bytes(&self) -> usize {
        self.items.capacity() * size_of::<T>()
    }
    pub fn take(self) -> Vec<T> {
        self.items
    }
}
