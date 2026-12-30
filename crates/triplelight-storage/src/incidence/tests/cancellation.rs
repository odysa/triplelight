//! Exercise cancellation on the public hooks and on the underlying cold load.
//! The large fixtures are structural ID streams. No dictionary resolution occurs.
use super::*;
use std::{
    cell::Cell,
    panic::{AssertUnwindSafe, catch_unwind, panic_any},
    sync::mpsc,
    thread,
    time::Duration,
};

struct Cancel;

fn cancelled(run: impl FnOnce()) {
    let result = catch_unwind(AssertUnwindSafe(run));
    assert!(matches!(result, Err(p) if p.is::<Cancel>()));
}

fn cancel_on(n: usize, run: impl FnOnce(&dyn Fn())) {
    let remaining = Cell::new(n);
    cancelled(|| {
        run(&|| {
            remaining.set(remaining.get() - 1);
            if remaining.get() == 0 {
                panic_any(Cancel);
            }
        });
    });
}

// All six nonempty columns are unit runs. There is one row per object
// and both inverses are empty. Metadata, without payload, is the whole
// predicate even at the format's maximum row count.
fn diagonal(n: u64) -> Vec<u8> {
    let p = id(3).0;
    let first = id(1).0;
    let mut words = vec![u64::from_le_bytes(*b"TLRECT02"), 1, n, p, n, n, 3];
    for base in [
        Some(first),
        Some(0),
        Some(1),
        None,
        Some(first),
        Some(0),
        Some(1),
        None,
    ] {
        words.extend(base.map_or([0, 0, 0], |b| [n, b, 65]));
    }
    assert_eq!(8 * words.len(), 248);
    words.extend([p, n, 0, 248, u64::from_le_bytes(*b"TLSEG001"), 1, n, 248]);
    words.into_iter().flat_map(u64::to_le_bytes).collect()
}

#[test]
fn unit_runs_cancel_during_logical_validation_on_all_checked_routes() {
    let (tmp, _) = small("cancel-unit");
    fs::write(tmp.0.join("graph.seg"), diagonal(300_000_000)).unwrap();
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    // A single buffered read finishes all eight column headers. Eight
    // callbacks require logical progress before any frame can be published.
    for visit in [
        IncidenceSnapshot::visit_weighted_pso,
        IncidenceSnapshot::visit_sparse_pso,
    ] {
        cancel_on(8, |poll| {
            visit(
                &graph,
                [id(3); 2],
                0,
                1,
                &mut |_| panic!("premature reservation"),
                poll,
                &mut |_, _| panic!("premature output"),
            )
            .unwrap()
            .unwrap();
        });
        assert_eq!(graph.table.initialized_frames(), 0);
    }
    for (perm, key) in [(Perm::Pso, [id(3), id(1)]), (Perm::Sop, [id(1); 2])] {
        cancel_on(8, |poll| {
            graph
                .visit_tail_ranks(
                    perm,
                    &key,
                    1,
                    std::slice::from_ref(&(0..1)),
                    poll,
                    &mut |_, _| panic!("premature tail"),
                )
                .unwrap();
        });
        assert_eq!(graph.table.initialized_frames(), 0);
    }
}

#[test]
fn snapshot_adapters_forward_cold_predicate_preparation() {
    use crate::{store::Overlay, wide_tables::WithTables};
    use std::sync::Arc;
    use triplelight_core::storage::DatasetView;

    let (tmp, _) = small("cancel-adapters");
    let open = || IncidenceSnapshot::open(&tmp.0).unwrap();
    // This dictionary has no rdf:type. Constructing the empty catalog
    // leaves the underlying relations cold.
    let default = WithTables::build(open(), Default::default()).unwrap();
    let dataset = Overlay::from_dataset_base(Arc::new(default), vec![(id(2), Arc::new(open()))]);
    let named = dataset.graph(id(2)).unwrap().unwrap();
    for graph in [dataset.default_graph(), named] {
        // The second poll is inside the cold loader. A cancelled
        // preparation must leave the frame uninitialized for retry.
        cancel_on(2, |poll| graph.prepare_predicate(id(3), poll).unwrap());
        let calls = Cell::new(0);
        graph
            .prepare_predicate(id(3), &|| calls.set(calls.get() + 1))
            .unwrap();
        assert!(calls.get() >= 2);
        assert_eq!(graph.count(Perm::Pso, &[id(3), id(0)]).unwrap(), 2);
    }
}

