use super::*;

fn compare(keys: &[u64], probes: &[u64], masks: impl IntoIterator<Item = u128>) {
    let mut input: Vec<_> = keys.iter().copied().rev().map(Some).collect();
    input.insert(input.len() / 2, None);
    let (f, bill) = factor(&input);
    let n = keys.len();
    assert_eq!(bill.filter.axes, usize::from((1..=16).contains(&n)));
    assert_eq!(bill.filter.setup_id_reads, bill.filter.axes * (n + 2));
    assert_eq!(bill.filter.descriptor_bytes(), 64);
    let all = (1u128 << n) - 1;
    for seen in masks {
        for cut in 0..=n {
            let live = all & !seen & (u128::MAX << cut);
            for &id in probes {
                let mut bill = Lookup::default();
                let mut w = Window::new(Some(Guard::ByteHull)).unwrap();
                w.next = cut as u8;
                let hit = w.find(f.roster(), seen, id, &mut bill);
                let expected = keys
                    .binary_search(&id)
                    .ok()
                    .filter(|i| live & (1 << i) != 0);
                assert_eq!(hit, expected);
                let next = keys.partition_point(|&x| x <= id);
                assert_eq!(live & (u128::MAX << w.next), live & (u128::MAX << next));
                let mut old = Window::new(Some(Guard::Hull)).unwrap();
                old.next = cut as u8;
                let mut base = Lookup::default();
                assert_eq!(old.find(f.roster(), seen, id, &mut base), hit);
                let paid = bill.comparisons + bill.probes;
                assert!(paid <= base.comparisons + base.probes);
                let b = &bill.filter;
                let filtered = u64::from(live != 0 && n <= 16);
                assert_eq!(b.zones.iter().sum::<u64>(), filtered);
                assert_eq!(b.filtered, filtered);
                assert_eq!(bill.filtered_miss, b.clear + b.edge_miss);
                assert_eq!(
                    bill.empty
                        + bill.exterior
                        + bill.boundary
                        + bill.gap
                        + bill.interior
                        + bill.filtered_miss,
                    1
                );
                assert_eq!(bill.empty + filtered + b.long_axis, 1);
                if filtered == 1 {
                    let e = b.edge_hit + b.edge_miss;
                    let m = b.middle_hit + b.middle_miss;
                    assert_eq!(b.clear + e + m + b.multiple, 1);
                    if b.multiple == 0 {
                        assert_eq!((bill.comparisons, bill.probes), (e, m));
                        assert_eq!(b.edge_hit + b.middle_hit, u64::from(hit.is_some()));
                    }
                }
            }
        }
    }
}

#[test]
fn every_live_suffix_with_extremes_absences_and_collisions() {
    for keys in [
        &[][..],
        &[u64::MAX],
        &[0, 1, 2, 3, u64::MAX],
        &[0, 16, 126, 127, 128],
        &[2048, 2064, 2150, 2171, 2172, 2173, 2174, 2175],
        &[1, 2, 3, 512, 1024, 1025, 2047, 2048, 2049],
        &[
            u64::MAX - 512,
            u64::MAX - 127,
            u64::MAX - 126,
            u64::MAX - 1,
            u64::MAX,
        ],
    ] {
        let probes: Vec<_> = keys
            .iter()
            .flat_map(|&x| [x.saturating_sub(1), x, x.saturating_add(1)])
            .chain([0, 1, 125, 126, 127, 129, 511, 2046, 2176, u64::MAX])
            .collect();
        compare(keys, &probes, 0..(1 << keys.len()));
    }
}

#[test]
fn power_of_two_breaks_and_monotone_order_through_all_shift_widths() {
    for bits in 0..=57 {
        for span in [125, 126, 127, 128] {
            if span > u64::MAX >> bits {
                continue;
            }
            let width = span << bits;
            for first in [0u64, 1u64, u64::MAX - width] {
                let last = first + width;
                let probes = [
                    0,
                    first,
                    first.saturating_add(1),
                    last - 1,
                    last,
                    last.saturating_add(1),
                    u64::MAX,
                ];
                compare(&[first, first + 1, last - 1, last], &probes, 0..16);
            }
        }
    }
}

#[test]
fn full_lanes_and_fallback_at_seventeen() {
    for n in [16, 17] {
        let keys: Vec<_> = (0..n).map(|i| i * 8 + 2).collect();
        let probes: Vec<_> = (0..140).chain([u64::MAX]).collect();
        compare(&keys, &probes, [0, 1, 0x5555, 0xaaaa, 0xffff, 0x1ffff]);
    }
    let (f, bill) = factor(&[Some(700), Some(701)]);
    let mut book = Lookup::default();
    assert_eq!(bill.filter.axes, 1);
    for id in [698, 699, 700, 826, 827] {
        Window::new(Some(Guard::ByteHull))
            .unwrap()
            .find(f.roster(), 0, id, &mut book);
    }
    assert_eq!(book.filter.zones, [1; 5]);
}
