//! Each policy runs in a fresh process because the admission gate is cached.
use super::*;
use std::process::Command;

const CHILD: &str = "TL_PACKED_TEST_SPLIT";

#[test]
fn mixed_pool_filter_gates() {
    if let Ok(mode) = std::env::var(CHILD) {
        exercise(mode == "split");
        return;
    }
    let qualified = concat!(module_path!(), "::mixed_pool_filter_gates");
    let (_, name) = qualified.split_once("::").unwrap();
    for mode in ["off", "1", "split"] {
        let result = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name, "--nocapture"])
            .env(CHILD, mode)
            .env_remove("TL_PACKED_SCRATCH")
            .env("TL_PACKED_BORROW", mode)
            .env("TL_PACKED_FILTER", "fence")
            .env("TL_PACKED_MULTI", "window")
            .env("TL_PACKED_MIN_ROWS", "512")
            .env("TL_PACKED_TRACE", "1")
            .output()
            .unwrap();
        let log = String::from_utf8(result.stderr).unwrap();
        assert!(result.status.success(), "{log}");
        assert!(
            log.contains("packed_scratch source=declined requested=1048576"),
            "{log}"
        );
        assert_eq!(log.contains("packed_split "), mode == "split");
        if mode == "split" {
            assert!(log.contains("packed_split requested=1048576 charged=1048576 parts=2 owner=589184 borrowed=459392 rollback=0"),"{log}");
            assert!(
                log.contains(
                    "charged=1048575 parts=2 owner=589184 borrowed=459391 rollback=1048575"
                ),
                "{log}"
            );
            assert!(log.contains("packed_filter mode=fence"), "{log}");
            assert!(log.contains("packed_multi policy=window"), "{log}");
        }
    }
}

fn exercise(enabled: bool) {
    let data = rows(1, (1..=8192).step_by(32))
        .chain(rows(2, 1..=8192))
        .chain(rows(3, 1..=8192))
        .collect::<Vec<_>>();
    let (index_a, _) = index(&data, Some(V5), Mode::Stream, 589_184);
    let (index_b, _) = index(&data, Some(V5), Mode::Full, 490_880);
    let indexes = [Some(index_a), None, Some(index_b)];
    let input = indexes[0].as_ref().unwrap();
    let a = input.packed.as_deref().unwrap();
    let b = indexes[2].as_ref().unwrap().packed.as_deref().unwrap();
    let balances = || {
        (
            a.available.load(Ordering::Relaxed),
            b.available.load(Ordering::Relaxed),
        )
    };
    let _held = b.reserve(31_488, Reservation::Coverage).unwrap().unwrap();
    let expected = (589_184, 459_392);
    let calls = |arity| [1, 2, 3].into_iter().take(arity).map(|i| (input, key(i)));
    for arity in 1..=3 {
        let mut actual = Vec::new();
        let total = intersect_tails(
            &indexes,
            calls(arity),
            &|| {},
            Some(&mut |id| {
                assert!(enabled);
                assert_eq!(balances(), (0, 0));
                if actual.is_empty() {
                    a.clear().unwrap();
                    b.clear().unwrap();
                    let nested = intersect_tails(&indexes, calls(2), &|| {}, None).unwrap();
                    assert_eq!(nested, None);
                }
                actual.push(id.0);
            }),
        )
        .unwrap();
        assert_eq!(total, enabled.then_some(256));
        if enabled {
            assert_eq!(actual, (1..=8192).step_by(32).collect::<Vec<_>>());
        }
        assert_eq!(balances(), expected);
    }
    if enabled {
        let stopped = catch_unwind(AssertUnwindSafe(|| {
            let _ = intersect_tails(&indexes, calls(2), &|| {}, Some(&mut |_| panic!("cancel")));
        }));
        assert!(stopped.is_err());
        assert_eq!(balances(), expected);
        // A retained, unpinned peer posting leaves the two pools short.
        // Scratch must decline without making room by evicting it.
        let peer = indexes[2].as_ref().unwrap();
        let plan = peer.plan(key(2), &|| {}).unwrap().unwrap();
        let resident = peer.project(plan, &|| {}).unwrap().unwrap();
        let witness = Arc::downgrade(&resident);
        drop(resident);
        let busy = balances();
        assert!(busy.1 < expected.1);
        assert_eq!(
            intersect_tails(&indexes, calls(2), &|| {}, None).unwrap(),
            None
        );
        assert_eq!(balances(), busy);
        assert!(witness.upgrade().is_some());
        b.clear().unwrap();
        assert!(witness.upgrade().is_none());
        assert_eq!(balances(), expected);
    }
    let _extra = b.reserve(1, Reservation::Scratch).unwrap().unwrap();
    for arity in 1..=3 {
        let declined = intersect_tails(
            &indexes,
            calls(arity),
            &|| {},
            Some(&mut |_| panic!("unexpected output")),
        );
        assert_eq!(declined.unwrap(), None);
        assert_eq!(balances(), (589_184, 459_391));
    }
}
