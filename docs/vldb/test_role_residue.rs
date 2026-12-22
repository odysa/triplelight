//! Verify residual extraction separately from the raw cursor instrumentation.
include!("role_bytes.rs");
include!("role_residue.rs");

fn check(ids: &[u64], x: u64) {
    let keys: Vec<_> = (0..ids.len()).collect();
    let table = LaneCodes::build(&keys, ids);
    let bits = residue(&keys, ids, table);
    assert_eq!(bits >> 54, 0);
    assert_eq!((bits >> 48) as u32, table.shift);
    let q = table.code(x);
    let (lt, le) = table.bounds(x);
    let lo = lt as usize;
    let hi = (le as usize).min(ids.len());
    for (j, &id) in ids.iter().enumerate() {
        assert_eq!((lo..hi).contains(&j), table.code(id) == q);
        if table.code(id) != q {
            continue;
        }
        assert!((2..=3).contains(&table.location(x)));
        let verdict = refined(x, id, j, table, bits);
        let good = Trial {
            active: 1 << j,
            keys: &keys,
            ids,
            id: x,
            expected: (x == id).then_some(j),
            cut: ids.partition_point(|&v| v <= x),
        }
        .measure(table);
        assert_eq!(good % 8, 3 + usize::from(x == id));
        assert_eq!(verdict == 2, x == id && table.shift <= 3);
        if verdict == 3 {
            assert!(table.shift > 3);
            assert_eq!(
                fine(x, table.offset, table.shift),
                fine(id, table.offset, table.shift)
            );
        }
    }
}

#[test]
fn all_shifts() {
    for shift in 0..=58 {
        let hi = if shift == 0 {
            125
        } else {
            126u64 << (shift - 1)
        };
        for top in [hi, hi + 1, u64::MAX] {
            let lo = top - hi;
            let ids = [lo, lo + 1, lo + 2, top - 1, top];
            for id in ids.into_iter().chain([
                0,
                1,
                lo.saturating_sub(1),
                lo + 10,
                top.saturating_add(1),
                u64::MAX,
            ]) {
                check(&ids, id);
            }
        }
    }
}

#[test]
fn saturation_and_last_slot() {
    let clustered: Vec<u64> = (0..15).map(|i| i << 42).chain([u64::MAX]).collect();
    let dense: Vec<u64> = (0..16).map(|i| i * 29).collect();
    for keys in [&clustered, &dense] {
        for &id in keys {
            for change in 0..64 {
                check(keys, id ^ (1 << change));
            }
            check(keys, id);
        }
    }
}

#[repr(C)]
struct Split {
    lanes: [u8; 16],
    origin: u64,
    high: u32,
    low: u32,
}

fn split(ids: &[u64], x: u64) {
    use std::cmp::Ordering;

    let keys: Vec<_> = (0..ids.len()).collect();
    let table = LaneCodes::build(&keys, ids);
    let bits = residue(&keys, ids, table);
    let desc = Split {
        lanes: table.lanes.to_le_bytes(),
        origin: table.offset,
        high: (bits >> 32) as u32,
        low: bits as u32,
    };
    let shift = desc.high >> 16;
    assert_eq!(shift, table.shift);
    let q = (x.saturating_sub(desc.origin) >> shift).min(127) as u8;
    for (i, &k) in ids.iter().enumerate() {
        let mark = desc.lanes[i];
        if mark != q {
            assert_eq!(q.cmp(&mark), x.cmp(&k));
            continue;
        }
        // Outside saturating ranges the residual can decode even the split
        // rank 10, whose three bits straddle the metadata word boundary.
        assert!(x >= desc.origin && q < 127);
        let pair = u64::from(desc.high) << 32 | u64::from(desc.low);
        let r = (pair >> (i * 3)) & 7;
        let mut verdict = fine(x, desc.origin, shift).cmp(&r);
        if verdict == Ordering::Equal && shift > 3 {
            verdict = x.cmp(&k);
        }
        assert_eq!(verdict, x.cmp(&k));
    }
}

#[test]
fn near_zero() {
    assert_eq!(std::mem::size_of::<Split>(), 32);
    assert_eq!(std::mem::align_of::<Split>(), 8);
    assert_eq!(std::mem::offset_of!(Split, high), 24);
    assert_eq!(std::mem::offset_of!(Split, low), 28);
    split(&[0], 0);
    for smallest in 0..=9 {
        for span in [1, 125, 126, 251, 252, 504, 1008] {
            let mut ids: Vec<_> = (0..15).map(|i| smallest + (span * i) / 15).collect();
            ids.push(smallest + span);
            ids.dedup();
            for x in (0..=smallest + span + 2).chain([u64::MAX]) {
                split(&ids, x);
            }
        }
    }
}
