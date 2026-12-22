use super::*;

fn drive(p: &[u64], profile: &[Mass], rent: u16, format: Format) -> Receipt {
    let mut col = Column::new(p);
    let index = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    let session = Forecast {
        format,
        profile,
        rent,
    }
    .install(&index, &mut state, &mut col)
    .unwrap();
    let mut charge = 0;
    for row in profile {
        let x = row.slot as usize;
        let mut f = Work::default();
        let mut b = Work::default();
        assert_eq!(index.outgoing(&state, &col, x, &mut f), p[x] as usize);
        let y = index.incoming(&state, &col, x, &mut b);
        assert_eq!(p[y] as usize, x);
        charge += u64::from(row.forward) * f.read_bytes + u64::from(row.inverse) * b.read_bytes;
    }
    for (i, &x) in p.iter().enumerate() {
        let mut w = Work::default();
        assert_eq!(index.outgoing(&state, &col, i, &mut w), x as usize);
        assert_eq!(index.incoming(&state, &col, x as usize, &mut w), i);
    }
    let last = index.orient(&mut state, &mut col, Orientation::Posting);
    if let Some(expected) = session.predicted {
        assert_eq!(
            expected,
            session.price(charge, &last),
            "n={} {format:?}",
            p.len()
        );
    }
    assert!(col == Column::new(p));
    session
}

#[test]
fn exact_profile_and_unseen_requests_over_boundary_crossings() {
    for n in [
        1, 2, 3, 16, 17, 31, 33, 47, 63, 64, 65, 127, 129, 257, 509, 513,
    ] {
        let p = (0..n).map(|i| ((i + 1) % n) as u64).collect::<Vec<_>>();
        let profile = (0..n as u32)
            .step_by(17)
            .map(|i| Mass {
                slot: i,
                forward: u32::from(i % 29 < 13) * 64,
                inverse: u32::from(i % 29 >= 16) * 32,
            })
            .collect::<Vec<_>>();
        for format in [
            Format::Posting,
            Format::Subject,
            Format::Dense,
            Format::Forest(0),
            Format::Forest(1),
            Format::Forest(3),
        ] {
            drive(&p, &profile, 3, format);
        }
    }
}

#[test]
fn full_candidate_enumeration_checks_unfavorable_labels_and_direction_clocks() {
    for n in [2usize, 3, 16, 17, 31, 33, 47, 63, 65, 97, 113] {
        let p = (0..n).map(|i| ((i + 1) % n) as u64).collect::<Vec<_>>();
        let mut col = Column::new(&p);
        let index = Shortcuts::build(&col).unwrap();
        let mut state = State::default();
        let groups = n.div_ceil(16);
        for rent in [0, 81, 65535] {
            for format in [Format::Dense, Format::Forest(0), Format::Forest(2)] {
                let profile = (0..n as u32)
                    .step_by(4)
                    .map(|i| Mass {
                        slot: i,
                        forward: 2 * u32::from(i % 23 < 6),
                        inverse: 8 * u32::from(i % 37 > 10),
                    })
                    .collect::<Vec<_>>();
                let spec = Forecast {
                    format,
                    profile: &profile,
                    rent,
                };
                let mut bill = Receipt::default();
                let tags = spec.plan(&index, &col, &mut bill).unwrap();
                let mut best = u64::MAX;
                let mut least = usize::MAX;
                for selected in 0..1usize << groups {
                    let mut observed = Receipt {
                        rent,
                        ..Default::default()
                    };
                    observed.first = index.change(&mut state, &mut col, Orientation::Even, |id| {
                        observed.selector += 8;
                        selected >> (id / 16) & 1 != 0
                    });
                    if let Some(shape) = format.shape(n).unwrap() {
                        observed.conversion = state.compress(shape);
                    }
                    observed.resident = state.bytes();
                    let mut reads = 0;
                    for q in &profile {
                        let i = q.slot as usize;
                        let (mut f, mut b) = (Work::default(), Work::default());
                        assert_eq!(index.outgoing(&state, &col, i, &mut f), p[i] as usize);
                        assert_eq!(index.incoming(&state, &col, i, &mut b), (i + n - 1) % n);
                        reads += f.read_bytes * u64::from(q.forward)
                            + b.read_bytes * u64::from(q.inverse);
                    }
                    let leave = index.orient(&mut state, &mut col, Orientation::Posting);
                    let cost = observed.price(reads, &leave);
                    if cost < best {
                        best = cost;
                        least = selected;
                    } else if cost == best {
                        least &= selected;
                    }
                }
                assert_eq!(bill.predicted, Some(best));
                for i in 0..groups {
                    let x = i * 16;
                    assert_eq!(tags[x / 64] & bit(x) != 0, least >> i & 1 != 0);
                }
                assert!(col == Column::new(&p));
            }
        }
    }
}

#[test]
fn refusals_precede_mutation_and_zero_weight_rows_do_not_activate() {
    let p = (0..65).map(|i| (i + 1) % 65).collect::<Vec<u64>>();
    let mut col = Column::new(&p);
    let index = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    for profile in [
        vec![Mass {
            slot: 65,
            ..Default::default()
        }],
        vec![
            Mass {
                forward: u32::MAX,
                ..Default::default()
            },
            Mass {
                inverse: 1,
                ..Default::default()
            },
        ],
    ] {
        for format in [
            Format::Posting,
            Format::Subject,
            Format::Dense,
            Format::Forest(1),
        ] {
            let session = Forecast {
                format,
                profile: &profile,
                rent: 0,
            };
            assert!(session.install(&index, &mut state, &mut col).is_err());
            assert_eq!(state.layout(), Orientation::Posting);
            assert!(col == Column::new(&p));
        }
    }
    assert!(Forecast::workspace(Format::Forest(4), 65, 0).is_err());
    let out = drive(&p, &[Mass::default()], 0, Format::Forest(1));
    assert_eq!(out.planning.selected, 0);
    assert_eq!(out.conversion.records, 1);
    assert_eq!(out.resident, 4);
}
