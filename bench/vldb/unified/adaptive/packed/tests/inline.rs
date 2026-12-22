//! Private and shared rank substitutions must preserve every support key.
use super::*;

fn write(fields: &Endpoints) -> Vec<u8> {
    let mut out = vec![];
    let mut sink = Sink::new(Some(&mut out)).unwrap();
    fields.save(&mut sink).unwrap();
    sink.finish().unwrap();
    out
}

#[test]
fn all_ranks_and_gap_scales_ending_at_the_largest_key() {
    let mut probes = 0;
    for d in 2usize..=256 {
        for bits in 1..=64 {
            let span = ((1u128 << bits) - 1).max(d as u128);
            let labels: Vec<_> = (0..d)
                .map(|i| (u128::from(u64::MAX) - span + span * i as u128 / (d - 1) as u128) as u64)
                .collect();
            let owners = (0..256).map(|i| 3 * i).collect();
            let ranks: Vec<_> = (0..256).map(|i| (i * d / 256) as u8).collect();
            let linked = d < 256 && bits % 2 == 0;
            let axes = Endpoints::install(
                &[owners, labels.clone()],
                Some((1, &ranks, Layout::Ascending, linked)),
                [true; 2],
            );
            let bytes = write(&axes);
            let (mut src, _, _) = Input::new(&bytes).unwrap();
            let mut charge = Synthesis::default();
            let (opened, slots) = Endpoints::open(&mut src, 256, &mut charge).unwrap();
            src.finish().unwrap();
            let codes = slots
                .unwrap()
                .ordered(0, (0..256).map(|_| true), false, &mut charge)
                .unwrap();
            assert_eq!(codes, ranks);
            assert_eq!(bytes, write(&opened));
            let axis = &opened[1];
            let mut w = Work::default();
            assert!(axis.sweep(&mut w).eq(labels.iter().copied()));
            assert_eq!(w.read_bytes, axis.header().sweep_bytes());
            for id in [0, labels[0], labels[d / 2], u64::MAX - 1, u64::MAX] {
                let start = w.read_bytes;
                assert_eq!(axis.rank(id, &mut w), labels.binary_search(&id).ok());
                assert!(w.read_bytes - start >= axis.header().probe_floor(id, id >= labels[0]));
            }
            assert_eq!(charge.peak, 256);
            assert_eq!(charge.local.literals, if linked { d as u64 } else { 256 });
            assert_eq!(charge.local.keys, d as u64);
            assert_eq!(charge.local.ids, d as u64 + 256);
            assert_eq!(charge.local.fields, 2);
            Synthesis::default().charge(charge, &mut w);
            assert_eq!(w.sorted, 0);
            probes += 1;
        }
    }
    assert_eq!(probes, 16_320);
}

// Recompute the frame checksum after each intentional corruption.
fn framed(payload: &[u8]) -> Vec<u8> {
    let mut result = vec![];
    let mut sink = Sink::new(Some(&mut result)).unwrap();
    sink.put(payload, Field::Data).unwrap();
    sink.finish().unwrap();
    result
}

fn rejects(payload: &[u8]) {
    let bytes = framed(payload);
    let (mut src, _, _) = Input::new(&bytes).unwrap();
    assert!(Endpoints::open(&mut src, 3, &mut Synthesis::default())
        .and_then(|_| src.finish())
        .is_err());
    let (mut src, _, _) = Input::new(&bytes).unwrap();
    let direct = Endpoints::margins(
        &mut src,
        3,
        [Some(0), Some(1)],
        &mut [vec![], vec![]],
        &mut Work::default(),
        &mut Natural::default(),
        |_, _, _, _| Ok([true; 3].into_iter()),
    );
    assert!(direct.and_then(|_| src.finish()).is_err());
}

#[test]
fn reject_noncanonical_support_and_out_of_alphabet_events() {
    let axes = Endpoints::install(
        &[vec![0, 1, 2], vec![0, 2, 4]],
        Some((1, &[0, 1, 2], Layout::Ascending, false)),
        [false, true],
    );
    let bytes = write(&axes);
    let data = &bytes[8..bytes.len() - 8];
    assert_eq!(data.len(), 34);
    assert_eq!(data[25], 65);
    for stop in 0..data.len() {
        rejects(&data[..stop]);
    }
    for (i, mask) in [
        (21, 1),   // dimension above the strip size
        (23, 12),  // reserved role
        (23, 16),  // fictitious unary marker in a zero position
        (23, 32),  // missing unary marker
        (24, 128), // padding in the header
        (26, 4),   // unused rank
        (26, 1),   // missing lowest label
        (26, 3),   // out of range
        (33, 128), // nonzero rank padding
    ] {
        let mut bad = data.to_vec();
        bad[i] ^= mask;
        rejects(&bad);
    }
    let mut overflow = data.to_vec();
    overflow[13..21].copy_from_slice(&(u64::MAX - 3).to_le_bytes());
    rejects(&overflow);
}
