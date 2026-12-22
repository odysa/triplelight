mod group;
mod inline;
use super::*;
#[test]
fn sequential_reservoir_charges_each_word_once_at_all_widths() {
    let mut seed = 0x2cba6c3946d16e2du64;
    for bits in 0..=64 {
        let limit = ((1u128 << bits) - 1) as u64;
        for n in [0, 1, 2, 63, 64, 65, 127, 128, 129] {
            let values: Vec<_> = (0..n)
                .map(|_| {
                    seed = seed.rotate_left(19).wrapping_mul(0x9e3779b97f4a7c15);
                    seed & limit
                })
                .collect();
            let field = Packed::with_limit(&values, limit);
            let mut w = Work::default();
            let got: Vec<_> = field.sweep(&mut w).collect();
            assert_eq!(values, got);
            assert_eq!(w.read_bytes, 5 + 8 * (n * bits as u64).div_ceil(64));
        }
    }
}

#[test]
fn rank_floor_includes_successors_missing_ids_and_endpoint_extremes() {
    for n in 1usize..=2048 {
        for dense in [false, true] {
            let step = if dense { 1 } else { 97 };
            let labels: Vec<_> = (0..n as u64).map(|i| 3 + step * i).collect();
            let axes = Endpoints::new(&[labels.clone(), vec![0]], None);
            let axis = &axes[0];
            let mut w = Work::default();
            assert!(axis.sweep(&mut w).eq(labels.iter().copied()));
            assert_eq!(w.read_bytes, axis.header().sweep_bytes());
            let last = labels[n - 1];
            for key in [
                0,
                1,
                2,
                3,
                4,
                5,
                last / 2,
                last - 1,
                last,
                last + 1,
                u64::MAX,
            ] {
                let before = w.read_bytes;
                let result = axis.rank(key, &mut w);
                assert_eq!(result, labels.binary_search(&key).ok());
                let actual = w.read_bytes - before;
                assert!(axis.header().probe_floor(key, false) <= actual);
                if (3..=last).contains(&key) {
                    assert!(axis.header().probe_floor(key, true) <= actual);
                }
            }
        }
    }
}

#[test]
fn repeated_symbols_roundtrip_every_displacement_width() {
    for width in 1..=64 {
        let span = ((1u128 << width) - 1) as u64;
        let base = u64::MAX - span;
        let mut labels = vec![base, base + span / 3, base + span / 2, u64::MAX];
        labels.dedup();
        let ranks: Vec<_> = (0..256)
            .map(|i| ((i * 31 + 3) % labels.len()) as u8)
            .collect();
        let column = Endpoints::new(
            &[(0..256).collect(), labels.clone()],
            Some((1, &ranks, Layout::Ascending, false)),
        );
        let mut bytes = Vec::new();
        let mut sink = Sink::new(Some(&mut bytes)).unwrap();
        column.save(&mut sink).unwrap();
        let size = sink.finish().unwrap();
        assert_eq!(size.payload, 16 + (32 * width) as u64);
        let (mut src, _, _) = Input::new(&bytes).unwrap();
        let mut bill = Synthesis::default();
        let (axes, derived) = Endpoints::open(&mut src, 256, &mut bill).unwrap();
        let opened = &axes[1];
        src.finish().unwrap();
        assert_eq!(
            derived
                .unwrap()
                .ordered(0, (0..256).map(|_| true), false, &mut bill)
                .unwrap(),
            ranks
        );
        assert_eq!(bill.representatives, labels.len() as u64);
        let mut w = Work::default();
        assert_eq!(opened.sweep(&mut w).collect::<Vec<_>>(), labels);
        assert_eq!(w.read_bytes, opened.header().sweep_bytes());
        for key in labels.iter().copied().chain([0, u64::MAX - 1]) {
            let result = opened.rank(key, &mut w);
            assert_eq!(result, labels.binary_search(&key).ok());
            assert_eq!(
                opened.lower(key, &mut w),
                labels.partition_point(|&x| x < key)
            );
        }
    }
}

