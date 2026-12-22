use super::*;

fn compare(p: &[u64], trace: &[Probe], repeats: u32, exhaustive: bool) {
    let mut col = Column::new(p);
    let table = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    let mut expected = None;
    for mode in [
        Mode::Posting,
        Mode::Subject,
        Mode::Independent,
        Mode::Tagged,
        Mode::Best,
    ] {
        let job = Batch {
            trace,
            repeats,
            mode,
        };
        let result = job.execute(&table, &mut state, &mut col).unwrap();
        assert_eq!(state.layout, Orientation::Posting);
        assert!(col == Column::new(p));
        assert!(result.cost.tagged <= result.cost.independent);
        let prices = [result.cost.posting, result.cost.subject, result.cost.tagged];
        assert_eq!(prices, *expected.get_or_insert(prices));
        if mode == Mode::Best {
            assert_eq!(result.applied, *prices.iter().min().unwrap());
        }
    }
    if !exhaustive {
        return;
    }
    let probe = Batch {
        trace,
        repeats,
        mode: Mode::Tagged,
    };
    let mut outputs = Outcome::default();
    let selectors = probe.plan(&table, &col, &mut outputs).unwrap();
    let mut low = u64::MAX;
    let mut intersection = vec![u64::MAX; selectors.len()];
    for pattern in 0usize..1 << outputs.planning.groups {
        let mut count = 0;
        let mut mask = vec![0u64; selectors.len()];
        let forward = table.change(&mut state, &mut col, Orientation::Even, |owner| {
            count += 1;
            let active = pattern & (1 << (count - 1)) != 0;
            if active {
                mask[owner / 64] |= bit(owner);
            }
            active
        });
        let reads = probe.visit(&table, &state, &col).unwrap();
        let back = table.orient(&mut state, &mut col, Orientation::Posting);
        let value = movement(&forward) + movement(&back) + reads + 8 * count;
        if value < low {
            low = value;
            intersection = mask;
        } else if value == low {
            for (a, b) in intersection.iter_mut().zip(mask) {
                *a &= b;
            }
        }
    }
    assert_eq!(low, outputs.cost.tagged);
    assert_eq!(intersection, selectors);
}

fn trace(p: &[u64], seed: usize) -> Vec<Probe> {
    let mut requests = Vec::new();
    for (i, &j) in p.iter().enumerate() {
        let (x, y) = (i as u32, j as u32);
        if (i + seed) % 3 != 2 {
            requests.push(Probe {
                source: x,
                expected: y,
                backward: false,
            });
        }
        if !(j as usize * 11 + seed).is_multiple_of(5) {
            requests.push(Probe {
                source: y,
                expected: x,
                backward: true,
            });
        }
    }
    requests.reverse();
    requests
}

#[test]
fn complete_cost_and_minimal_tags_for_arbitrary_traces() {
    let mut seed = 17u64;
    for n in 1..=193 {
        let mut p = (0..n as u64).collect::<Vec<_>>();
        for i in 1..n {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
            p.swap(i, seed as usize % (i + 1));
        }
        for repeat in [1, 5, 19] {
            compare(&p, &trace(&p, repeat), repeat as u32, n <= 32);
        }
    }
}

#[test]
fn every_anchor_tail_has_independent_incoming_and_outgoing_prices() {
    for n in 1..=129 {
        let p = (0..n).map(|i| ((i + 1) % n) as u64).collect::<Vec<_>>();
        compare(&p, &trace(&p, n), 3, true);
    }
}

#[test]
fn wrong_answers_restore_and_bad_modes_fail_before_switching() {
    let p = (0..33).map(|i| ((i + 1) % 33) as u64).collect::<Vec<_>>();
    let mut col = Column::new(&p);
    let index = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    for (slot, expected, repeats) in [(0, 13, 1), (99, 1, 1), (0, 1, 0)] {
        let trace = [Probe {
            source: slot,
            expected,
            backward: false,
        }];
        let batch = Batch {
            trace: &trace,
            repeats,
            mode: Mode::Tagged,
        };
        assert!(batch.execute(&index, &mut state, &mut col).is_err());
        assert_eq!(state.layout, Orientation::Posting);
        assert!(col == Column::new(&p));
    }
}
