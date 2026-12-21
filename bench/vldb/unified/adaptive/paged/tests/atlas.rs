use super::*;
use crate::paged::atlas::{Envelope, Header};

fn coded(rows: &[Triple], k: usize, plan: Plan, h: usize) -> Vec<u8> {
    let mut image = Vec::new();
    let size = grouped(rows.iter().copied().map(Ok), &mut image, k, plan, h).unwrap();
    assert_eq!(size.replicas, 0);
    assert_eq!(
        size.payload + size.navigation + size.framing,
        image.len() as u64
    );
    let (base, _) = packed(rows, k, Some(plan));
    assert!(image.len() <= base.len());
    image
}

fn read(
    image: &[u8],
    query: Query<'_>,
    batch: usize,
    stop: usize,
) -> io::Result<(Vec<Triple>, Traffic)> {
    let mut t = Traffic::default();
    let mut a = Archive::open(Cursor::new(image), &mut t)?;
    let mut got = Vec::new();
    a.buffered(query, batch, &mut t, &mut |r| {
        got.push(r);
        got.len() < stop
    })?;
    Ok((got, t))
}

#[test]
fn owner_round_trip_all_residual_widths_and_tied_extrema() {
    for n in [1usize, 2, 3, 16, 63, 64] {
        for width in 0..64u32 {
            let sets: Vec<_> = (0..n)
                .map(|i| {
                    let mut labels = vec![0, 1, 2, 1 << width];
                    if width > 8 {
                        labels.push(i as u64 + 7)
                    }
                    labels.sort_unstable();
                    labels.dedup();
                    labels
                })
                .collect();
            let mut e = Envelope::default();
            let corners: Vec<_> = sets
                .iter()
                .map(|s| {
                    let (lo, hi) = (s[0], *s.last().unwrap());
                    e.push(lo, hi);
                    Entry {
                        low: [lo, 1, 0],
                        high: [hi, 1, 0],
                        bytes: 1,
                    }
                })
                .collect();
            let raw = e
                .encode(&sets.iter().map(Vec::as_slice).collect::<Vec<_>>())
                .unwrap();
            assert_eq!(raw.len(), e.bytes(sets.iter().map(Vec::len).sum()).unwrap());
            assert_eq!(
                crate::paged::atlas::decode(&corners, 0, &raw, 5).unwrap(),
                sets
            );
        }
    }
    for n in [1, 64] {
        for axis in [0, 2] {
            let h = Header {
                axis,
                strips: n,
                bytes: 100,
            };
            let tagged = Header::join(Some(h), 499).unwrap();
            assert_eq!(Header::physical(tagged).unwrap(), 599);
            let d = Header::split(tagged).unwrap().0.unwrap();
            assert_eq!((d.axis, d.strips, d.bytes), (axis, n, 100));
        }
    }
    assert!(Header::join(None, 1 << 32).is_err());
}

#[test]
fn pooled_subjects_and_ordinal_objects_preserve_ranges_split_cursors_and_extreme_ids() {
    for axis in [0, 2] {
        let mut rows = Vec::new();
        for s in 0..128u64 {
            for o in 0..2 {
                let label = if s == 127 { u64::MAX } else { s * 31 };
                rows.push(if axis == 0 {
                    [label, 0, o]
                } else {
                    [o, o, label]
                });
            }
        }
        rows.sort_unstable();
        let data = coded(&rows, 128, Plan::Known(rows.len() as u64), 64);
        let dir = data.len() - FOOTER - CHECK - 2 * DESCRIPTOR;
        let (header, _) = Header::split(read_word(&data[dir..])).unwrap();
        let first = header.unwrap();
        assert_eq!(first.axis, axis);
        assert!(first.strips >= 2);
        let mut damaged = data.clone();
        damaged[first.bytes / 2] ^= 8;
        let full = Query::new(ORDERS[0], &[], 0, None).unwrap();
        assert!(read(&damaged, full, 128, usize::MAX).is_err());
        let absent = [17, 0];
        let order = if axis == 0 { ORDERS[0] } else { ORDERS[5] };
        let missing = Query::new(order, &absent, 0, None).unwrap();
        let (empty, t) = read(&data, missing, 128, usize::MAX).unwrap();
        assert!(empty.is_empty());
        assert_eq!(t.leaves, 0);
        assert!(t.schedule.projection.rejected > 0);
        for order in ORDERS {
            let mut want = rows.clone();
            want.sort_unstable_by_key(|r| order.map(|i| r[i]));
            for batch in [3, 128] {
                let q = Query::new(order, &[], 0, None).unwrap();
                let (got, t) = read(&data, q, batch, usize::MAX).unwrap();
                assert_eq!(got, want);
                assert_eq!(
                    t.directory + t.images,
                    data.len() as u64 + t.schedule.repeated_bytes
                );
                assert!(t.schedule.projection.pages > 0 && t.schedule.projection.peak > 0);
                let (early, _) = read(&data, q, batch, 7).unwrap();
                assert_eq!(early, want[..7]);
            }
            for key in [rows[0], rows[128], *rows.last().unwrap(), [1, 0, 1]] {
                let key = order.map(|i| key[i]);
                for n in 0..=3 {
                    for (lo, hi) in [(0, None), (1, Some(94)), (u64::MAX, None), (99, Some(0))] {
                        let prefix = &key[..n];
                        let q = Query::new(order, prefix, lo, hi).unwrap();
                        let (got, _) = read(&data, q, 17, usize::MAX).unwrap();
                        let expected: Vec<_> = want
                            .iter()
                            .copied()
                            .filter(|r| {
                                let k = order.map(|i| r[i]);
                                &k[..n] == prefix
                                    && (n == 3 || k[n] >= lo && hi.is_none_or(|x| k[n] < x))
                            })
                            .collect();
                        assert_eq!(got, expected, "{axis} {order:?} {prefix:?} {lo} {hi:?}");
                    }
                }
            }
        }
    }
}

#[test]
fn one_owner_control_mixed_pages_doubling_and_short_final_leaf() {
    let rows: Vec<_> = (0..5217)
        .map(|i| [i * 731, if i < 700 { i % 37 } else { 0 }, i % 141])
        .collect();
    for n in [0, 1, 61, 62, 63, 64 * 62, 64 * 62 + 1, 5217] {
        for plan in [Plan::Known(n as u64), Plan::Online] {
            let rows = &rows[..n];
            let single = coded(rows, 62, plan, 1);
            let joint = coded(rows, 62, plan, 64);
            assert!(joint.len() <= single.len());
            for order in ORDERS {
                let mut sorted = rows.to_vec();
                sorted.sort_unstable_by_key(|r| order.map(|i| r[i]));
                let q = Query::new(order, &[], 0, None).unwrap();
                for data in [&single, &joint] {
                    let (actual, t) = read(data, q, 62, usize::MAX).unwrap();
                    assert_eq!(actual, sorted);
                    assert_eq!(t.directory + t.images, data.len() as u64);
                }
            }
        }
    }
    for wrong in [[rows[0], rows[0]], [rows[1], rows[0]]] {
        assert!(grouped(
            wrong.into_iter().map(Ok),
            &mut Vec::new(),
            1,
            Plan::Online,
            64
        )
        .is_err());
    }
}