#[test]
fn cancelled_refill_is_retried_and_warm_reads_do_not_poll_the_loader() {
    let (tmp, _) = small("cancel-refill");
    let pairs = (0..=32768).map(|i| (2 * i, 1)).collect();
    let bytes = image(&[(3, pairs)]);
    assert!(bytes.len() > 64 << 10);
    fs::write(tmp.0.join("graph.seg"), bytes).unwrap();
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    // Loader entry, first window, second window of the packed subjects.
    cancel_on(3, |poll| {
        graph.table.get_checked(0, poll).unwrap();
    });
    assert_eq!(graph.table.initialized_frames(), 0);
    let rows = collect(graph.scan(Perm::Pso, &[id(3)]));
    assert_eq!(rows.len(), 32769);
    assert_eq!(rows[32768], [id(3), id(65536), id(1)]);
    let warm = graph
        .table
        .get_checked(0, &|| panic!("warm loader"))
        .unwrap();
    assert_eq!(warm.len(), rows.len());
}

#[test]
fn cancelled_waiter_leaves_owner_intact_and_cancelled_owner_hands_off() {
    let (tmp, _) = small("cancel-wait");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let table = &graph.table;
    let (entered, blocked) = mpsc::channel();
    let (release, resume) = mpsc::channel();
    // Ordering comes from the channels. Timeouts only diagnose a deadlock.
    let guard = Duration::from_secs(10);
    thread::scope(|scope| {
        let owner = scope.spawn(move || {
            let calls = Cell::new(0);
            cancelled(|| {
                table
                    .get_checked(0, &|| {
                        calls.set(calls.get() + 1);
                        if calls.get() == 2 {
                            entered.send(()).unwrap();
                            resume.recv_timeout(guard).unwrap();
                            panic_any(Cancel);
                        }
                    })
                    .unwrap();
            });
        });
        blocked.recv_timeout(guard).unwrap();
        cancel_on(2, |poll| {
            table.get_checked(0, poll).unwrap();
        });
        assert_eq!(table.initialized_frames(), 0);
        // A different frame reads the same file during the owner's callback.
        assert_eq!(table.get(1).unwrap().len(), 4);
        let sent = Cell::new(false);
        let retry = table
            .get_checked(0, &|| {
                if !sent.replace(true) {
                    release.send(()).unwrap();
                }
            })
            .unwrap();
        assert_eq!(retry.len(), 5);
        owner.join().unwrap();
        assert_eq!(table.initialized_frames(), 2);
    });
}

