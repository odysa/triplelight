use super::*;

const IRI: u64 = 1 << 60;
const BLANK: u64 = 2 << 60;
const LITERAL: u64 = 3 << 60;

fn raw(rows: &[[u64; 3]]) -> Vec<u8> {
    rows.iter()
        .flatten()
        .copied()
        .flat_map(u64::to_le_bytes)
        .collect()
}

#[test]
fn admission_rejects_invalid_order_extent_tag_and_lengths() {
    let first = [IRI, IRI, IRI];
    let rows = [
        [IRI, IRI, LITERAL + 1],
        [IRI, BLANK, IRI + 1],
        [IRI + 1, IRI, BLANK],
    ];
    let bytes = raw(&rows);
    let write =
        |input: &[u8], n, cap| build(&mut &input[..], &mut Vec::new(), &mut Vec::new(), n, cap);
    let accepted = write(&bytes, 3, MAX_BYTES).unwrap();
    assert_eq!(accepted.frames, 2);
    assert!(write(&bytes, 3, accepted.bytes - 1).is_err());
    assert!(write(&bytes, 3, accepted.bytes).is_ok());
    assert!(write(&bytes, 2, accepted.bytes).is_err());
    assert!(write(&bytes[..bytes.len() - 1], 3, MAX_BYTES).is_err());
    for bad in [
        [first, first],
        [rows[2], first],
        [rows[1], rows[0]],
        [first, [BLANK, IRI, IRI]],
        [first, [IRI, LITERAL, IRI]],
        [first, [IRI, IRI, IRI + (1 << 29)]],
    ] {
        assert!(write(&raw(&bad), 2, MAX_BYTES).is_err());
    }
}

#[test]
fn inverse_summary_equals_a_stable_explicit_sort() {
    for n in [1usize, 2, 63, 64, 65, 255, 256, 257, 1024, 4097] {
        for domain in [1, 2, 17, 200, 1_500_000_000] {
            let mut keys = (0..n)
                .map(|i| ((i * 49999 + 7) % domain) as u32)
                .collect::<Vec<_>>();
            let original = keys.clone();
            let objects = labels::rank(&mut keys).unwrap();
            assert!(objects.windows(2).all(|w| w[0] < w[1]));
            assert!(keys.iter().map(|&g| objects[g as usize]).eq(original));
            let mut explicit = (0..n).collect::<Vec<_>>();
            explicit.sort_by_key(|&i| keys[i]);
            let mut ends = vec![0u32; objects.len()];
            for (at, &i) in explicit.iter().enumerate() {
                ends[keys[i] as usize] = (at + 1) as u32;
            }
            let frozen = ends.clone();
            let plan = Plan::inverse(&keys, &mut ends).unwrap();
            assert_eq!(frozen, ends);
            if keys.is_sorted() {
                explicit.clear();
            }
            let mut inverse = vec![0u32; explicit.len()];
            if plan.needs_slots() {
                profile::scatter(&keys, &mut ends, |j, x| inverse[j] = x as u32);
            }
            assert_eq!(frozen, ends);
            assert!(inverse.iter().map(|&x| x as usize).eq(explicit));
            let direct = Plan::analyze(nums(&inverse)).unwrap();
            let (mut a, mut b) = (Vec::new(), Vec::new());
            plan.write(nums(&inverse), &mut a).unwrap();
            direct.write(nums(&inverse), &mut b).unwrap();
            assert_eq!(a, b);
            assert_eq!(a.len(), plan.bytes());
        }
    }
}

#[test]
fn known_repeated_subject_event_packet_and_width_boundaries() {
    let labels = vec![
        0u32, 2, 5, 9, 1, 2, 6, 9, 2, 3, 5, 8, 4, 5, 7, 9, 0, 2, 3, 5, 8, 9,
    ];
    let subjects = (0..22).map(|x| (x / 4).min(4)).collect::<Vec<u32>>();
    let packet = Packet::plan(&subjects, &labels, &[2, 3, 7, 9, 10, 14, 15, 16, 18, 22]).unwrap();
    let mut actual = Vec::new();
    packet.write(labels, &mut actual).unwrap();
    let expected = [
        u64::from_le_bytes(*b"TLSLSD01"),
        (1 << 32) + 2,
        2261418,
        2663564,
        98,
        824,
        338,
        0,
        69905,
    ];
    assert_eq!(
        actual,
        expected
            .into_iter()
            .flat_map(u64::to_le_bytes)
            .collect::<Vec<_>>()
    );
    for n in [65535usize, 65536, 65537, 65540] {
        let mut bytes = Vec::new();
        let labels = vec![0u32; n];
        let p = Packet::plan(&labels, &labels, &[n as u32]).unwrap();
        let want = p.bytes();
        p.write(labels, &mut bytes).unwrap();
        assert_eq!(bytes.len(), want);
        assert_eq!(
            &bytes[..8],
            if n <= 65536 { b"TLSLSD01" } else { b"TLSLSD02" }
        );
    }
}
