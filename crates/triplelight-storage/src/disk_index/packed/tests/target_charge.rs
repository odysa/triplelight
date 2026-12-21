//! A dense target may already be cached. Its source scan still needs a
//! distinct, live reservation, from the first callback through the last.
use super::*;

#[test]
fn target_source_prepaid_on_both_build_and_hit() {
    let data = rows(1, (0..1025).map(|i| 1 + 61 * i)).collect::<Vec<_>>();
    let odds = rows(2, (1..65_536).step_by(2)).collect::<Vec<_>>();
    let (source, file) = index(&data, Some(V5), Mode::Stream, 1 << 18);
    let (target, _) = index(&odds, Some(V5), Mode::Full, 1 << 20);
    let inputs = [(&source, key(1)), (&target, key(2))];
    let left = source.packed.as_deref().unwrap();
    let right = target.packed.as_deref().unwrap();
    let available = || left.available.load(Ordering::Relaxed);
    // Compute the expected request independently from physical lengths.
    let bytes = source
        .blocks
        .iter()
        .map(|b| b.length as usize)
        .sum::<usize>()
        + (12 << 10);
    let _busy = left
        .reserve(left.limit - bytes, Reservation::Scratch)
        .unwrap()
        .unwrap();
    let short = left.reserve(1, Reservation::Scratch).unwrap().unwrap();
    assert_eq!(available(), bytes - 1);
    for _ in 0..2 {
        let declined = filter::pair(
            &[],
            filter::Mode::Target,
            inputs,
            &|| {},
            &mut Some(&mut |_| panic!("emitted after refusal")),
        )
        .unwrap();
        assert_eq!(declined, None);
        assert_eq!(available(), bytes - 1);
        assert!(right.lookup(key(2)).unwrap().is_some());
    }

    // The ordinary fallback must still see the complete inputs.
    let mut ordinary = Vec::new();
    for i in source.range(&key(1)).unwrap() {
        let id = source.get(i).unwrap()[2];
        if !target
            .range(&[TermId(1), TermId(2), id])
            .unwrap()
            .is_empty()
        {
            ordinary.push(id);
        }
    }
    assert_eq!(ordinary.len(), 513);
    drop(short);
    for cold in [false, true] {
        if cold {
            right.clear().unwrap();
        }
        let mut seen = Vec::new();
        let count = filter::pair(
            &[],
            filter::Mode::Target,
            inputs,
            &|| {},
            &mut Some(&mut |id| {
                assert_eq!(available(), 0);
                if seen.is_empty() {
                    assert_eq!(
                        filter::pair(&[], filter::Mode::Target, inputs, &|| {}, &mut None).unwrap(),
                        None
                    );
                }
                seen.push(id);
            }),
        )
        .unwrap();
        assert_eq!(count, Some(513));
        assert_eq!(seen, ordinary);
        assert_eq!(available(), bytes);
    }

    let cancelled = catch_unwind(AssertUnwindSafe(|| {
        let _ = filter::pair(
            &[],
            filter::Mode::Target,
            inputs,
            &|| {},
            &mut Some(&mut |_| panic!("cancel")),
        );
    }));
    assert!(cancelled.is_err());
    assert_eq!(available(), bytes);
    let offset = source.blocks[2].offset;
    let mut raw = [0];
    file.read_exact_at(&mut raw, offset).unwrap();
    file.write_all_at(&[raw[0] ^ 1], offset).unwrap();
    let error = filter::pair(&[], filter::Mode::Target, inputs, &|| {}, &mut None).unwrap_err();
    assert_eq!(error.kind(), ErrorKind::InvalidData);
    assert_eq!(available(), bytes);
    right.clear().unwrap();
    assert_eq!(right.available.load(Ordering::Relaxed), right.limit);
}