#[test]
fn data_errors_remain_cached() {
    let (tmp, _) = small("cancel-bad-frame");
    let path = tmp.0.join("graph.seg");
    let mut bytes = fs::read(&path).unwrap();
    bytes[0] ^= 1;
    fs::write(path, bytes).unwrap();
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let Err(first) = graph.table.get(0) else {
        panic!("accepted invalid frame")
    };
    assert_eq!(first.kind(), io::ErrorKind::InvalidData);
    assert_eq!(graph.table.initialized_frames(), 1);
    let Err(again) = graph
        .table
        .get_checked(0, &|| panic!("retried invalid frame"))
    else {
        panic!("lost cached failure")
    };
    assert_eq!(first.kind(), again.kind());
    assert_eq!(first.to_string(), again.to_string());
}
#[test]
fn polling_a_loader_cannot_wait_on_its_own_cold_frame() {
    let (tmp, _) = small("reentrant");
    let (send, receive) = mpsc::channel();
    // If the callback deadlocks, the deadline fails just this test.
    let worker = thread::spawn(move || {
        let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
        let nested = Cell::new(false);
        let frame = graph
            .table
            .get_checked(0, &|| {
                if !nested.replace(true) {
                    let error = graph.count(Perm::Pso, &[id(3), id(0)]).unwrap_err();
                    assert_eq!(error.kind(), std::io::ErrorKind::WouldBlock);
                }
            })
            .unwrap();
        assert!(nested.get());
        assert_eq!(frame.len(), 5);
        assert_eq!(graph.count(Perm::Pso, &[id(3), id(0)]).unwrap(), 2);
        send.send(()).unwrap();
    });
    let result = receive.recv_timeout(Duration::from_secs(10));
    assert!(
        !matches!(result, Err(mpsc::RecvTimeoutError::Timeout)),
        "recursive cold access deadlocked"
    );
    worker.join().unwrap();
    result.unwrap();
}
#[test]
fn rank_pages_can_cancel_during_both_cold_reads() {
    use triplelight_exec::{
        Interrupt, MemoryBudget, Options, QueryErrorKind, plan_trace, query_with,
    };
    if std::env::var("TL_FACTOR_PAGE").as_deref() != Ok("rank") {
        let run = std::process::Command::new(std::env::current_exe().unwrap())
            .args([
                "--exact",
                "incidence::tests::cancellation::rank_pages_can_cancel_during_both_cold_reads",
                "--nocapture",
            ])
            .env("TL_FACTOR_PAGE", "rank")
            .output()
            .unwrap();
        let out = String::from_utf8_lossy(&run.stdout);
        assert!(
            run.status.success() && out.contains("1 passed"),
            "{out} {}",
            String::from_utf8_lossy(&run.stderr)
        );
        return;
    }

    const Q: &str = "SELECT ?s ?x ?t WHERE {
        ?s <urn:example:00005> ?x . ?t <urn:example:00003> ?x
    } LIMIT 1";
    let guard = Duration::from_secs(5);
    // The four-row predicate drives the five-row predicate. Probe
    // first the outer scan, then the first inner degree lookup.
    for i in [1, 0] {
        let (tmp, _) = small("page-cancel");
        let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
        let table = &graph.table;
        let (entered, blocked) = mpsc::channel();
        let (release, resume) = mpsc::channel();
        let (finished, stopped) = mpsc::channel();
        let stop = Interrupt::new();
        let budget = MemoryBudget::new(1 << 20);

        thread::scope(|scope| {
            let owner = scope.spawn(|| {
                let resume = resume;
                let first = Cell::new(true);
                table
                    .get_checked(i, &|| {
                        if first.replace(false) {
                            entered.send(()).unwrap();
                            resume.recv_timeout(guard * 3).unwrap();
                        }
                    })
                    .unwrap();
            });
            blocked.recv_timeout(guard).unwrap();
            let page = scope.spawn(|| {
                let options = Options {
                    memory_budget: Some(&budget),
                    interrupt: Some(&stop),
                    raw_ids: true,
                    ..Options::default()
                };
                let answer = query_with(&graph, Q, &options);
                finished
                    .send(matches!(answer, Err(e) if e.kind == QueryErrorKind::Cancelled))
                    .unwrap();
            });
            let start = std::time::Instant::now();
            while !table.waited(i) && start.elapsed() < guard {
                thread::yield_now();
            }
            stop.cancel();
            let cancelled = stopped.recv_timeout(guard);
            release.send(()).unwrap();
            owner.join().unwrap();
            page.join().unwrap();
            assert!(table.waited(i), "frame {i} was never requested");
            assert_eq!(cancelled, Ok(true), "rank query blocked by frame {i}");
        });
        assert_eq!(budget.used(), 0);
        let retry = Options {
            raw_ids: true,
            ..Default::default()
        };
        let (_, trace) = plan_trace::capture(|| query_with(&graph, Q, &retry).unwrap());
        assert!(
            trace
                .iter()
                .any(|line| line.contains("strategy=factor-page ")),
            "{trace:?}"
        );
    }
}
