use super::posting::{Price, BLOCK, ENTRY};
use super::*;
use crate::contract::ORDERS;

fn encoded<const MODE: u8>(ids: &[u64]) -> Vec<u8> {
    let mut price = Price::default();
    for &s in ids {
        price.append::<MODE>(s);
    }
    let mut list = Posting::<MODE>::new([7, 8], ids.len(), 9, price.bytes::<MODE>());
    for chunk in ids.chunks(BLOCK) {
        list.push_block(chunk);
    }
    assert_eq!(list.bytes(), price.bytes::<MODE>());
    let mut bytes = Vec::new();
    list.write(&mut bytes).unwrap();
    assert_eq!(bytes.len(), list.bytes());
    bytes
}

fn exercise<const MODE: u8>(ids: &[u64]) {
    let bytes = encoded::<MODE>(ids);
    let mut wire = bytes.as_slice();
    let list = Posting::<MODE>::read(&mut wire).unwrap();
    assert!(wire.is_empty());
    assert!(Posting::<MODE>::read(&mut &bytes[..bytes.len() - 1]).is_err());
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
            exercise::<PACKED>(&ids);
            exercise::<NIBBLE>(&ids);
            exercise::<WIDE>(&ids);
            exercise::<STRIDE>(&ids);
        }
    }
    exercise::<PACKED>(&[0, 1, 1 << 63, u64::MAX]);
    exercise::<PACKED>(&[u64::MAX]);
}

#[test]
fn stride_prices_dense_affine_rounded_and_irregular_blocks() {
    let dense: Vec<_> = (0..BLOCK as u64).collect();
    assert_eq!(encoded::<STRIDE>(&dense), encoded::<PACKED>(&dense));
    for shift in [0, 1, 29, 47] {
        for rounded in [false, true] {
            let ids: Vec<_> = (0..BLOCK as u64)
                .map(|i| 7 + ((17 * i + if rounded { i / 3 } else { 0 }) << shift))
                .collect();
            exercise::<STRIDE>(&ids);
            let length = ENTRY + 24 + 1 + if rounded { BLOCK - 2 } else { 0 };
            assert_eq!(encoded::<STRIDE>(&ids).len(), length);
        }
    }
    exercise::<STRIDE>(&[0, 1 << 62, 1 << 63]);
    let extreme = [0, 1, 1 << 63, u64::MAX];
    exercise::<STRIDE>(&extreme);
    assert_eq!(encoded::<STRIDE>(&extreme).len(), ENTRY + 24 + 1 + 2 * 8);
}

#[test]
fn wide_grid_and_spread_share_residual_width_and_charge_every_tag() {
    let n = 17_203u64;
    let k = 4 * BLOCK as u64;
    for shift in [0, 29] {
        let ids: Vec<_> = (0..n)
            .filter(|&i| (i + 1) * k / n != i * k / n)
            .map(|i| (1 << 60) + (i << shift))
            .collect();
        exercise::<STRIDE>(&ids);
        let bytes = encoded::<STRIDE>(&ids);
        assert_eq!(bytes.len(), ENTRY + 4 * (24 + 1 + BLOCK - 2));
        if shift == 29 {
            assert_eq!(
                encoded::<PACKED>(&ids).len(),
                ENTRY + 4 * (24 + 8 * (BLOCK - 2))
            );
        }
        let list = Posting::<STRIDE>::read(&mut bytes.as_slice()).unwrap();
        let mut work = Work::default();
        list.visit(0, None, &mut work, &mut Meter::default(), &mut |_| true);
        assert_eq!(work.read_bytes as usize, 8 + bytes.len() - ENTRY);
        assert_eq!(work.decoded, k);
    }
}

