//! Dense ordinals in first-use order. Keep the hash slots separate
//! from the keys. A full visit then only touches occupied entries.
use super::Table;

const EMPTY: u32 = u32::MAX;

pub(super) struct Book {
    slots: Table<u32>,
    keys: Table<u32>,
}

impl Book {
    fn room(n: usize) -> usize {
        if n == 0 {
            0
        } else {
            (2 * n).next_power_of_two()
        }
    }
    pub fn bound(n: usize) -> usize {
        4 * (Self::room(n) + n)
    }
    pub fn new(n: usize) -> Self {
        Self {
            slots: Table::filled(Self::room(n), EMPTY),
            keys: Table::allocate(n),
        }
    }
    fn position(&self, key: u32) -> Result<usize, usize> {
        let n = self.slots.len();
        let mut i = ((key as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15) >> (64 - n.trailing_zeros()))
            as usize;
        loop {
            let id = self.slots.get(i);
            if id == EMPTY {
                return Err(i);
            }
            if self.keys.get(id as usize) == key {
                return Ok(id as usize);
            }
            i = (i + 1) & (n - 1);
        }
    }
    pub fn find(&self, key: usize) -> Option<usize> {
        self.position(key as u32).ok()
    }
    pub fn intern(&mut self, key: u32) -> usize {
        match self.position(key) {
            Ok(id) => id,
            Err(slot) => {
                let id = self.keys.push(key);
                self.slots.set(slot, id as u32);
                id
            }
        }
    }
    pub fn key(&self, id: usize) -> usize {
        self.keys.get(id) as usize
    }
    pub fn len(&self) -> usize {
        self.keys.len()
    }
    pub fn bytes(&self) -> usize {
        self.slots.bytes() + self.keys.bytes()
    }
    pub fn traffic(&self) -> u128 {
        self.slots.traffic() + self.keys.traffic()
    }
}

#[test]
fn collisions_follow_the_same_probe_chain_without_sentinel_aliases() {
    let mut book = Book::new(64);
    let keys = (0..)
        .filter(|&i| (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 57 == 127)
        .take(63);
    for (id, v) in keys.enumerate() {
        assert_eq!(book.intern(v), id);
        assert_eq!(book.find(v as usize), Some(id));
        assert_eq!(book.intern(v), id);
    }
    assert_eq!(book.find(u32::MAX as usize - 1), None);
    assert_eq!(book.intern(u32::MAX - 1), 63);
    assert_eq!(book.len(), 64);
    assert_eq!(book.find(0), None);
    assert_eq!(book.bytes(), Book::bound(64));
}
