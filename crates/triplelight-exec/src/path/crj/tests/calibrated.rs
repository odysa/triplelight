use super::protocol::Calibration;
use super::*;

pub(super) fn modes() -> impl Iterator<Item = Mode> {
    [
        Calibration::Linear,
        Calibration::Endpoint,
        Calibration::Subadditive,
    ]
    .into_iter()
    .flat_map(|rule| [false, true].map(move |meeting| Mode::Calibrated { meeting, rule }))
}

fn fan(n: u64, inverse: bool) -> (Triples, Vec<Row>) {
    let input: Vec<Row> = (1..=n)
        .chain([1, n])
        .map(|s| vec![TermId(s), TermId(900)])
        .collect();
    let edges: Vec<_> = (1..=n)
        .map(|s| (s, 200))
        .chain((201..=220).map(|t| (200, t)))
        .chain((300..=650).map(|s| (s, 900)))
        .map(|(s, t)| if inverse { [t, 8, s] } else { [s, 8, t] })
        .collect();
    (Triples::new(&edges), input)
}

#[test]
fn disconnected_fan_has_a_closed_form_clock_and_transactional_refusals() {
    // Per forward root: edge and end, 20 leaves and an end at the hub,
    // 20 leaf ends. Only the first two positions are root-specific.
    // One long reverse adjacency cannot finish. If a repeat costs p and
    // a fresh position costs p+c, reverse deliveries must equal
    // U + floor((E-U)*p/(p+c)), E=43n, U=41+2n. Count ties at integral
    // multiples of p+c along the same cumulative forward price.
    for (n, endpoint, subadditive) in [
        (1, (43, 43), (43, 43)),
        (2, (68, 45), (68, 45)),
        (3, (88, 86), (88, 86)),
        (4, (102, 45), (99, 45)),
        (6, (126, 45), (121, 115)),
    ] {
        for inverse in [false, true] {
            let (graph, input) = fan(n, inverse);
            for mode in modes() {
                let Mode::Calibrated { rule, .. } = mode else {
                    unreachable!()
                };
                let (reverse, ties) = match rule {
                    Calibration::Linear => (43 * n, 43 * n),
                    Calibration::Endpoint => endpoint,
                    Calibration::Subadditive => subadditive,
                };
                let events = 43 * n + reverse;
                let cells = 41 + 2 * n + reverse;
                let cfg = options(mode);
                let mut batch =
                    Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                batch.filter(&mut rows, (0, 1)).unwrap();
                assert!(rows.is_empty());
                assert_eq!(batch.searches.counts(), (n as usize, 1));
                assert_eq!(
                    batch.meter.work(),
                    (events, events - ties, cells, 21 * n + reverse),
                    "{mode:?} n={n}"
                );
                assert_eq!(batch.meter.purchases(), (cells, 20 + n + reverse));
                if n == 4 {
                    replay_boundary(&graph, &cfg, inverse, &input, &[], batch.space.peak());
                }
            }
        }
    }
}

#[test]
fn integer_clock_serves_fan_repeats_and_rolls_back_before_replay() {
    // Separate list replay of the integer reference with Q=65,536.
    // Width, reverse deliveries, ties, free rounds, activations, steps, ticks.
    for (n, reverse, ties, free, active, steps, ticks) in [
        (1, 43, 43, 0, 0, 43, 2_818_048),
        (2, 61, 45, 0, 41, 102, 4_062_106),
        (3, 77, 45, 0, 41, 161, 5_047_208),
        (4, 90, 88, 41, 41, 174, 5_898_240),
        (9, 141, 53, 82, 41, 475, 9_240_576),
        (16, 196, 178, 123, 41, 706, 12_845_056),
    ] {
        for inverse in [false, true] {
            let (graph, input) = fan(n, inverse);
            for meeting in [false, true] {
                let mode = Mode::Concave { meeting };
                let events = 43 * n + reverse;
                let cells = 41 + 2 * n + reverse;
                let cfg = options(mode);
                let mut batch =
                    Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                batch.filter(&mut rows, (0, 1)).unwrap();
                assert!(rows.is_empty());
                assert_eq!(batch.searches.counts(), (n as usize, 1));
                assert_eq!(
                    batch.meter.work(),
                    (events, events - ties, cells, 21 * n + reverse),
                    "{mode:?} n={n}"
                );
                assert_eq!(batch.meter.purchases(), (cells, 20 + n + reverse));
                let [t, z, _, bytes, a, s, dt] = batch.meter.clock_counts();
                assert!(bytes > 0 && bytes <= batch.space.peak());
                assert_eq!((t, z, a, s, dt), (ties, free, active, steps, ticks));
                if n == 4 {
                    replay_boundary(&graph, &cfg, inverse, &input, &[], batch.space.peak());
                }
            }
        }
    }
}

