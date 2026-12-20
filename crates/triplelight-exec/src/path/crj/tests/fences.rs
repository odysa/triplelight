//! Deterministic Rust work benchmark and regression fixtures. Triples copies
//! its posting during seek, so this deliberately does not report elapsed time.
use super::*;
use protocol::Opening::{Fence, Forward, Reverse};

#[derive(Debug)]
struct Sample {
    events: u64,
    rounds: u64,
    edges: u64,
    hits: [u64; 2],
    counts: u64,
    lag: u32,
    peak: u64,
}

fn sample(graph: &Triples, keys: &[(u64, u64, bool)], mode: Mode, reverse: bool) -> Sample {
    let cfg = options(mode);
    let budget = MemoryBudget::new(1 << 20);
    let mut batch = Crj::new(graph, link(reverse, false), &cfg, Some(&budget), 0, None).unwrap();
    for &(s, t, expected) in keys {
        let (a, b) = if reverse { (t, s) } else { (s, t) };
        assert_eq!(batch.test(TermId(a), TermId(b)), Some(expected), "{s} {t} {mode:?}");
        let (deferred, repaid) = batch.meter.balance();
        let (work, rounds, ..) = batch.meter.work();
        assert_eq!(work + deferred - repaid, 2 * rounds);
    }
    let (events, rounds, seeks, edges) = batch.meter.work();
    assert_eq!(seeks, events);
    let (hits, counts, lag) = batch.meter.fences();
    let peak = batch.space.peak();
    batch.finish(keys.len());
    assert_eq!(budget.used(), 0);
    Sample { events, rounds, edges, hits, counts, lag, peak }
}

fn compare(label: &str, graph: &Triples, keys: &[(u64, u64, bool)], reverse: bool) -> [Sample; 4] {
    let policies = [
        Mode::Meeting,
        Mode::Deferred(if reverse { Reverse } else { Forward }),
        Mode::Deferred(Fence { reverse, degree: false }),
        Mode::Deferred(Fence { reverse, degree: true }),
    ];
    let result = policies.map(|mode| {
        let s = sample(graph, keys, mode, reverse);
        println!("fence,{label},{reverse},{},{},{},{},{},{},{},{},{}",
            mode.name(), s.rounds, s.events, s.edges, s.hits[0], s.hits[1], s.counts, s.lag, s.peak);
        s
    });
    for pair in result.windows(2) {
        assert_eq!(pair[0].rounds, pair[1].rounds);
        assert!(pair[1].events <= pair[0].events && pair[1].edges <= pair[0].edges);
    }
    result
}

#[test]
fn sorted_posting_work_and_late_repayment() {
    let n = 512u64;
    let hub = 4 * n + 1;
    let high = Triples::new(&((n + 1)..=2 * n).map(|x| [x, 8, hub]).collect::<Vec<_>>());
    let low = Triples::new(&(1..=n).map(|x| [x, 8, hub]).collect::<Vec<_>>());
    for reverse in [false, true] {
        let mut keys: Vec<_> = (1..=n).map(|x| (x, hub, false)).collect();
        let [eager, one, free, degree] = compare("ordered", &high, &keys, reverse);
        assert_eq!([eager.events, one.events, free.events, degree.events], [2*n, 2*n - 1, 2*n - 2, n + 1]);
        assert_eq!((free.hits, free.counts, free.lag), ([n - 2, 0], 0, 2));
        assert_eq!((degree.hits, degree.counts, u64::from(degree.lag)), ([1, n - 3], 1, n - 1));

        // Force all the deferred work. No virtual round may be charged
        // when a previously unpaid neighbor already decides this key.
        keys.push((2 * n, hub, true));
        let caught = compare("catchup", &high, &keys, reverse);
        assert!(caught.iter().all(|s| s.rounds == n && s.events == 2*n));

        let blocked: Vec<_> = ((n + 1)..=2 * n).map(|x| (x, hub, false)).collect();
        let [_eager, one, free, degree] = compare("blocked", &low, &blocked, reverse);
        assert_eq!((one.events, free.events, degree.events), (2*n - 1, 2*n - 1, 2*n - 1));
        assert_eq!((degree.hits, degree.counts), ([0, 0], 0));

        let matching: Vec<_> = (1..=n).map(|x| (x, 3 * n + x, false)).collect();
        let [_eager, one, free, degree] = compare("matching", &high, &matching, reverse);
        assert_eq!((one.events, free.events, degree.events), (n, n, n));
        assert_eq!(degree.counts, 0);
    }
}

#[test]
fn crossing_a_posting_must_preserve_earlier_meeting_candidates() {
    // 1 first reaches 8, then reaches 2 from 8. Its current neighbor 2
    // is below 3 but the old arrival 8 meets the unpaid second edge of 10.
    let graph = Triples::new(&[[1, 8, 8], [8, 8, 2], [4, 8, 2], [5, 8, 2], [3, 8, 10], [8, 8, 10]]);
    let keys = [(1, 2, true), (6, 10, false), (7, 10, false), (1, 10, true)];
    for reverse in [false, true] {
        let samples = compare("late-meet", &graph, &keys, reverse);
        assert!(samples.iter().all(|s| s.rounds == 5));
    }
}

#[test]
fn a_self_loop_alone_cannot_rule_out_exhaustion() {
    let graph = Triples::new(&[[4, 8, 4]]);
    let keys = [(1, 4, false), (2, 4, false), (3, 4, false)];
    for reverse in [false, true] {
        let samples = compare("loop", &graph, &keys, reverse);
        assert!(samples.iter().all(|s| s.rounds == 2 && s.events == 4 && s.hits == [0, 0]));
    }
}

#[test]
fn underfunded_growth_discards_all_lag_state_and_preserves_the_bag() {
    let graph = Triples::new(&[[1, 8, 2]]);
    let input: Vec<Row> = (1..=257).chain([1, 1]).enumerate()
        .map(|(i, x)| vec![TermId(x), TermId(x + 1), TermId(1000 + i as u64)]).collect();
    let keep = vec![input[0].clone(), input[257].clone(), input[258].clone()];
    let bytes = (input.len() * (size_of::<Row>() + 3 * size_of::<TermId>())) as u64;
    for reverse in [false, true] {
        let cfg = options(Mode::Deferred(Fence { reverse, degree: true }));
        let mut reference = Crj::new(&graph, link(false, false), &cfg, None, bytes, None).unwrap();
        reference.filter(&mut input.clone(), (0, 1)).unwrap();
        let peak = reference.space.peak();
        for limit in [peak - 1, peak] {
            let budget = MemoryBudget::new(limit);
            let mut rows = input.clone();
            let batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
            assert_eq!(batch.replay(&mut rows, (0, 1), bytes), limit == peak);
            assert_eq!(&rows, if limit == peak { &keep } else { &input });
            assert_eq!(budget.used(), 0);
        }
    }
}
