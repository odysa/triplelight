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
        let input: Vec<Row> = (1..=n)
            .chain([1, n])
            .map(|s| vec![TermId(s), TermId(900)])
            .collect();
        for inverse in [false, true] {
            let edges: Vec<_> = (1..=n)
                .map(|s| (s, 200))
                .chain((201..=220).map(|t| (200, t)))
                .chain((300..=650).map(|s| (s, 900)))
                .map(|(s, t)| if inverse { [t, 8, s] } else { [s, 8, t] })
                .collect();
            let graph = Triples::new(&edges);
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
