use crate::{
    buckets,
    index::{self, Access, Raw},
    plan, walk,
};

fn cycle(data: &mut [usize], keys: &[usize]) {
    for j in 0..keys.len() {
        data[keys[j]] = keys[(j + 1) % keys.len()];
    }
}
fn checked(raw: &Raw<'_>, code: &[u64], all: bool) {
    let n = raw.len();
    let truth = raw.inverse();
    let a = Access::open(n, code);
    let c = plan::recheck(raw, code, &a, 4088, 19);
    assert_eq!(walk::cross(raw, &a, &truth).0, c.groups);
    let (map, touched, h) = walk::reconstruct(raw, &a, false);
    assert_eq!(map, truth);
    assert_eq!(touched, c.groups);
    assert!(h <= n);
    if all {
        let mut total = 0;
        let mut fewer = 0;
        for (i, &ans) in truth.iter().enumerate() {
            let (p, reads) = walk::invert(raw, &a, i, true, |_, _| {});
            let (v, probes) = walk::invert(raw, &a, i, false, |_, _| {});
            assert_eq!(p, ans);
            assert_eq!(v, ans);
            assert!(reads <= 14 && probes <= 13);
            total += reads as u64;
            fewer += probes as u64;
        }
        assert_eq!(total, c.fields);
        assert_eq!(fewer, c.trusted);
    }
}
fn rounds(vals: &[usize], all: bool) {
    let p = index::pack(vals.len(), 19, vals);
    let raw = Raw::new(&p, 19, vals.len());
    for adaptive in [false, true] {
        let code = plan::build(&raw, adaptive);
        assert!(code.len() <= index::limit(vals.len()));
        checked(&raw, &code, all);
    }
}
fn enumerate(vals: &mut [usize], keys: &[usize], at: usize) {
    if at == keys.len() {
        let packed = index::pack(vals.len(), 9, vals);
        let raw = Raw::new(&packed, 9, vals.len());
        for t in 1..=6 {
            let code = plan::assemble(&raw, t, &[], |_| {});
            checked(&raw, &code, true);
        }
    } else {
        for i in at..keys.len() {
            vals.swap(keys[i], keys[at]);
            enumerate(vals, keys, at + 1);
            vals.swap(keys[i], keys[at]);
        }
    }
}

#[test]
fn every_small_permutation() {
    enumerate(&mut (0..23).collect::<Vec<_>>(), &[0, 1, 9, 15, 16, 22], 0);
}

#[test]
fn gaps_and_ties() {
    for n in [
        1, 2, 13, 14, 15, 16, 28, 29, 45, 249, 256, 511, 512, 513, 1039, 8192,
    ] {
        let mut vals: Vec<_> = (0..n).collect();
        rounds(&vals, true);
        vals.rotate_left(1);
        rounds(&vals, true);
        vals.reverse();
        let mut state = 17u32;
        for i in 1..n {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            vals.swap(i, state as usize % (i + 1));
        }
        rounds(&vals, true);
    }
}

#[test]
fn many_cycles() {
    let mut vals: Vec<_> = (0..(1usize << 18)).collect();
    for piece in vals.chunks_mut(15) {
        piece.rotate_left(1);
    }
    rounds(&vals, false);
}

#[test]
fn successor_across_empty_summary() {
    let mut vals: Vec<_> = (0..42000).collect();
    for i in [0, 41002] {
        vals[i..i + 15].rotate_left(1);
    }
    rounds(&vals, true);
}

#[test]
fn augmenting_walk() {
    let a: Vec<_> = (0..8).chain(30..37).collect();
    let b: Vec<_> = (15..22).chain(37..45).collect();
    let c: Vec<_> = (8..15).chain(22..30).collect();
    let mut vals: Vec<_> = (0..45).collect();
    let sets: Vec<buckets::Choices> = [&a, &b, &c]
        .iter()
        .map(|x| x.as_slice().try_into().unwrap())
        .collect();
    let picks = buckets::assign(&sets, 45);
    assert_eq!(picks.iter().map(|x| x / 15).sum::<usize>(), 3);
    for path in [a, b, c] {
        cycle(&mut vals, &path);
    }
    rounds(&vals, true);
}

#[test]
#[should_panic]
fn reject_bad_slot() {
    let vals = [0, 1, 1];
    let src = index::pack(vals.len(), 9, &vals);
    Raw::new(&src, 9, vals.len()).inverse();
}

#[test]
#[should_panic]
fn reject_bad_sidecar() {
    let mut vals: Vec<_> = (0..512).collect();
    vals.rotate_left(1);
    let src = index::pack(vals.len(), 9, &vals);
    let raw = Raw::new(&src, 9, vals.len());
    let mut code = plan::build(&raw, false);
    *code.last_mut().unwrap() ^= 1;
    checked(&raw, &code, false);
}