#[test]
fn invalid_occurrence_columns_and_dual_ownership() {
    for (first, count, bits, body) in [
        (0u64, 2, 0u8, 0u64),
        (0, 2, 65, 0),
        (0, (1 << 31) | 2, 65, 1),
        (0, (1 << 31) | 2, 0, 1),
        (u64::MAX, 2, 1, 2),
        (0, 1, 1, 1),
        (0, 2, 2, 4),
        (0, 2, 1, 6),
    ] {
        let mut bytes = Vec::new();
        let mut sink = Sink::new(Some(&mut bytes)).unwrap();
        // A dense dictionary on the owner side, then an invalid event side.
        sink.put(&0u64.to_le_bytes(), Field::Data).unwrap();
        sink.u32(2).unwrap();
        sink.put(&[0], Field::Frame).unwrap();
        sink.put(&first.to_le_bytes(), Field::Data).unwrap();
        sink.u32(count).unwrap();
        sink.put(&[bits | 128], Field::Frame).unwrap();
        sink.put(&body.to_le_bytes(), Field::Data).unwrap();
        sink.finish().unwrap();
        let (mut src, _, _) = Input::new(&bytes).unwrap();
        assert!(Endpoints::open(&mut src, 2, &mut Synthesis::default()).is_err());
    }
    let mut bytes = Vec::new();
    let mut sink = Sink::new(Some(&mut bytes)).unwrap();
    // Each column is legal alone, but both try to carry the relation.
    for _ in 0..2 {
        sink.put(&7u64.to_le_bytes(), Field::Data).unwrap();
        sink.u32(2).unwrap();
        sink.put(&[132], Field::Frame).unwrap();
        sink.put(&(12u64 << 4).to_le_bytes(), Field::Data).unwrap();
    }
    sink.finish().unwrap();
    let (mut src, _, _) = Input::new(&bytes).unwrap();
    assert!(Endpoints::open(&mut src, 2, &mut Synthesis::default()).is_err());
}

#[test]
fn linked_anchors_have_exact_reader_charges_at_all_widths() {
    for width in 1..=64 {
        let d = ((1u128 << width) - 1) as u64;
        let labels = vec![u64::MAX - d, u64::MAX];
        let ranks: Vec<_> = (0..256).map(|i| ((i / 4) % 2) as u8).collect();
        let owners = (0..256).collect();
        let axes = Endpoints::new(
            &[owners, labels.clone()],
            Some((1, &ranks, Layout::Ascending, true)),
        );
        let mut bytes = Vec::new();
        let mut sink = Sink::new(Some(&mut bytes)).unwrap();
        axes.save(&mut sink).unwrap();
        let size = sink.finish().unwrap();
        assert_eq!(size.navigation, 32);
        assert_eq!(size.payload, 16 + 8 * width as u64);
        let mut usage = Synthesis::default();
        let (mut src, _, _) = Input::new(&bytes).unwrap();
        let (actual, slots) = Endpoints::open(&mut src, 256, &mut usage).unwrap();
        src.finish().unwrap();
        assert_eq!(usage.literals, 64);
        assert_eq!(
            (usage.expanded, usage.link_bytes, usage.peak),
            (256, 32, 320)
        );
        assert_eq!(
            slots
                .unwrap()
                .ordered(0, (0..256).map(|_| true), false, &mut usage)
                .unwrap(),
            ranks
        );
        let mut w = Work::default();
        assert_eq!(actual[1].sweep(&mut w).collect::<Vec<_>>(), labels);
        assert_eq!(actual[1].header().sweep_bytes(), w.read_bytes);
        let mut result = vec![];
        let mut sink = Sink::new(Some(&mut result)).unwrap();
        actual.save(&mut sink).unwrap();
        sink.finish().unwrap();
        assert_eq!(bytes, result);
    }
}