#[test]
fn reject_malformed_stride_bodies_even_without_the_outer_digest() {
    let ids = [3, 7, 12, 16, 21];
    let bytes = encoded::<STRIDE>(&ids);
    let payload = ENTRY + 24;
    assert_eq!(&bytes[payload..], &[64, 0, 1, 1]);
    assert_eq!(&encoded::<PACKED>(&ids)[payload..], &[3, 7, 10]);
    let wide: Vec<_> = [3u64, 7, 10]
        .into_iter()
        .flat_map(u64::to_le_bytes)
        .collect();
    assert_eq!(&encoded::<WIDE>(&ids)[payload..], wide.as_slice());
    for (pos, value) in [
        (16, 0),          // empty entry
        (32, 3),          // short payload
        (56, 1),          // bad first offset
        (payload, 128),   // reserved flag
        (payload, 3),     // shift does not divide span
        (payload, 63),    // impossible spacing
        (payload + 1, 2), // decreasing residuals
        (payload + 3, 3), // above endpoint slack
    ] {
        let mut bad = bytes.clone();
        bad[pos] = value;
        assert!(
            Posting::<STRIDE>::read(&mut bad.as_slice()).is_err(),
            "offset {pos}"
        );
    }
}

#[test]
fn strided_seeks_cross_block_boundaries_and_reject_noncanonical_shifts() {
    // Adjacent blocks deliberately use different scales, including a
    // dense interval with no tag and a partial block ending at u64::MAX.
    let mut ids: Vec<_> = (0..BLOCK as u64).collect();
    ids.extend((0..BLOCK as u64).map(|i| 1_000 + ((i * 17) << 29)));
    ids.extend([u64::MAX - 9, u64::MAX - 8, u64::MAX]);
    exercise::<STRIDE>(&ids);
    let mut wire = encoded::<STRIDE>(&ids);
    let list = Posting::<STRIDE>::read(&mut wire.as_slice()).unwrap();
    for i in [BLOCK - 1, BLOCK, 2 * BLOCK - 1, 2 * BLOCK] {
        for lo in [ids[i] - 1, ids[i], ids[i] + 1] {
            let mut found = None;
            list.visit(
                lo,
                None,
                &mut Work::default(),
                &mut Meter::default(),
                &mut |[s, ..]| {
                    found = Some(s);
                    false
                },
            );
            assert_eq!(found, ids.iter().copied().find(|&s| s >= lo));
        }
    }
    // A fitted even step of 34 at shift 28 is equivalent to 17 at
    // shift 29. The wire format admits only the latter.
    let tag = ENTRY + 3 * 24;
    assert_eq!(wire[tag], 64 + 29);
    wire[tag] -= 1;
    assert!(Posting::<STRIDE>::read(&mut wire.as_slice()).is_err());
}

#[test]
fn one_low_bit_slip_per_block_reaches_the_stride_overhead_bound() {
    // Independent pressure.py model, against the real serialized entry.
    let mut ids: Vec<u64> = (0..1024u64).map(|i| (1 << 60) + (i << 33)).collect();
    assert_eq!(encoded::<STRIDE>(&ids).len(), 140);
    for chunk in ids.chunks_mut(BLOCK) {
        chunk[1] += 1;
    }
    exercise::<STRIDE>(&ids);
    let packed = encoded::<PACKED>(&ids).len();
    let stride = encoded::<STRIDE>(&ids).len();
    assert_eq!((packed, stride), (8264, 8268));
    assert_eq!(packed + FRAME, 207_800 / 25);
    assert_eq!(stride + FRAME, 207_900 / 25);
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
    let lists = admit::choose::<PACKED>(&base, &input, limit);
    assert_eq!(lists.len(), 2);
    let sizes: Vec<_> = lists.iter().map(Posting::bytes).collect();
    let min = *sizes.iter().min().unwrap() + FRAME;
    assert!(admit::choose::<PACKED>(&base, &input, min - 1).is_empty());
    assert_eq!(admit::choose::<PACKED>(&base, &input, min).len(), 1);
    assert!(admit::choose::<WIDE>(&base, &input, limit).is_empty());
    let accel = Accelerated::<PACKED>::build(&input);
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
    let reopened = Accelerated::<PACKED>::open(&bytes).unwrap();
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
        assert!(Accelerated::<PACKED>::open(&bytes).is_err());
        bytes[pos] ^= 1;
        assert!(Accelerated::<PACKED>::open(&bytes[..pos]).is_err());
    }
    assert!(Accelerated::<WIDE>::open(&bytes).is_err());
    let mut wide = Vec::new();
    Accelerated::<WIDE>::build(&input).write(&mut wide).unwrap();
    assert_eq!(plain, wide);
    assert!(Accelerated::<PACKED>::open(&wide).unwrap().lists.is_empty());
}

