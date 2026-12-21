//! Standalone allocation and membership checks. No query worker or graph reader.
use std::collections::HashSet;
use std::hash::Hash;
use std::mem::size_of;

fn pack(x: u64) -> Option<u32> {
    (x & 0x0fff_ffff_f000_0000 == 0).then_some(((x >> 60) as u32) << 28 | (x as u32 & 0x0fff_ffff))
}

fn unpack(y: u32) -> u64 {
    (u64::from(y >> 28) << 60) | u64::from(y & 0x0fff_ffff)
}

fn capacity(n: usize) -> usize {
    let mut c = 0;
    while c < n {
        c = match c {
            0 => 3,
            3 => 7,
            _ => 2 * c,
        };
    }
    c
}

#[test]
fn fields() {
    for tag in 0..16 {
        for payload in [0, 1, 2, 15, (1 << 20) - 1, (1 << 28) - 1] {
            let x = tag << 60 | payload;
            let v = pack(x).unwrap();
            assert_eq!(unpack(v), x);
            for bit in 28..60 {
                assert_eq!(pack(x | 1 << bit), None);
            }
        }
    }
    assert_eq!(pack(u64::MAX), None);
    assert_eq!(pack(unpack(u32::MAX)), Some(u32::MAX));
}

fn check_curve<T: Copy + Eq + Hash>(id: impl Fn(usize) -> T, width: usize) {
    let mut seen = HashSet::new();
    let mut order = Vec::new();
    let mut copied = 0;
    assert_eq!(size_of::<T>(), width);
    for i in 0..131072 {
        let next = capacity(i + 1);
        if seen.len() == seen.capacity() {
            let batch = HashSet::<T>::with_capacity(i + 1);
            assert_eq!(batch.capacity(), next);
            let mut ordered = Vec::with_capacity(next);
            assert_eq!(ordered.capacity(), next);
            ordered.extend_from_slice(&order);
            assert!(seen.capacity() + order.capacity() + ordered.capacity() <= 2 * next);
            copied += i;
            order = ordered;
        }
        let key = id(i);
        order.push(key);
        assert!(seen.insert(key));
        assert!(seen.contains(&key));
        assert_eq!(order.capacity(), next);
        assert_eq!(seen.capacity(), next);
        assert_eq!(copied, next.saturating_sub(4));
    }
    assert!(order.iter().all(|x| seen.contains(x)));
}

#[test]
fn duplicate_at_capacity() {
    let mut s = HashSet::new();
    s.extend([1u32, 2, 3]);
    assert_eq!(s.capacity(), 3);
    assert!(s.contains(&3));
    assert_eq!(s.capacity(), 3);
    assert!(!s.insert(3));
    assert_eq!(s.len(), 3);
    // Diagnostic only. A library can reserve before ruling out the duplicate.
    println!(
        "slots after duplicate insertion at 3 occupied = {}",
        s.capacity()
    );
}

#[test]
fn allocation_curves() {
    check_curve(|i| i as u32, 4);
    check_curve(|i| i as u64, 8);
    check_curve(|i| [i as u8, (i >> 8) as u8, (i >> 16) as u8], 3);
}

fn image(i: usize, wide_at: usize) -> u64 {
    let id = (i as u64) << 60 | i as u64;
    if i == wide_at {
        id | 1 << 41
    } else {
        id
    }
}

#[test]
fn every_lift() {
    const LAST: usize = 257;
    for wide_at in 0..=LAST {
        let mut short = Vec::<u32>::new();
        let mut index = HashSet::<u32>::new();
        let mut long = Vec::<u64>::new();
        let mut base = HashSet::<u64>::new();
        let mut moved = 0;
        let mut ordinary = Vec::<u64>::new();
        for i in 0..LAST {
            let x = image(i, wide_at);
            let next = capacity(i + 1);
            if i < wide_at {
                let key = pack(x).unwrap();
                if short.capacity() < next {
                    let mut after = Vec::with_capacity(next);
                    after.extend_from_slice(&short);
                    assert!(
                        4 * (index.capacity() + short.capacity() + after.capacity()) <= 8 * next
                    );
                    short = after;
                    moved += i;
                    drop(index);
                    index = HashSet::with_capacity(next);
                    index.extend(short.iter().copied());
                }
                assert!(index.insert(key));
                short.push(key);
                assert_eq!(index.capacity() + short.capacity(), 2 * next);
                assert!(pack(x | 1 << 41).is_none_or(|k| !index.contains(&k)));
            } else {
                if i == wide_at || long.capacity() < next {
                    let mut after = Vec::with_capacity(next);
                    after.extend(short.iter().copied().map(unpack));
                    after.extend_from_slice(&long);
                    let cost = 4 * (short.capacity() + index.capacity())
                        + 8 * (long.capacity() + base.capacity() + after.capacity());
                    assert!(cost <= 16 * next);
                    long = after;
                    moved += i;
                    drop((index, short, base));
                    index = HashSet::new();
                    short = Vec::new();
                    base = HashSet::with_capacity(next);
                    base.extend(long.iter().copied());
                }
                assert!(base.insert(x));
                long.push(x);
                assert_eq!(base.capacity() + long.capacity(), 2 * next);
            }
            ordinary.push(x);
            let extra = if wide_at <= i && capacity(wide_at) == capacity(wide_at + 1) {
                wide_at
            } else {
                0
            };
            assert_eq!(moved, next.saturating_sub(4) + extra);
            let promoted = i >= wide_at;
            for (j, &v) in ordinary.iter().enumerate() {
                if promoted {
                    assert!(base.contains(&v));
                    assert_eq!(long[j], v);
                } else {
                    assert!(index.contains(&pack(v).unwrap()));
                    assert_eq!(unpack(short[j]), v);
                }
            }
        }
    }
}
