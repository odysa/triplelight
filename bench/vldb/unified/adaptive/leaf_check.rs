//! Exact one-strip comparisons for the adaptive CLI and the shared adapter.
//! Only the verifier sorts a reference copy. It never supplies a query answer.
use crate::{
    adaptive::{Natural, OrderedRequest, Projection, Relation, RunOrder, Traversal},
    contract::{Index, Triple, Work, ORDERS},
};
use std::{collections::BTreeMap, io};

#[path = "diagnostics/sweep_check.rs"]
mod sweep_check;

fn mismatch() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "adaptive leaf disagrees with input",
    )
}

fn products(bytes: &[u8], rows: &[Triple]) -> io::Result<()> {
    use crate::adaptive::{Delivery, Exchange, Totals};
    let front = [0, 2].map(|side| {
        let mut masks = BTreeMap::new();
        for (i, row) in rows.iter().enumerate() {
            *masks.entry(row[side]).or_insert(0u64) |= 1u64 << (i % 64);
        }
        masks
    });
    let active = front
        .each_ref()
        .map(|side| side.values().fold(0, |m, x| m | x));
    let expected = [0, 1].map(|side| {
        let mut product = BTreeMap::new();
        for row in rows {
            *product.entry(row[2 - 2 * side]).or_insert(0u64) |= front[side][&row[2 * side]];
        }
        product
    });
    for plan in [
        Delivery::Events,
        Delivery::Segments,
        Delivery::Compact,
        Delivery::Funded,
        Delivery::Classes,
        Delivery::Lanes,
        Delivery::Cover,
    ] {
        let mut out = Default::default();
        let query = Exchange {
            plan,
            predicate: rows[0][1],
            front: &front,
            active,
            out: &mut out,
        };
        Relation::transmit(bytes, query, &mut Work::default(), &mut Totals::default())?;
        if out != expected {
            return Err(mismatch());
        }
    }
    Ok(())
}

fn check(bytes: &[u8], rows: &mut [Triple], work: &mut Work) -> io::Result<()> {
    products(bytes, rows)?;
    let p = rows[0][1];
    let expected = [0, 2].map(|field| {
        let mut degrees = BTreeMap::new();
        for row in rows.iter() {
            *degrees.entry(row[field]).or_insert(0u64) += 1;
        }
        degrees.into_iter().collect::<Vec<_>>()
    });
    let measured = Relation::natural_degrees(
        bytes,
        [Some((p, false)), Some((p, true))],
        work,
        &mut Natural::default(),
    )?;
    if measured != expected {
        return Err(mismatch());
    }
    use crate::adaptive::Grouping;
    for grouping in [Grouping::Histogram, Grouping::Static, Grouping::Adaptive] {
        let counts = Relation::natural_degrees(
            bytes,
            [Some((p, false)), Some((p, true))],
            &mut Work::default(),
            &mut Natural {
                grouping,
                ..Default::default()
            },
        )?;
        if counts != expected {
            return Err(mismatch());
        }
    }
    // Cross-check the ordinary reconstructed axes as well as the direct
    // occurrence reader. Charge only the original direct reader so that
    // added conformance paths leave the common accounting unchanged.
    let restored = Relation::open(bytes)?;
    let mut baseline = Work::default();
    let rectangle = restored.rectangle(p, &mut baseline).ok_or_else(mismatch)?;
    for (side, reference) in expected.iter().enumerate() {
        let mut degrees = Vec::new();
        rectangle.degrees(side == 1, &mut baseline, |key, n| degrees.push((key, n)));
        if &degrees != reference {
            return Err(mismatch());
        }
    }
    for order in ORDERS {
        rows.sort_unstable_by_key(|row| order.map(|i| row[i]));
        let pivot = rows.len() / 2;
        let after = order.map(|i| rows[pivot][i]);
        for (lower, skip) in [(None, 0), (Some(after), pivot + 1)] {
            let request = OrderedRequest::new(order, &[], 0, None, lower)?;
            for plan in [
                RunOrder::Stored,
                RunOrder::Rotated,
                RunOrder::Minimum,
                RunOrder::Forward,
                RunOrder::Physical,
            ] {
                let mut gold = rows[skip..].iter();
                let charge = if plan == RunOrder::Stored {
                    &mut *work
                } else {
                    &mut baseline
                };
                let mut traversal = Traversal {
                    order: plan,
                    ..Default::default()
                };
                let complete = request.visit(bytes, charge, &mut traversal, &mut |row| {
                    gold.next() == Some(&row)
                })?;
                if !complete || gold.next().is_some() {
                    return Err(mismatch());
                }
            }
        }
    }
    Ok(())
}

