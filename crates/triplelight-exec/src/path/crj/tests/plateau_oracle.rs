//! These expected bags and counts are from the independent 18-edge oracle.
use super::protocol::Plateau;
use super::*;

fn fixture() -> Triples {
    // Preserve term order, keep the predicate at 8 for link(), avoid UNBOUND.
    let edges = [
        (1, 2),
        (4, 5),
        (1, 7),
        (2, 8),
        (7, 9),
        (5, 5),
        (5, 11),
        (5, 12),
        (13, 14),
        (5, 14),
        (1, 5),
        (4, 16),
        (16, 7),
        (14, 9),
        (20, 5),
        (20, 7),
        (30, 5),
        (40, 5),
    ]
    .map(|(s, t)| [100 + s, 8, 100 + t]);
    Triples::new(&edges)
}

fn bindings(input: &[(u64, u64)], inverse: bool) -> Vec<Row> {
    input
        .iter()
        .map(|&(s, t)| {
            let (x, y) = if inverse { (t, s) } else { (s, t) };
            vec![TermId(100 + x), TermId(100 + y)]
        })
        .collect()
}

#[test]
fn five_aliases_preserve_the_bag_at_each_price_and_refuse_transactionally() {
    let graph = fixture();
    for inverse in [false, true] {
        let input = bindings(
            &[(5, 11), (30, 16), (40, 7), (20, 8), (4, 9), (4, 9)],
            inverse,
        );
        let accepted = bindings(&[(5, 11), (4, 9), (4, 9)], inverse);
        for (meeting, cutoff, counters) in [
            (false, Plateau::Two, [14, 1, 22, 8, 7]),
            (false, Plateau::Four, [4, 0, 6, 2, 1]),
            (false, Plateau::All, [1, 0, 2, 1, 0]),
            (true, Plateau::Two, [9, 1, 16, 7, 6]),
            (true, Plateau::Four, [3, 0, 5, 2, 1]),
            (true, Plateau::All, [1, 0, 2, 1, 0]),
        ] {
            let cfg = options(Mode::Plateau { meeting, cutoff });
            let mut batch = Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
            let mut rows = input.clone();
            batch.filter(&mut rows, (0, 1)).unwrap();
            assert_eq!(rows, accepted);
            assert_eq!(batch.meter.saturation_counts(), counters);
            let peak = batch.space.peak();
            drop(batch);
            // Includes forced 1-byte and 64-byte refusals with no partial commit.
            // Follow shrinking successful peaks to the adjacent pass/fail budgets.
            replay_boundary(&graph, &cfg, inverse, &input, &accepted, peak);
        }
    }
}

#[test]
fn both_untouched_heads_deliver_on_one_zero_tick_tie() {
    let graph = fixture();
    let cfg = options(Mode::Plateau {
        meeting: false,
        cutoff: Plateau::Two,
    });
    for inverse in [false, true] {
        let input = bindings(&[(30, 11), (40, 12), (5, 5), (5, 5)], inverse);
        for zero in [false, true] {
            let mut batch = Crj::new(&graph, link(inverse, zero), &cfg, None, 0, None).unwrap();
            let mut rows = input.clone();
            batch.filter(&mut rows, (0, 1)).unwrap();
            assert_eq!(rows, input);
            let [_, free, _, _, _, _, ticks] = batch.meter.clock_counts();
            assert_eq!(ticks, if inverse { 551434 } else { 513044 });
            assert_eq!(free, u64::from(!zero));
            let expected = if zero {
                [4, 0, 4, 0, 0]
            } else {
                [4, 0, 6, 2, 2]
            };
            assert_eq!(batch.meter.saturation_counts(), expected);
        }
    }
}

#[test]
fn self_reachability_requires_a_positive_arrival_for_plus() {
    let graph = fixture();
    for inverse in [false, true] {
        let input = bindings(&[(30, 30), (8, 8), (5, 5), (30, 30)], inverse);
        for meeting in [false, true] {
            let cfg = options(Mode::Plateau {
                meeting,
                cutoff: Plateau::All,
            });
            for zero in [false, true] {
                let mut batch = Crj::new(&graph, link(inverse, zero), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                batch.filter(&mut rows, (0, 1)).unwrap();
                if zero {
                    assert_eq!(rows, input);
                    assert_eq!(batch.meter.work(), (0, 0, 0, 0));
                } else {
                    assert_eq!(rows, bindings(&[(5, 5)], inverse));
                    assert_eq!(batch.meter.work(), (6, 3, 6, 4));
                }
            }
        }
    }
}

#[test]
fn extra_delivery_already_paid_before_parking() {
    let graph = fixture();
    let cfg = options(Mode::Plateau {
        meeting: false,
        cutoff: Plateau::Two,
    });
    for inverse in [false, true] {
        let mut input = bindings(&[(5, 5), (4, 11), (30, 16), (4, 14)], inverse);
        let mut batch = Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
        batch.filter(&mut input, (0, 1)).unwrap();
        assert_eq!(input, bindings(&[(5, 5), (4, 11), (4, 14)], inverse));
        // On bid 11 the third copy consumes the cached reply at zero
        // cost. Its 27,146 earlier ticks exclude it from untouched.
        assert_eq!(batch.meter.saturation_counts(), [3, 1, 4, 0, 1]);
    }
}
