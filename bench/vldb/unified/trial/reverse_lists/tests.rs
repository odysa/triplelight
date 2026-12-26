use super::posting::{Price, BLOCK};
use super::*;
use crate::contract::ORDERS;

fn exercise<const PACK: bool>(ids: &[u64]) {
    let mut price = Price::default();
    for &s in ids {
        price.append::<PACK>(s);
    }
    let mut list = Posting::<PACK>::new([7, 8], ids.len(), 9, price.bytes::<PACK>());
    for chunk in ids.chunks(BLOCK) {
        list.push_block(chunk);
    }
    assert_eq!(list.bytes(), price.bytes::<PACK>());
    let mut bytes = Vec::new();
    list.write(&mut bytes).unwrap();
    assert_eq!(bytes.len(), list.bytes());
    let mut wire = bytes.as_slice();
    let list = Posting::<PACK>::read(&mut wire).unwrap();
    assert!(wire.is_empty());
    assert!(Posting::<PACK>::read(&mut &bytes[..bytes.len() - 1]).is_err());
    let middle = ids[ids.len() / 2];
    for lo in [
        0,
        1,
        middle.saturating_sub(1),
        middle,
        middle.saturating_add(1),
        u64::MAX,
    ] {
        for hi in [None, Some(0), Some(middle), Some(u64::MAX)] {
            let mut w = Work::default();
            let mut meter = Meter::default();
            let mut got = Vec::new();
            list.visit(lo, hi, &mut w, &mut meter, &mut |[s, p, o]| {
                assert_eq!([p, o], [7, 8]);
                got.push(s);
                true
            });
            let expected: Vec<_> = ids
                .iter()
                .copied()
                .filter(|&s| s >= lo && hi.is_none_or(|end| s < end))
                .collect();
            assert_eq!(got, expected);
            assert_eq!(w.decoded as usize, got.len());
            let mut early = Work::default();
            list.visit(lo, hi, &mut early, &mut Meter::default(), &mut |[s, ..]| {
                assert_eq!(Some(&s), got.first());
                false
            });
            assert_eq!(early.decoded, u64::from(!got.is_empty()));
        }
    }
}

#[test]
fn byte_width_boundaries_full_ids_and_partial_last_blocks() {
    for n in [1, 2, 3, 4, BLOCK - 1, BLOCK, BLOCK + 1, 2 * BLOCK + 2] {
        for extra in [0, 1, 255, 256, 65535, 65536, 1 << 32, u64::MAX - n as u64] {
            let ids: Vec<_> = (0..n as u64)
                .map(|s| if s == 0 { s } else { s + extra })
                .collect();
            exercise::<true>(&ids);
            exercise::<false>(&ids);
        }
    }
    exercise::<true>(&[0, 1, 1 << 63, u64::MAX]);
    exercise::<true>(&[u64::MAX]);
}

fn fixture() -> Vec<Triple> {
    let mut rows = Vec::new();
    for s in 0..8192 {
        // Interleave enough distinct labels that the first 64 hits
        // actually require scattered inversion in the fixed relation.
        let row = if s % 18 == 0 {
            [s, 3, 5]
        } else {
            [s, 1 + s % 2, 99 + (37 * s) % 4096]
        };
        rows.push(row);
        if s % 7 == 0 {
            rows.push(row);
        }
        rows.push([s, 19 + s % 33, 1_000_000 + (17 * s) % 4096]);
        if s % 20 == 0 {
            rows.push([s, 71, 13]);
        }
    }
    rows
}

#[test]
fn caps_include_every_byte_and_unsupported_prefixes_fall_back() {
    let input = fixture();
    let base = Relation::build(&input);
    let mut plain = Vec::new();
    base.write(&mut plain).unwrap();
    let limit = plain.len() / 25;
    let lists = admit::choose::<true>(&base, &input, limit);
    assert_eq!(lists.len(), 2);
    let sizes: Vec<_> = lists.iter().map(Posting::bytes).collect();
    let min = *sizes.iter().min().unwrap() + FRAME;
    assert!(admit::choose::<true>(&base, &input, min - 1).is_empty());
    assert_eq!(admit::choose::<true>(&base, &input, min).len(), 1);
    assert!(admit::choose::<false>(&base, &input, limit).is_empty());
    let accel = Accelerated::<true>::build(&input);
    let mut bytes = Vec::new();
    accel.write(&mut bytes).unwrap();
    assert_eq!(
        bytes.len(),
        plain.len() + FRAME + sizes.iter().sum::<usize>()
    );
    assert!(bytes.len() - plain.len() <= limit);
    let s = accel.size();
    assert_eq!(
        bytes.len() as u64,
        s.framing + s.replicas + s.payload + s.navigation
    );
    let reopened = Accelerated::<true>::open(&bytes).unwrap();
    for (order, prefix) in [
        (ORDERS[5], vec![5, 3]),
        (ORDERS[3], vec![3, 5]),
        (ORDERS[5], vec![13, 71]),
        (ORDERS[3], vec![19, 1_000_000]),
        (ORDERS[0], vec![0]),
        (ORDERS[1], vec![7, 5]),
        (ORDERS[5], vec![5, 3, 22]),
    ] {
        let mut w = Work::default();
        assert_eq!(
            reopened.count(order, &prefix, &mut w),
            base.count(order, &prefix, &mut w)
        );
        for (lo, hi) in [
            (0, None),
            (11, Some(2199)),
            (44, Some(44)),
            (u64::MAX, None),
        ] {
            if prefix.len() == 3 && (lo != 0 || hi.is_some()) {
                continue;
            }
            let mut got = Vec::new();
            let mut want = Vec::new();
            reopened.visit(order, &prefix, lo, hi, &mut w, &mut |r| {
                got.push(r);
                true
            });
            base.visit(order, &prefix, lo, hi, &mut w, &mut |r| {
                want.push(r);
                true
            });
            assert_eq!(got, want);
            assert_eq!(
                reopened.seek(order, &prefix, lo, &mut w),
                base.seek(order, &prefix, lo, &mut w)
            );
        }
    }
    let counters = reopened.trace();
    assert!(counters["reverse"]["hits"].as_u64().unwrap() > 0);
    assert_eq!(reopened.trace()["reverse"]["hits"], 0);
    for pos in [0, 8, 16, bytes.len() / 2, bytes.len() - 1] {
        bytes[pos] ^= 1;
        assert!(Accelerated::<true>::open(&bytes).is_err());
        bytes[pos] ^= 1;
        assert!(Accelerated::<true>::open(&bytes[..pos]).is_err());
    }
    assert!(Accelerated::<false>::open(&bytes).is_err());
    let mut wide = Vec::new();
    Accelerated::<false>::build(&input)
        .write(&mut wide)
        .unwrap();
    assert_eq!(plain, wide);
    assert!(Accelerated::<true>::open(&wide).unwrap().lists.is_empty());
}

#[test]
fn no_heavy_runs_preserves_the_original_image_and_meter() {
    let rows: Vec<_> = (0..4096).map(|s| [s, 0, s / 4]).collect();
    let accel = Accelerated::<true>::build(&rows);
    let mut bytes = Vec::new();
    accel.write(&mut bytes).unwrap();
    assert!(accel.lists.is_empty());
    let other = Relation::open(&bytes).unwrap();
    let mut a = Work::default();
    let mut b = Work::default();
    assert_eq!(
        accel.seek(ORDERS[5], &[80, 0], 321, &mut a),
        other.seek(ORDERS[5], &[80, 0], 321, &mut b)
    );
    assert_eq!(a, b);
}
