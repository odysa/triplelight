//! Stable low-coordinate grouping on one packed scratch word per
//! buffered point. The high 18 bits carry the remaining tile pair.
use super::word::{low, SHIFT, WIDTH};
use crate::contract::Work;

fn digit(source: &[u64], target: &mut [u64], shift: usize, bits: usize, work: &mut Work) {
    let mut starts = [0usize; 1024];
    let mask = (1 << bits) - 1;
    let key = |x: u64| (x >> shift) as usize & mask;
    for &row in source {
        starts[key(row)] += 1;
    }
    let mut next = 0;
    for address in &mut starts[..=mask] {
        let old = *address;
        *address = next;
        next += old;
    }
    for &row in source {
        let head = &mut starts[key(row)];
        target[*head] = row;
        *head += 1;
    }
    work.sorted += source.len() as u64;
    work.buffered += source.len() as u64;
}

#[derive(Default)]
pub(super) struct Group {
    data: Vec<u64>,
    scratch: Vec<u64>,
}
impl Group {
    pub fn len(&self) -> usize {
        self.data.len()
    }
    pub fn append(&mut self, value: u64, w: &mut Work) {
        self.data.push(value);
        w.buffered += 1;
    }
    pub fn arrange(&mut self, start: usize, axis: usize, w: &mut Work) {
        let slice = &mut self.data[start..];
        if slice.len() < 2 || slice.windows(2).all(|x| low(x[0], axis) <= low(x[1], axis)) {
            return;
        }
        if slice.len() <= 20 {
            w.sorted += slice.len() as u64;
            slice.sort_by_key(|&x| low(x, axis));
            return;
        }
        let bits = WIDTH[axis];
        let shift = SHIFT[axis];
        if self.scratch.len() < slice.len() {
            self.scratch.resize(slice.len(), 0);
        }
        let temp = &mut self.scratch[..slice.len()];
        digit(slice, temp, shift, bits.min(10), w);
        if bits > 10 {
            digit(temp, slice, shift + 10, bits - 10, w);
        } else {
            slice.copy_from_slice(temp);
            w.buffered += slice.len() as u64;
        }
    }
    pub fn flush(&mut self, mut consume: impl FnMut(u64) -> bool) -> bool {
        for &value in &self.data {
            if !consume(value) {
                return false;
            }
        }
        self.data.clear();
        true
    }
}