#[test]
fn strided_directory_is_bounded_checked_and_shared_by_both_orders() {
    let input = fixture();
    let accel = Accelerated::<STRIDE>::build(&input);
    assert_eq!(accel.lists.len(), 2);
    let mut bytes = Vec::new();
    accel.write(&mut bytes).unwrap();
    let mut base = Vec::new();
    accel.base.write(&mut base).unwrap();
    assert_eq!(&bytes[..8], b"TLRVS001");
    assert_eq!(
        bytes.len(),
        base.len() + FRAME + accel.size().replicas as usize
    );
    assert!(bytes.len() - base.len() <= base.len() / 25);
    assert!(Accelerated::<PACKED>::open(&bytes).is_err());
    assert!(Accelerated::<WIDE>::open(&bytes).is_err());
    let reopened = Accelerated::<STRIDE>::open(&bytes).unwrap();
    for (order, prefix) in [(ORDERS[3], [3, 5]), (ORDERS[5], [5, 3])] {
        for lo in [0, 17, 18, 19, 4607, 4608, 4609, u64::MAX] {
            let mut work = Work::default();
            assert_eq!(
                reopened.seek(order, &prefix, lo, &mut work),
                accel.base.seek(order, &prefix, lo, &mut work)
            );
        }
    }
    assert_eq!(reopened.trace()["reverse"]["hits"], 16);
    bytes[16 + ENTRY + 2 * 24] ^= 1;
    assert!(Accelerated::<STRIDE>::open(&bytes).is_err());
}

