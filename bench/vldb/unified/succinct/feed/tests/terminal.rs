//! Build the two ordered feeds independently, including duplicates.
//! Verify all orders and reverse-owner paths against canonical triples.
use super::*;

fn archive(rows: &[Triple], mode: Option<Terminal>) -> (Vec<u8>, Receipt) {
    let mut input = rows.to_vec();
    input.extend_from_slice(rows);
    let (pos, spo) = tapes(input, Pos::Physical);
    let mut builder = Builder::new(rows.len(), rows.len()).unwrap();
    builder.terminal = mode;
    let mut words = vec![];
    let bill = builder
        .write(
            64 << 20,
            Pos::Physical,
            || Ok(pos.as_slice()),
            || Ok(spo.as_slice()),
            &mut words,
        )
        .unwrap();
    (words, bill)
}

fn verify(index: &Relation, rows: &[Triple]) {
    for order in ORDERS {
        let mut sorted = rows.to_vec();
        sorted.sort_unstable_by_key(|t| order.map(|j| t[j]));
        let mut w = Work::default();
        for i in [0, sorted.len() / 3, sorted.len() / 2, sorted.len() - 1] {
            let probe = order.map(|j| sorted[i][j]);
            for k in 0..=3 {
                let prefix = &probe[..k];
                let mut expected: Vec<_> = sorted
                    .iter()
                    .copied()
                    .filter(|t| order.map(|j| t[j]).starts_with(prefix))
                    .collect();
                assert_eq!(index.count(order, prefix, &mut w), expected.len() as u64);
                assert_eq!(
                    index.seek(order, prefix, 0, &mut w),
                    expected.first().copied()
                );
                if k < 3 {
                    let lo = probe[k];
                    expected.retain(|t| t[order[k]] >= lo);
                    assert_eq!(
                        index.seek(order, prefix, lo, &mut w),
                        expected.first().copied()
                    );
                    for hi in [None, Some(lo), lo.checked_add(19)] {
                        let mut got = vec![];
                        index.visit(order, prefix, lo, hi, &mut w, &mut |row| {
                            got.push(row);
                            got.len() < 7
                        });
                        let wanted: Vec<_> = expected
                            .iter()
                            .copied()
                            .filter(|t| hi.is_none_or(|h| t[order[k]] < h))
                            .take(7)
                            .collect();
                        assert_eq!(got, wanted, "{order:?} {prefix:?} {lo} {hi:?}");
                    }
                }
            }
        }
        let mut observed = vec![];
        index.visit(order, &[], 0, None, &mut w, &mut |row| {
            observed.push(row);
            true
        });
        assert_eq!(observed, sorted);
        for i in [0, 1, rows.len() / 2, rows.len() - 1] {
            let key = |v: Triple| (order, [v[order[0]], v[order[1]]]);
            let a = key(sorted[0]);
            let b = key(sorted[i]);
            let ids = |g| {
                sorted
                    .iter()
                    .copied()
                    .filter(|&t| key(t) == g)
                    .map(|t| t[order[2]])
                    .collect::<std::collections::BTreeSet<_>>()
            };
            let expected: Vec<_> = ids(a).intersection(&ids(b)).copied().collect();
            assert_eq!(index.intersect_count(a, b, &mut w), expected.len() as u64);
            let mut got = vec![];
            index.intersect(a, b, &mut w, &mut |x| {
                got.push(x);
                true
            });
            assert_eq!(got, expected);
        }
    }
}

fn material(k: u64) -> Vec<Triple> {
    (0..7)
        .flat_map(|i| {
            (0..k)
                .filter(move |j| i == 0 || (17 * i + 83 * j) % 11 < 3)
                .map(move |j| {
                    [
                        if i == 6 { u64::MAX } else { i * 5 },
                        i % 3,
                        if j == k - 1 { u64::MAX } else { j * 91 },
                    ]
                })
        })
        .collect()
}

#[test]
fn all_six_orders_survive_partial_periods_shared_high_labels_and_early_stops() {
    for k in [3, 5, 13, 33, 69, 73, 129, 143, 257] {
        let rows = material(k);
        for mode in [Terminal::First, Terminal::Last, Terminal::Force] {
            let (words, bill) = archive(&rows, Some(mode));
            assert!(bill.clipped && !bill.projected);
            assert_eq!(&words[..8], b"TLSUCC22");
            let index =
                Relation::open_reader(&mut words.as_slice(), words.len(), 64 << 20).unwrap();
            let mut packed = vec![];
            index.write(&mut packed).unwrap();
            assert_eq!(packed, words);
            assert_eq!(index.size(), bill.size);
            verify(&index, &rows);
            let direct = Relation::open(&words).unwrap();
            assert_eq!(direct.size(), bill.size);
        }
    }
}

