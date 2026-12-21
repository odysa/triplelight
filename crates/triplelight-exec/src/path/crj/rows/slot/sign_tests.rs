use super::*;

const RULES: [SignRule; 3] = [SignRule::Exact, SignRule::Twice, SignRule::Guard];

#[test]
fn a_rule_stops_iff_one_choice_is_safe_under_all_unseen_assignments() {
    for n in 1usize..=16 {
        for yes in 0..=n {
            for no in 0..=n - yes {
                let unobserved = n - yes - no;
                // Every unread distinct label represents at least one row.
                for unread in usize::from(unobserved != 0)..=unobserved {
                    for rule in RULES {
                        let valid = |complement: bool| {
                            (yes..=yes + unobserved).all(|p| {
                                let minority = p.min(n - p);
                                let marked = if complement { n - p } else { p };
                                match rule {
                                    SignRule::Exact => complement == (p > n / 2),
                                    SignRule::Twice => marked <= 2 * minority,
                                    SignRule::Guard => {
                                        marked <= 2 * minority && marked <= minority + unread
                                    }
                                }
                            })
                        };
                        let chosen = rule.decide(n, unread, [no, yes]);
                        assert_eq!(chosen.is_some(), valid(false) || valid(true));
                        if let Some(side) = chosen {
                            assert!(valid(side));
                        }
                    }
                }
            }
        }
    }
}

fn bag(weights: &[usize]) -> Vec<Row> {
    weights
        .iter()
        .enumerate()
        .flat_map(|(id, &weight)| {
            (0..weight).map(move |j| {
                vec![
                    TermId(id as u64 + 1),
                    TermId(u64::MAX - 1 - id as u64),
                    TermId(j as u64),
                ]
            })
        })
        .collect()
}

#[test]
fn guard_rejects_a_tight_double_that_costs_more_than_the_full_sweep() {
    // Four yes rows followed by five and three no rows. At k=1 the
    // unguarded certificate is tight. It saves two reads but adds four marks.
    let input = bag(&[4, 5, 3]);
    for (rule, expected) in RULES.into_iter().zip([(3, 4), (1, 8), (3, 4)]) {
        let mut rows = input.clone();
        let mut table = Table::new();
        let mut space = Space::new(None, 0, None).unwrap();
        {
            let mut loan = Loan::group(
                &mut rows,
                (0, 1),
                &mut table,
                &mut space,
                &mut Meter::default(),
                SlotMode::Prefix(rule),
            )
            .unwrap();
            for id in 0..3 {
                loan.table.commit(id, id == 0);
            }
            let choice = loan.choose(&space).unwrap();
            let marked = loan.mark(choice.complement, &space).unwrap();
            assert_eq!((choice.labels, marked), expected);
            loan.compact(choice.complement, &space);
        }
        assert_eq!(rows, input[..4]);
    }
}

#[test]
fn early_certainty_never_excuses_a_missing_proof_after_the_prefix() {
    for rule in RULES {
        for positive in [false, true] {
            let input = bag(&[32, 2, 1]);
            let mut rows = input.clone();
            let mut table = Table::new();
            let mut space = Space::new(None, 0, None).unwrap();
            {
                let mut loan = Loan::group(
                    &mut rows,
                    (0, 1),
                    &mut table,
                    &mut space,
                    &mut Meter::default(),
                    SlotMode::Prefix(rule),
                )
                .unwrap();
                loan.table.commit(0, positive);
                loan.table.commit(1, !positive);
                let choice = loan.choose(&space).unwrap();
                assert_eq!(choice.labels, 1);
                assert_eq!(choice.complement, positive);
                assert!(loan.mark(choice.complement, &space).is_none());
            }
            assert_eq!(rows, input);
        }
    }
}