#[test]
fn cached_delivery_remains_a_hit_on_late_refusal() {
    // In each 64-bit layout the 33rd forward discovery grows
    // the bank. That discovery replays the cached edge 200 -> 204.
    let rows: Vec<Row> = (1..=5).map(|s| vec![TermId(s), TermId(900)]).collect();
    let edges: Vec<_> = (1..=5)
        .map(|s| [s, 8, 200])
        .chain((201..=206).map(|t| [200, 8, t]))
        .chain((300..=650).map(|s| [s, 8, 900]))
        .collect();
    let graph = Triples::new(&edges);
    let cfg = options(Mode::Concave { meeting: false });
    let peak = {
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        let mut input = rows.clone();
        batch.filter(&mut input, (0, 1)).unwrap();
        assert!(input.is_empty());
        batch.space.peak()
    };
    // Limited frontiers can retry a refused doubling with smaller growth.
    let [refused, _] = replay_boundary(&graph, &cfg, false, &rows, &[], peak);
    let budget = MemoryBudget::new(refused);
    let mut batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
    let mut input = rows.clone();
    assert!(batch.filter(&mut input, (0, 1)).is_none());
    assert_eq!(rows, input);
    let (events, rounds, seeks, edges) = batch.meter.work();
    let (fresh, edge_reads) = batch.meter.purchases();
    // No key here ends at u64::MAX. Each new position needs one seek,
    // even if the requesting root later fails to append its discovery.
    assert_eq!(fresh, seeks);
    if cfg!(target_pointer_width = "64") {
        assert_eq!((events, rounds, seeks, edges), (105, 88, 62, 72));
        assert_eq!((fresh, edge_reads), (62, 50));
    }
    drop(batch);
    assert_eq!(budget.used(), 0);
}

#[test]
fn saturation_can_buy_a_previously_unread_edge() {
    use super::protocol::Plateau;

    // The two positive pairs consume different branches. The unresolved
    // cross pairs then compete for the last neighbor of vertex 5.
    let input: Vec<Row> = [(3, 8), (4, 9), (3, 9), (4, 8)]
        .map(|(s, t)| vec![TermId(s), TermId(t)])
        .into();
    for (meeting, branches, rounds, fresh, events, saturated) in [
        (false, &[(3, 6), (4, 7)][..], 32, 34, 41, 7),
        (
            true,
            &[(3, 15), (15, 6), (4, 16), (16, 7)][..],
            41,
            41,
            50,
            9,
        ),
    ] {
        for inverse in [false, true] {
            let edges: Vec<_> = [
                (3, 5),
                (4, 5),
                (5, 11),
                (5, 12),
                (5, 13),
                (5, 14),
                (6, 8),
                (7, 9),
                (10, 8),
                (10, 9),
                (1, 6),
                (2, 6),
                (1, 7),
            ]
            .into_iter()
            .chain(branches.iter().copied())
            .map(|(s, t)| if inverse { [t, 8, s] } else { [s, 8, t] })
            .collect();
            let graph = Triples::new(&edges);
            for cutoff in [Plateau::All, Plateau::Four, Plateau::Two] {
                let cfg = options(Mode::Plateau { meeting, cutoff });
                let mut batch =
                    Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                batch.filter(&mut rows, (0, 1)).unwrap();
                assert_eq!(rows, input[..2]);
                let (e, r, probes, _) = batch.meter.work();
                assert_eq!((e, r, probes), (events, rounds, fresh));
                assert_eq!(batch.meter.purchases().0, fresh);
                let [cap, first, delivered, untouched, excess] = batch.meter.saturation_counts();
                assert_eq!(excess, 0);
                assert_eq!([cap, first, delivered], [saturated, 1, saturated + 1]);
                assert!(untouched <= 1);
                replay_boundary(&graph, &cfg, inverse, &input, &rows, batch.space.peak());
            }
        }
    }
}