/// Check both owners and the unprojected image for each strict predicate
/// strip. Project labels independently so that an incorrect migration cannot
/// be hidden by decoding with the same wrong dictionary.
pub(super) fn verify(rows: &[Triple], limit: usize) -> io::Result<(usize, Work)> {
    if !(1..=256).contains(&limit) || rows.windows(2).any(|w| w[0] >= w[1]) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "need a strict set and limit in 1..=256",
        ));
    }
    let mut work = Work::default();
    if !sweep_check::verify(&rows[..limit.min(rows.len())]) {
        return Err(mismatch());
    }
    let mut count = 0;
    for run in rows.chunk_by(|a, b| a[1] == b[1]) {
        for strip in run.chunks(limit) {
            for side in [None, Some(0), Some(1)] {
                let proposal = Projection::prepare(strip, crate::adaptive::Strategy::Occurrences)
                    .ok_or_else(mismatch)?;
                let mut expected = strip.to_vec();
                if let Some(axis) = side {
                    let field = 2 * axis;
                    let mut labels: Vec<_> = strip.iter().map(|r| r[field]).collect();
                    labels.sort_unstable();
                    labels.dedup();
                    if proposal.offer(axis).0 != labels {
                        return Err(mismatch());
                    }
                    for r in &mut expected {
                        r[field] = labels.binary_search(&r[field]).map_err(|_| mismatch())? as u64;
                    }
                }
                let mut image = vec![];
                proposal.finish(side).write(&mut image)?;
                check(&image, &mut expected, &mut work)?;
            }
            count += 1;
        }
    }
    Ok((count, work))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_owner_directions_emit_exactly_the_admitted_physical_turns() {
        for flipped in [false, true] {
            let mut rows = Vec::new();
            for i in 0..32 {
                for (s, x) in [(0, 2), (1, 0), (1, 3), (2, 1)] {
                    let mut row = [3 * i + s, 13, (4 * i + x) * 65537];
                    if flipped {
                        row.swap(0, 2);
                    }
                    rows.push(row);
                }
            }
            rows.sort_unstable();
            let mut reference = vec![];
            Projection::prepare(&rows, crate::adaptive::Strategy::Occurrences)
                .unwrap()
                .finish(None)
                .write(&mut reference)
                .unwrap();
            for price in [0, 3, 4, 256] {
                let mut image = vec![];
                Projection::prepare(&rows, crate::adaptive::Strategy::Turned(price))
                    .unwrap()
                    .finish(None)
                    .write(&mut image)
                    .unwrap();
                assert_eq!(image.len(), reference.len());
                assert_eq!(image == reference, price <= 3);
                check(&image, &mut rows.clone(), &mut Work::default()).unwrap();
            }
        }
    }

    #[test]
    fn weighted_prefixes_change_only_the_selected_orientation() {
        use crate::adaptive::Strategy;
        for flipped in [false, true] {
            let mut rows = vec![];
            for i in 0..8 {
                for (r, c) in [(0, 1), (1, 0), (1, 1), (1, 2), (1, 3), (2, 2)] {
                    rows.push([(3 * i + r) * 65537, 13, (4 * i + c) * 257]);
                }
            }
            for i in 0..80 {
                rows.push([(24 + i) * 65537, 13, (32 + 67 * i % 80) * 257]);
            }
            if flipped {
                for row in &mut rows {
                    row.swap(0, 2);
                }
                rows.sort_unstable();
            }
            let encode = |prices, cyclic_only| {
                let mut image = vec![];
                Projection::prepare(
                    &rows,
                    Strategy::Prefixes {
                        prices,
                        cyclic_only,
                    },
                )
                .unwrap()
                .finish(None)
                .write(&mut image)
                .unwrap();
                check(&image, &mut rows.clone(), &mut Work::default()).unwrap();
                image
            };
            let mut prices = [1, 1, 1, 5];
            if flipped {
                prices.swap(2, 3);
            }
            let baseline = encode([0; 4], false);
            let cyclic = encode(prices, true);
            let candidate = encode(prices, false);
            assert_eq!(baseline.len(), candidate.len());
            assert_eq!(cyclic.len(), candidate.len());
            assert_ne!(cyclic, candidate);
            assert_ne!(baseline, candidate);
            prices.swap(2, 3);
            assert_eq!(baseline, encode(prices, false));
        }
    }

    #[test]
    fn word_rounding_can_select_a_different_exact_lookup_plan() {
        use crate::adaptive::{Coalescing, Policy, Strategy};
        let mut rows = vec![
            [0, 13, 514],
            [1 << 40, 13, 0],
            [1 << 40, 13, 257],
            [1 << 40, 13, 514],
            [2 << 40, 13, 0],
        ];
        rows.extend((0..25).map(|j| [(3 + j) << 40, 13, (3 + 7 * j % 25) * 257]));
        for flip in [false, true] {
            let mut counts = vec![];
            for mode in [
                Coalescing::AfterPlacement,
                Coalescing::Joint,
                Coalescing::Unpacked,
            ] {
                let mut prices = [0u16; 4];
                prices[usize::from(flip)] = 1;
                let strategy = Strategy::Coalesced {
                    prices,
                    fee: 1,
                    mode,
                };
                let policy = Policy {
                    strategy,
                    ..Default::default()
                };
                let mut repeated = rows.clone();
                repeated.extend_from_slice(&rows);
                repeated.sort_unstable();
                let relation = Relation::with_policy(&repeated, policy, |_, _, _| 1);
                let mut archive = vec![];
                relation.write(&mut archive).unwrap();
                check(&archive, &mut rows.clone(), &mut Work::default()).unwrap();
                let stat = relation.size();
                let mut inverse = crate::adaptive::Synthesis::default();
                Relation::restore(&archive, &mut Work::default(), &mut inverse).unwrap();
                counts.push((
                    archive.len(),
                    stat.navigation,
                    inverse.literals,
                    inverse.reorder_slots,
                ));
            }
            assert_eq!(counts[0].1, 0);
            assert_eq!(counts[1], (counts[0].0 - 4, 4, 29, 3));
            assert_eq!(counts[2], (counts[0].0, 0, 30, 3));
            assert_eq!(counts[0].3, 0);
            for row in &mut rows {
                row.swap(0, 2);
            }
            rows.sort_unstable();
        }
    }

    #[test]
    fn both_private_roles_support_every_order_and_preserve_the_control_bytes() {
        use crate::adaptive::{Compression, Policy, Strategy, Synthesis};
        let mut totals = [0; 3];
        for flip in [false, true] {
            for stride in [1u64, 33, 65537, 1 << 48] {
                for d in [2usize, 3, 7, 19, 35, 128, 256] {
                    let mut rows: Vec<_> = (0..256)
                        .map(|i| {
                            let key = if d == 128 {
                                if i < 128 {
                                    i / 2
                                } else {
                                    64 + i % 64
                                }
                            } else {
                                i % d
                            };
                            let subject = if d == 128 { i as u64 } else { (i as u64) << 48 };
                            let mut row = [subject, u64::MAX, ((key * 37) % d) as u64 * stride];
                            if flip {
                                row.swap(0, 2);
                            }
                            row
                        })
                        .collect();
                    rows.sort_unstable();
                    let encode = |policy| {
                        let strategy = Strategy::Minimum {
                            prices: [1; 4],
                            policy,
                        };
                        let spec = Policy {
                            strategy,
                            ..Default::default()
                        };
                        let index = Relation::with_policy(&rows, spec, |_, _, _| 1);
                        let mut image = vec![];
                        index.write(&mut image).unwrap();
                        image
                    };
                    let old = encode(Compression::MinBytes);
                    let labels = encode(Compression::PrivateLabels);
                    let events = encode(Compression::PrivateEvents);
                    let both = encode(Compression::PrivateBoth);
                    assert!(both.len() <= labels.len() && labels.len() <= old.len());
                    assert!(both.len() <= events.len() && events.len() <= old.len());
                    for (i, image) in [labels, events, both].iter().enumerate() {
                        check(image, &mut rows.clone(), &mut Work::default()).unwrap();
                        let mut bill = Synthesis::default();
                        let restored =
                            Relation::restore(image, &mut Work::default(), &mut bill).unwrap();
                        let mut copy = vec![];
                        restored.write(&mut copy).unwrap();
                        assert_eq!(&copy, image);
                        totals[i] += bill.local.fields;
                        if i == 0 {
                            assert_eq!(bill.local.keys, 0);
                        }
                        if i == 1 {
                            assert_eq!(bill.local.keys, bill.local.ids);
                        }
                    }
                }
            }
        }
        assert!(totals.into_iter().all(|n| n > 0));
    }

    #[test]
    fn repeated_labels_extreme_keys_and_fragment_boundaries() {
        let mut rows: Vec<_> = (0..130)
            .flat_map(|i| [[2 * i, 9, 0], [2 * i, 9, i + 1], [2 * i, 9, u64::MAX]])
            .collect();
        rows.push([u64::MAX, 2, 0]);
        assert_eq!(verify(&rows, 256).unwrap().0, 3);
        assert_eq!(verify(&rows, 121).unwrap().0, 5);
        assert!(verify(&rows, 0).is_err());
        assert!(verify(&rows, 257).is_err());
        rows.push(*rows.last().unwrap());
        assert!(verify(&rows, 256).is_err());
    }
}
