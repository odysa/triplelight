//! These fixtures exercise the later publication point at the exact
//! excluded-ID bound, on interruption and under changing credit.
use super::*;
use std::cell::RefCell;

#[test]
fn a_single_candidate_can_require_all_511_other_ids() {
    if std::env::var_os(CHILD).is_none() {
        let log = child(
            "commit::a_single_candidate_can_require_all_511_other_ids",
            "commit",
        );
        let witness =
            "packed_source_commit state=stored rows=512 visible=1 excluded=511 staging=4096";
        assert_eq!(log.matches(witness).count(), 2, "{log}");
        assert_eq!(
            log.matches("packed_source_owners state=replay frames=2")
                .count(),
            2,
            "{log}"
        );
        assert_eq!(
            log.matches("rows=256 visible=0 excluded=256 staging=4096")
                .count(),
            2,
            "{log}"
        );
        eprintln!("{witness}");
        return;
    }
    // [512,513] retains one ID on the left edge. The right fence
    // exceeds 513 even at the first row of the next physical frame.
    let ids = (1..=255).chain([512]).chain(1024..=1279);
    let target = |x| {
        index(
            &rows(3, x).collect::<Vec<_>>(),
            Some(V5),
            Mode::Stream,
            LIMIT,
        )
        .0
    };
    let hi = target(1..514);
    let wide = target(1..10001);
    for version in [V5, IndexVersion::V6(block_codec::Policy::All)] {
        let (a, _) = index(
            &rows(2, ids.clone()).collect::<Vec<_>>(),
            Some(version),
            Mode::Reuse,
            LIMIT,
        );
        for start in [512, 513] {
            let lo = target(start..10001);
            let mut seen = Vec::new();
            let n = filter::many(
                &[],
                filter::Multi::Progressive,
                &[(&a, key(2)), (&lo, key(3)), (&hi, key(3))],
                &|| {},
                &mut Some(&mut |id| seen.push(id.0)),
            )
            .unwrap();
            assert_eq!(n, Some(u64::from(start == 512)));
            assert!(seen.into_iter().eq((start..=512).take(1)));
            // The second case needs a new full read for its missing
            // first owner. Neither path may lose a previously clipped ID.
            checked(&a, &wide, ids.clone());
            a.clear_cache().unwrap();
            assert_eq!(free(&a), LIMIT);
        }
    }
}

#[test]
fn commit_after_validation_respects_interruption_generation_and_late_pressure() {
    if std::env::var_os(CHILD).is_none() {
        let log = child(
            "commit::commit_after_validation_respects_interruption_generation_and_late_pressure",
            "commit",
        );
        assert_eq!(
            log.matches("packed_source_commit state=skipped").count(),
            2,
            "{log}"
        );
        assert_eq!(
            log.matches("packed_source_commit state=stored").count(),
            1,
            "{log}"
        );
        return;
    }
    let (a, file) = index(
        &rows(2, 1..=2048).collect::<Vec<_>>(),
        Some(V5),
        Mode::Reuse,
        LIMIT,
    );
    let (b, _) = index(
        &rows(3, 1..=32769).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    let observed = Cell::new(0);
    let attempt = |check: &dyn Fn()| {
        observed.set(0);
        run(
            (&a, 2),
            (&b, 3),
            check,
            Some(&mut |id| {
                observed.set(observed.get() + 1);
                assert_eq!(id.0, observed.get());
            }),
        )
    };
    let position = a.blocks[4].offset;
    let mut byte = [0];
    file.read_exact_at(&mut byte, position).unwrap();
    file.write_all_at(&[byte[0] ^ 1], position).unwrap();
    assert_eq!(attempt(&|| {}).unwrap_err().kind(), ErrorKind::InvalidData);
    assert_eq!((observed.get(), free(&a), free(&b)), (0, LIMIT, LIMIT));
    file.write_all_at(&byte, position).unwrap();

    for at in [1, 2] {
        let calls = Cell::new(0);
        let stopped = catch_unwind(AssertUnwindSafe(|| {
            let _ = attempt(&|| {
                if free(&b) < LIMIT {
                    calls.set(calls.get() + 1);
                    if calls.get() == at {
                        panic!("interrupted before publication")
                    }
                }
            });
        }));
        assert!(stopped.is_err());
        assert_eq!((observed.get(), free(&a), free(&b)), (0, LIMIT, LIMIT));
    }
    let changed = Cell::new(false);
    let n = attempt(&|| {
        if free(&b) < LIMIT && !changed.replace(true) {
            assert_eq!(free(&a), LIMIT);
            a.clear_cache().unwrap();
        }
    })
    .unwrap();
    assert!(changed.get());
    assert_eq!(
        (n, observed.get(), free(&a), free(&b)),
        (Some(2048), 2048, LIMIT, LIMIT)
    );

    let pressure = RefCell::new(None);
    let n = attempt(&|| {
        if free(&b) < LIMIT && pressure.borrow().is_none() {
            *pressure.borrow_mut() = pool(&a).reserve(LIMIT, Reservation::Scratch).unwrap();
        }
    })
    .unwrap();
    assert_eq!(
        (n, observed.get(), free(&a), free(&b)),
        (Some(2048), 2048, 0, LIMIT)
    );
    drop(pressure);
    assert_eq!(free(&a), LIMIT);
    checked(&a, &b, 1..=2048);
    assert!(free(&a) < LIMIT);
    let reclaimed = Cell::new(false);
    let n = attempt(&|| {
        if free(&b) < LIMIT && !reclaimed.replace(true) {
            // The hit has copied every candidate and released its pin
            // before polling. Clearing the credit cannot change its answer.
            drop(
                pool(&a)
                    .reserve(LIMIT, Reservation::Scratch)
                    .unwrap()
                    .unwrap(),
            );
        }
    })
    .unwrap();
    assert!(reclaimed.get());
    assert_eq!(
        (n, observed.get(), free(&a), free(&b)),
        (Some(2048), 2048, LIMIT, LIMIT)
    );
}