#[test]
fn no_heavy_runs_preserves_the_original_image_and_meter() {
    let rows: Vec<_> = (0..4096).map(|s| [s, 0, s / 4]).collect();
    let accel = Accelerated::<PACKED>::build(&rows);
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

#[test]
fn reject_nonmonotone_or_out_of_fence_untagged_residuals() {
    let data = ENTRY + 24;
    let mut packed = encoded::<PACKED>(&[0, 1, 2, 4]);
    packed[data..].copy_from_slice(&[1, 0]);
    assert!(Posting::<PACKED>::read(&mut packed.as_slice()).is_err());

    let max = u64::MAX;
    let mut wide = encoded::<WIDE>(&[max - 4, max - 3, max]);
    wide[data..].copy_from_slice(&max.to_le_bytes());
    assert!(Posting::<WIDE>::read(&mut wide.as_slice()).is_err());

    let mut end = encoded::<PACKED>(&[max - 4, max - 3, max]);
    end[data] = 255;
    assert!(Posting::<PACKED>::read(&mut end.as_slice()).is_err());
}

fn subject_list<const MODE: u8>(ids: &[u64]) -> Posting<MODE> {
    let bytes = encoded::<MODE>(ids);
    Posting::read(&mut bytes.as_slice()).unwrap()
}

fn compare_meets<const MODE: u8>(lhs: &[u64], rhs: &[u64]) {
    let left = subject_list::<MODE>(lhs);
    let right = subject_list::<MODE>(rhs);
    let expected: Vec<_> = lhs
        .iter()
        .copied()
        .filter(|id| rhs.binary_search(id).is_ok())
        .collect();
    for (a, b) in [(&left, &right), (&right, &left)] {
        let mut work = Work::default();
        let mut meter = Meter::default();
        assert_eq!(
            a.meet(b, &mut work, &mut meter, None),
            expected.len() as u64
        );
        for limit in [1, 19, 259, usize::MAX] {
            let mut seen = Vec::new();
            let count = a.meet(
                b,
                &mut work,
                &mut meter,
                Some(&mut |id| {
                    seen.push(id);
                    seen.len() < limit
                }),
            );
            assert_eq!(count as usize, seen.len());
            assert_eq!(seen, &expected[..expected.len().min(limit)]);
        }
        assert_eq!((work.decoded, work.buffered, work.sorted), (0, 0, 0));
        assert!(meter.opened_blocks <= meter.block_headers);
        assert!(work.read_bytes >= 24 * meter.block_headers + 8 * meter.fence_probes);
    }
}

#[test]
fn fence_meets_cross_misaligned_blocks_zero_max_and_gaps() {
    let edges = [0, 1, u64::MAX - 1, u64::MAX];
    let mut families: Vec<Vec<u64>> = vec![vec![0], vec![u64::MAX], edges.to_vec()];
    for (n, step) in [(256, 1), (257, 3), (1025, 1), (4_200, 17), (270, 1 << 41)] {
        families.push((0..n).map(|i| i * step).collect());
        families.push((0..n).rev().map(|i| u64::MAX - i * step - i / 7).collect());
    }
    for a in &families {
        for b in &families {
            compare_meets::<PACKED>(a, b);
            compare_meets::<STRIDE>(a, b);
        }
    }
}

#[test]
fn dense_count_and_disjoint_fences_need_no_residual_probes() {
    let dense = subject_list::<PACKED>(&(0..300).collect::<Vec<_>>());
    let gap = subject_list::<PACKED>(&(0..5000).map(|i| i * 3 + 900).collect::<Vec<_>>());
    let mut w = Work::default();
    let mut m = Meter::default();
    assert_eq!(dense.meet(&gap, &mut w, &mut m, None), 0);
    assert_eq!(m.opened_blocks, 0);
    let other = subject_list::<PACKED>(&(7..500).collect::<Vec<_>>());
    assert_eq!(dense.meet(&other, &mut w, &mut m, None), 293);
    assert_eq!(m.residual_probes, 0);
    let mut w = Work::default();
    assert_eq!(gap.meet(&gap, &mut w, &mut m, None), 5000);
    assert_eq!(w.read_bytes, 8);
}

#[test]
fn refinement_preserves_heavy_admissions_and_identical_join_images() {
    let mut input = fixture();
    // Lift the coarse cutoff strictly above a fine run, keeping both
    // of the original fixture runs eligible for coarse admission.
    for s in 8192..26_000 {
        if (s - 8192) % 64 == 0 && s < 8192 + 256 * 64 {
            input.push([s, 77, 54]);
        }
        input.push([s, 88, s * 13 + 900]);
    }
    let coarse = Accelerated::<PACKED>::build(&input);
    let fine = Tiered::<false>::build(&input);
    let mut image = Vec::new();
    fine.write(&mut image).unwrap();
    let direct = Tiered::<true>::open(&image).unwrap();
    let mut wire = Vec::new();
    direct.write(&mut wire).unwrap();
    assert_eq!(wire, image);
    assert!(!coarse.lists.is_empty());
    assert!(fine.lists.len() > coarse.lists.len());
    for list in &coarse.lists {
        assert!(fine
            .lists
            .iter()
            .any(|fine| fine.key() == list.key() && fine.bytes() == list.bytes()));
    }
    let a = (ORDERS[3], [3, 5]);
    for b in [
        (ORDERS[5], [5, 3]),
        (ORDERS[5], [13, 71]),
        (ORDERS[3], [77, 54]),
        (ORDERS[3], [77, 9]),
        (ORDERS[0], [0, 3]),
    ] {
        for (lhs, rhs) in [(a, b), (b, a)] {
            let mut seen = Vec::new();
            let mut expected = Vec::new();
            direct.intersect(lhs, rhs, &mut Work::default(), &mut |id| {
                seen.push(id);
                true
            });
            fine.intersect(lhs, rhs, &mut Work::default(), &mut |id| {
                expected.push(id);
                true
            });
            assert_eq!(seen, expected);
            assert_eq!(
                direct.intersect_count(lhs, rhs, &mut Work::default()),
                expected.len() as u64
            );
        }
    }
    assert!(direct.trace().get("lists").is_some());
    assert!(direct.trace().get("lists").is_none());
}

#[test]
fn one_entry_charges_framing_and_preserves_shared_misses() {
    let input = fixture();
    let base = Relation::build(&input);
    let single = Single::build(&input);
    assert_eq!(single.lists.len(), 1);
    let hot = &single.lists[0];
    assert_eq!(hot.key(), [3, 5]);
    let cost = FRAME + hot.bytes();
    assert_eq!(
        admit::single::<PACKED>(&base, &input, cost)[0].key(),
        hot.key()
    );
    assert!(admit::single::<PACKED>(&base, &input, cost - 1)
        .iter()
        .all(|p| p.key() != hot.key()));
    let mut image = Vec::new();
    single.write(&mut image).unwrap();
    let reopened = Single::open(&image).unwrap();
    let mut raw = Vec::new();
    base.write(&mut raw).unwrap();
    assert_eq!(image.len(), raw.len() + cost);
    for (order, prefix) in [
        (ORDERS[3], [3, 5]),
        (ORDERS[5], [5, 3]),
        (ORDERS[3], [71, 13]),
        (ORDERS[5], [13, 71]),
    ] {
        for (lo, hi) in [(0, None), (120, Some(512)), (u64::MAX, None)] {
            let mut w = Work::default();
            let mut got = Vec::new();
            let mut want = Vec::new();
            reopened.visit(order, &prefix, lo, hi, &mut w, &mut |t| {
                got.push(t);
                true
            });
            base.visit(order, &prefix, lo, hi, &mut w, &mut |t| {
                want.push(t);
                true
            });
            assert_eq!(got, want);
            assert_eq!(
                reopened.seek(order, &prefix, lo, &mut w),
                base.seek(order, &prefix, lo, &mut w)
            );
            assert_eq!(
                reopened.count(order, &prefix, &mut w),
                base.count(order, &prefix, &mut w)
            );
            let stats = reopened.trace();
            assert_eq!(stats["reverse"]["comparisons"], 3);
            assert_eq!(
                stats["reverse"]["hits"],
                if prefix.contains(&3) { 3 } else { 0 }
            );
        }
    }
    image.clear();
    Accelerated::<PACKED>::build(&input)
        .write(&mut image)
        .unwrap();
    assert!(Single::open(&image).is_err());
}

#[test]
fn single_directory_prices_misses_and_exposes_shifted_demand() {
    let input = fixture();
    let base = Relation::build(&input);
    let pair = Accelerated::<PACKED>::build(&input);
    let single = Single::build(&input);
    fn scan(reader: &impl Index, key: &[u64]) -> (Vec<Triple>, u64) {
        let mut w = Work::default();
        let mut rows = Vec::new();
        reader.visit(ORDERS[3], key, 0, None, &mut w, &mut |t| {
            rows.push(t);
            true
        });
        (rows, w.read_bytes)
    }
    for key in [[3, 5], [71, 13]] {
        let (gold, shared) = scan(&base, &key);
        let (all, both) = scan(&pair, &key);
        let (one, solo) = scan(&single, &key);
        assert_eq!(gold, all);
        assert_eq!(gold, one);
        if key == [3, 5] {
            assert_eq!(solo + 16, both);
        } else {
            assert_eq!(solo, shared + 16);
            assert!(solo > both);
        }
        eprintln!(
            "key={key:?} rows={} shared={shared} both={both} solo={solo}",
            gold.len()
        );
    }
}

#[test]
fn shifted_workload_forces_both_postings_or_explicit_budget_failure() {
    let rows = fixture();
    let min = std::num::NonZeroUsize::new(400).unwrap();
    let both = super::certify::<PACKED>(&rows, min, usize::MAX).unwrap();
    assert_eq!(both.lists.len(), 2);
    let need = FRAME + both.lists.iter().map(Posting::bytes).sum::<usize>();
    assert!(super::certify::<PACKED>(&rows, min, need - 1).is_err());
    let mut image = Vec::new();
    super::certify::<PACKED>(&rows, min, need)
        .unwrap()
        .write(&mut image)
        .unwrap();
    let reopened = Accelerated::<PACKED>::open(&image).unwrap();
    for list in &both.lists {
        let [p, o] = list.key();
        for (order, prefix) in [(ORDERS[3], [p, o]), (ORDERS[5], [o, p])] {
            let mut w = Work::default();
            let mut got = Vec::new();
            reopened.visit(order, &prefix, 0, None, &mut w, &mut |row| {
                got.push(row);
                true
            });
            let mut expected: Vec<_> = rows.iter().copied().filter(|r| r[1..] == [p, o]).collect();
            expected.dedup();
            assert_eq!(got, expected);
            assert!(2 * w.read_bytes <= 3 * (list.bytes() - ENTRY + 8) as u64);
        }
    }
}

#[test]
fn nibble_widths_and_nominal_charges_match_scalar_reference() {
    for bits in 1..=64 {
        for len in [3, 4, 5, 63, 64, BLOCK - 1, BLOCK] {
            let slack = 1u64 << (bits - 1);
            let ids: Vec<_> = (0..len as u64)
                .map(|i| i + ((slack as u128 * u128::from(i)) / (len - 1) as u128) as u64)
                .collect();
            exercise::<NIBBLE>(&ids);
            let bytes = encoded::<NIBBLE>(&ids);
            let nibbles = (bits as usize).div_ceil(4);
            assert_eq!(bytes.len(), ENTRY + 24 + ((len - 2) * nibbles).div_ceil(2));
            let mut price = Price::default();
            for &id in &ids {
                price.append::<NIBBLE>(id);
            }
            let list = Posting::<NIBBLE>::read(&mut bytes.as_slice()).unwrap();
            let mut work = Work::default();
            list.visit(0, None, &mut work, &mut Meter::default(), &mut |_| true);
            assert_eq!(
                work.read_bytes as usize,
                8 + bytes.len() - ENTRY + price.repeated::<NIBBLE>()
            );
            if nibbles % 2 == 1 && len % 2 == 1 {
                let mut bad = bytes;
                *bad.last_mut().unwrap() |= 0x10;
                assert!(Posting::<NIBBLE>::read(&mut bad.as_slice()).is_err());
            }
        }
    }
}

#[test]
fn nibble_certificate_covers_both_orders_and_range_prefixes() {
    let rows = fixture();
    let min = std::num::NonZeroUsize::new(400).unwrap();
    let baseline = super::certify::<PACKED>(&rows, min, usize::MAX).unwrap();
    let trial = super::certify::<NIBBLE>(&rows, min, usize::MAX).unwrap();
    let need = FRAME + trial.lists.iter().map(Posting::bytes).sum::<usize>();
    assert_eq!(trial.lists.len(), 2);
    assert!(super::certify::<NIBBLE>(&rows, min, need - 1).is_err());
    let mut bytes = Vec::new();
    super::certify::<NIBBLE>(&rows, min, need)
        .unwrap()
        .write(&mut bytes)
        .unwrap();
    assert!(Accelerated::<PACKED>::open(&bytes).is_err());
    let trial = Accelerated::<NIBBLE>::open(&bytes).unwrap();
    for list in &trial.lists {
        let [p, o] = list.key();
        for (order, prefix) in [(ORDERS[3], [p, o]), (ORDERS[5], [o, p])] {
            for lo in [0, 1, 255, 512, 1000, u64::MAX] {
                for hi in [None, Some(lo), Some(lo.saturating_add(64))] {
                    for stop in [1, 9, usize::MAX] {
                        let mut w = Work::default();
                        let mut a = Vec::new();
                        baseline.visit(order, &prefix, lo, hi, &mut w, &mut |r| {
                            a.push(r);
                            a.len() < stop
                        });
                        let mut v = Work::default();
                        let mut b = Vec::new();
                        trial.visit(order, &prefix, lo, hi, &mut v, &mut |r| {
                            b.push(r);
                            b.len() < stop
                        });
                        assert_eq!(a, b);
                        assert!(v.read_bytes <= w.read_bytes);
                    }
                }
            }
        }
    }
}
