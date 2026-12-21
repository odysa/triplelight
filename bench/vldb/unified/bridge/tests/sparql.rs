mod common;
#[path = "transport/embedded.rs"]
mod embedded;
#[path = "transport/http.rs"]
mod http;
use common::{BAG, BOUND, COUNT, Fixture, LONG, QUERIES, answer};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};
use triplelight::{
    exec::{self, Interrupt, MemoryBudget, Options, QueryErrorKind},
    model::{Perm, TermId},
    storage::{Dictionary, Snapshot},
};

#[test]
fn same_answers_after_native_permutations_are_removed() {
    let fixture = Fixture::new();
    let bridge = fixture.open(None);
    assert_eq!(bridge.rows(), 8219);
    assert_eq!(bridge.startup().decoded, 8219);
    for (&q, expected) in QUERIES.iter().zip(&fixture.expected) {
        assert_eq!(&answer(&bridge, q, false), expected, "{q}");
        assert_eq!(&answer(&bridge, q, true), expected, "{q}");
    }
    // Two source witnesses, two for middle and one for last. Multiple
    // reachability proofs and the repeated RDF triple add no multiplicity.
    let bag = answer(&bridge, BAG, false);
    let rows = bag["results"]["bindings"].as_array().unwrap();
    assert_eq!(rows.len(), 6);
    for (target, n) in [("urn:middle", 4), ("urn:last", 2)] {
        assert_eq!(
            rows.iter()
                .filter(|r| r["s"]["value"] == "urn:start" && r["t"]["value"] == target)
                .count(),
            n
        );
    }
    let bound = answer(&bridge, BOUND, true);
    assert_eq!(bound["results"]["bindings"].as_array().unwrap().len(), 4);
    let weighted = answer(&bridge, COUNT, true);
    assert_eq!(weighted["results"]["bindings"][0]["count"]["value"], "6");
    assert_eq!(
        answer(&bridge, LONG, true)["results"]["bindings"]
            .as_array()
            .unwrap()
            .len(),
        8201
    );
    let id = |name: &str| {
        bridge
            .lookup(&format!("<urn:{name}>").parse().unwrap())
            .unwrap()
            .unwrap()
    };
    let from = id("start");
    let edge = id("edge");
    let mut expected = [id("middle"), id("last")];
    expected.sort_unstable();
    let mut probe = bridge.probe(Perm::Spo);
    let key = [from, edge];
    assert_eq!(probe.count(&key).unwrap(), 2);
    assert_eq!(probe.seek(&key, TermId(0)).unwrap(), Some(expected[0]));
    assert_eq!(probe.seek(&key, expected[1]).unwrap(), Some(expected[1]));
    assert_eq!(probe.seek(&key, TermId(u64::MAX)).unwrap(), None);
    assert_eq!(probe.next_in_frame(&key, expected[0]), None);
    let mut tail = Vec::new();
    probe.visit(&key, &mut |v| tail.push(v)).unwrap();
    assert_eq!(tail, expected);
    let mut start = bridge.scan_from(Perm::Spo, &key, expected[1]);
    assert_eq!(start.next().unwrap().unwrap().cols[2], [expected[1]]);
    assert!(start.next().is_none());
    let before = bridge.totals().unwrap();
    assert!(before.seeks >= 3);
    let parts: Vec<_> = bridge
        .scan(Perm::Spo, &[])
        .map(|batch| batch.unwrap().len())
        .collect();
    assert_eq!(parts, [4096, 4096, 27]);
    assert_eq!(
        bridge
            .intersect_tails(
                &[(Perm::Pos, [TermId(1); 2]); 2],
                &|| {},
                Some(&mut |_| panic!())
            )
            .unwrap(),
        None
    );
    let after = bridge.totals().unwrap();
    assert_eq!(after.refused_tails - before.refused_tails, 1);
    assert_eq!(after.pages - before.pages, 3);
    assert_eq!(after.batched - before.batched, 8219);
    assert!(after.resumes > before.resumes);
    assert_eq!(after.malformed, 0);
    assert!(after.traffic.sorted > 0);
    assert!(after.traffic.read_bytes > 0);
    assert!(after.page_capacity_bytes >= after.batched * 24);
    println!("requests {after:?}");
}

#[test]
fn concurrent_requests_and_cancellation() {
    let fixture = Fixture::new();
    let bridge = fixture.open(None);
    std::thread::scope(|scope| {
        for i in 0..4 {
            let expected = &fixture.expected;
            let shared = &bridge;
            scope.spawn(move || {
                for j in [0, 1, 4, 8] {
                    assert_eq!(answer(shared, QUERIES[j], i % 2 == 0), expected[j]);
                }
            });
        }
    });
    let flag = Arc::new(AtomicBool::new(false));
    let cancel = fixture.open(Some(Arc::clone(&flag)));
    flag.store(false, Ordering::Relaxed);
    let interrupt = Interrupt::new().with_flag(flag);
    let budget = MemoryBudget::spilling(32 << 20).with_accounting();
    let opts = Options {
        interrupt: Some(&interrupt),
        memory_budget: Some(&budget),
        raw_ids: true,
        ..Options::default()
    };
    let failure = exec::query_with(&cancel, LONG, &opts).unwrap_err();
    assert_eq!(failure.kind, QueryErrorKind::Cancelled);
    let released = budget.report().unwrap();
    assert_eq!(
        (
            released.reserved_bytes,
            released.live_spill_bytes,
            released.cleanup_failures
        ),
        (0, 0, 0)
    );
    let report = cancel.totals().unwrap();
    assert!(report.visits + report.seeks + report.counts > 0);
    assert_eq!(answer(&cancel, COUNT, false), fixture.expected[1]);
    assert!(!fixture.base.exists());
}

#[test]
fn isolated_paired_path() {
    if let Some(bridge) = common::worker_bridge() {
        let before = bridge.totals().unwrap();
        let result = answer(&bridge, BOUND, true);
        assert_eq!(result["results"]["bindings"].as_array().unwrap().len(), 4);
        let after = bridge.totals().unwrap();
        assert!(after.visits + after.seeks > before.visits + before.seeks);
        assert!(after.traffic.decoded > before.traffic.decoded);
        println!("stripped bridge {after:?}");
        return;
    }
    let fixture = Fixture::new();
    assert!(
        fixture
            .worker("isolated_paired_path")
            .status()
            .unwrap()
            .success()
    );
    fixture.check_trace();
}