#[test]
fn pricing_includes_headers_and_reverts_to_unchanged_ternary_images() {
    let cases = [
        material(7),
        material(256),
        material(33),
        (0..587).map(|i| [i, 0, i]).collect::<Vec<_>>(),
    ];
    let mut selected = 0;
    for rows in &cases {
        let (old, _) = archive(rows, None);
        let (forced, raw) = archive(rows, Some(Terminal::Force));
        let (priced, bill) = archive(rows, Some(Terminal::Price));
        let win = raw.clipped && forced.len() < old.len();
        assert_eq!(bill.clipped, win);
        assert_eq!(priced, if win { forced } else { old });
        selected += usize::from(win);
    }
    assert!(selected > 0 && selected < cases.len());
}

#[test]
fn projected_and_clipped_orders_intersect_and_reopen_with_both_markers() {
    for k in [129, 143, 163, 257, 311, 513] {
        let rows = material(k);
        let (mixed, receipt) = archive(&rows, Some(Terminal::Project));
        assert!(receipt.projected && receipt.clipped);
        assert_eq!(&mixed[..8], b"TLSUCC23");
        let index = Relation::open_reader(&mut mixed.as_slice(), mixed.len(), 64 << 20).unwrap();
        let mut packed = vec![];
        index.write(&mut packed).unwrap();
        assert_eq!(packed, mixed);
        assert_eq!(index.size(), receipt.size);
        verify(&index, &rows);
        let direct = Relation::open(&mixed).unwrap();
        assert_eq!(direct.size(), receipt.size);
    }
}

#[test]
fn composition_replaces_previous_winner_only_for_a_strict_improvement() {
    for k in [3, 5, 99, 128, 129, 143, 163, 257, 311, 512, 513, 8193] {
        let rows = material(k);
        let (old, _) = archive(&rows, Some(Terminal::Price));
        let (forced, _) = archive(&rows, Some(Terminal::Project));
        let (composed, _) = archive(&rows, Some(Terminal::Compose));
        assert_eq!(
            composed,
            if forced.len() < old.len() {
                forced
            } else {
                old
            }
        );
    }
}

#[test]
fn singleton_packets_recover_the_zero_depth_and_highly_projected_cases() {
    for (k, stride) in [(1025, 1025), (1040, 65), (4160, 65), (16640, 67)] {
        let mut rows = (0..k).map(|x| [x % stride, 0, x]).collect::<Vec<_>>();
        rows.sort_unstable();
        let (prior, _) = archive(&rows, Some(Terminal::Compose));
        let (data, bill) = archive(&rows, Some(Terminal::Singleton));
        assert!(
            bill.clipped && bill.projected && bill.singleton,
            "{k} {stride} {bill:?}"
        );
        assert_eq!(&data[..8], b"TLSUCC24");
        assert!(data.len() < prior.len());
        let index = Relation::open_reader(&mut data.as_slice(), data.len(), 64 << 20).unwrap();
        assert_eq!(index.size(), bill.size);
        let mut packed = vec![];
        index.write(&mut packed).unwrap();
        assert_eq!(packed, data);
        verify(&index, &rows);
        assert_eq!(Relation::open(&data).unwrap().size(), bill.size);
    }
}

#[test]
fn duplicate_objects_within_a_projected_bucket_require_explicit_starts() {
    let mut binary = (0..16640).map(|x| [x % 64, 0, x]).collect::<Vec<_>>();
    binary.sort_unstable();
    let (data, bill) = archive(&binary, Some(Terminal::Singleton));
    assert!(!bill.singleton);
    assert_eq!(data, archive(&binary, Some(Terminal::Compose)).0);
    for k in [3, 5, 64, 129, 257, 313, 513, 1025] {
        let rows = material(k);
        let (prior, _) = archive(&rows, Some(Terminal::Compose));
        let (data, bill) = archive(&rows, Some(Terminal::Singleton));
        assert!(!bill.singleton);
        assert_eq!(data, prior);
    }
}
