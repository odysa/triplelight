//! Check the append-only capacity hypothesis on this compiler and platform.
//! Each queried table starts empty. No shrink, deletion or reserve in this pass.
use std::{
    collections::{HashMap, HashSet},
    mem::size_of,
};

fn rounded(n: usize) -> usize {
    if n <= 3 {
        3 * usize::from(n > 0)
    } else {
        let mut cap = 7;
        while cap < n {
            cap *= 2;
        }
        cap
    }
}

fn main() {
    assert_eq!(size_of::<Option<u64>>(), 16);
    assert_eq!(size_of::<(u64, (u64, u64))>(), 24);
    let mut set = HashSet::new();
    let mut classes = HashSet::new();
    let mut positive = HashMap::new();
    for n in 0..=8192 {
        let want = rounded(n);
        assert_eq!(classes.capacity(), want);
        assert_eq!(set.capacity(), want);
        assert_eq!(positive.capacity(), want);
        let id = n as u64;
        classes.insert(Some(id));
        set.insert(id);
        positive.insert(id, (id, id));
    }

    // No output-dependent inputs or claims about a public library contract.
    let mut checks = 0;
    for n in 0..=2048 {
        for c in 0..=n {
            let split = 8 * rounded(c) + 24 * rounded(n - c);
            let single = 24 * rounded(n);
            assert!(3 * split <= 4 * single);
            assert!(n < 4 || 6 * split <= 7 * single);
            checks += 1;
        }
    }
    assert_eq!(3 * (8 * rounded(1) + 24 * rounded(1)), 4 * 24 * rounded(2));
    assert_eq!(6 * (8 * rounded(4) + 24 * rounded(8)), 7 * 24 * rounded(12));
    println!(
        "{} append-only observations, {checks} ordered splits",
        3 * 8193
    );
}
