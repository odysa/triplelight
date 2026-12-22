//! All hot readers rely on the local checks in check.rs.
use super::word::{capacity, field, low, pack, replace, BYTES, KEY, LOW, PAGE, WIDTH};
use crate::contract::Work;

#[derive(Clone, Copy)]
pub(super) struct Window {
    min: [u64; 3],
    max: [u64; 3],
}

impl Window {
    pub const ALL: Self = Self {
        min: [0; 3],
        max: LOW,
    };
    pub fn clipped(start: [u64; 3], stop: [u64; 3]) -> Self {
        Self {
            min: start,
            max: stop,
        }
    }
    pub fn full(self) -> bool {
        self.min == [0; 3] && self.max == LOW
    }
    pub fn fences(self) -> (u64, u64) {
        (pack(self.min), pack(self.max))
    }
    #[inline]
    fn allows(self, row: u64, axis: usize) -> bool {
        let x = low(row, axis);
        self.min[axis] <= x && x <= self.max[axis]
    }
    fn point(self, row: u64) -> bool {
        self.allows(row, 0) && self.allows(row, 1) && self.allows(row, 2)
    }
}

#[inline]
fn get(data: &[u8], i: usize, d: usize, work: &mut Work) -> u64 {
    work.read_bytes += d as u64;
    field(&data[i..], d)
}

/// Return the byte position just beyond a run. None is immediate stop.
/// An unmatched run skips each chunk after its first varying value.
fn expand<F: FnMut(u64, &mut Work) -> bool>(
    data: &[u8],
    mut pos: usize,
    window: Window,
    work: &mut Work,
    mut consumer: Option<&mut F>,
    count: &mut u64,
    skip: bool,
) -> Option<usize> {
    let raw = get(data, pos, 6, work);
    pos += 6;
    let head = raw & KEY;
    let role = (raw >> 46) as usize;
    if !skip && window.point(head) {
        *count += 1;
        if let Some(callback) = consumer.as_mut() {
            if !callback(head, work) {
                return None;
            }
        }
    }
    if role == 0 {
        return Some(pos);
    }
    let d = role - 1;
    let matched = !skip && window.allows(head, (d + 1) % 3) && window.allows(head, (d + 2) % 3);
    let width = BYTES[d];
    let limit = capacity(d);
    loop {
        let value = get(data, pos, width, work);
        let code = (value >> WIDTH[d]) as usize;
        let n = limit.min(code + 1);
        if matched {
            if consumer.is_none() && window.min[d] == 0 && window.max[d] == LOW[d] {
                *count += n as u64;
            } else {
                for i in 0..n {
                    let x = if i == 0 {
                        value & LOW[d]
                    } else {
                        get(data, pos + i * width, width, work)
                    };
                    if window.min[d] <= x && x <= window.max[d] {
                        *count += 1;
                        if let Some(callback) = consumer.as_mut() {
                            if !callback(replace(head, d, x), work) {
                                return None;
                            }
                        }
                    }
                }
            }
        }
        pos += n * width;
        if code < limit {
            return Some(pos);
        }
    }
}

/// Rare cyclic pages reorder run descriptors by the requested tail.
/// The extra pass is unnecessary during counting.
fn scheduled<F: FnMut(u64, &mut Work) -> bool>(
    data: &[u8],
    window: Window,
    tail: usize,
    work: &mut Work,
    emit: &mut F,
    count: &mut u64,
) -> bool {
    let mut by_tail = [(0u32, 0u16); PAGE];
    let (mut n, mut i) = (0, 0);
    while i < data.len() {
        by_tail[n] = (low(get(data, i, 6, work), tail) as u32, i as u16);
        n += 1;
        i = expand::<F>(data, i, window, work, None, count, true).unwrap();
    }
    let active = &mut by_tail[..n];
    work.buffered += n as u64;
    work.sorted += n as u64;
    active.sort_unstable();
    for &(_, i) in active.iter() {
        if expand(data, i as usize, window, work, Some(emit), count, false).is_none() {
            return false;
        }
    }
    true
}

pub(super) fn page<F: FnMut(u64, &mut Work) -> bool>(
    bytes: &[u8],
    window: Window,
    tail: usize,
    work: &mut Work,
    mut emit: Option<&mut F>,
    count: &mut u64,
) -> bool {
    let mode = bytes[0];
    let data = &bytes[1..];
    work.read_bytes += 1;
    if mode == 0 {
        if window.full() && emit.is_none() {
            *count += (data.len() / 6) as u64;
            return true;
        }
        let full = window.full();
        for pos in (0..data.len()).step_by(6) {
            let item = get(data, pos, 6, work);
            if full || window.point(item) {
                *count += 1;
                if let Some(f) = emit.as_mut() {
                    if !f(item, work) {
                        return false;
                    }
                }
            }
        }
        return true;
    }
    if mode == 3 {
        if let Some(f) = emit.as_mut() {
            return scheduled(data, window, tail, work, *f, count);
        }
    }
    let mut i = 0;
    while i < data.len() {
        let Some(next) = expand(data, i, window, work, emit.as_deref_mut(), count, false) else {
            return false;
        };
        i = next;
    }
    true
}
