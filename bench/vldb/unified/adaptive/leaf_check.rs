//! Exact one-strip comparisons for the adaptive CLI and the shared adapter.
//! Only the verifier sorts a reference copy. It never supplies a query answer.
use crate::{
    adaptive::{Natural, OrderedRequest, Projection, Relation, RunOrder, Traversal},
    contract::{Index, Triple, Work, ORDERS},
};
use std::{collections::BTreeMap, io};

fn mismatch() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "adaptive leaf disagrees with input",
    )
}

fn check(bytes: &[u8], rows: &mut [Triple], work: &mut Work) -> io::Result<()> {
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
    let mut count = 0;
    for run in rows.chunk_by(|a, b| a[1] == b[1]) {
        for strip in run.chunks(limit) {
            for side in [None, Some(0), Some(1)] {
                let proposal = Projection::prepare(strip).ok_or_else(mismatch)?;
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
