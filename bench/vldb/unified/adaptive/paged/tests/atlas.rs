use super::*;
use crate::adaptive::RunOrder;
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
    reader(image, query, batch, stop, None)
}

fn reader(
    image: &[u8],
    query: Query<'_>,
    batch: usize,
    stop: usize,
    direct: Option<RunOrder>,
) -> io::Result<(Vec<Triple>, Traffic)> {
    let mut t = Traffic::default();
    t.schedule.traversal = direct.map(|order| crate::adaptive::Traversal {
        order,
        ..Default::default()
    });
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

fn later(rows: &[Triple], k: usize, plan: Plan, price: Option<usize>) -> Vec<u8> {
    let mut bytes = Vec::new();
    let size = deferred(
        rows.iter().copied().map(Ok),
        &mut bytes,
        k,
        plan,
        price,
        Strategy::Anchors,
    )
    .unwrap();
    assert_eq!(
        size.payload + size.framing + size.navigation,
        bytes.len() as u64
    );
    bytes
}

fn cost(t: &Traffic, fee: u64) -> u64 {
    t.directory + t.images + fee * (t.schedule.directory_calls + t.leaves)
}

#[test]
fn first_demand_is_the_first_baseline_open_including_early_stops_and_reopens() {
    let rows: Vec<_> = (0..256u64)
        .flat_map(|i| (0..8).map(move |j| [if i == 255 { u64::MAX } else { i * 3 }, 0, j]))
        .collect();
    let plan = Plan::Known(rows.len() as u64);
    // At K=128 the per-owner credit cannot cover the extra call.
    let (small, _) = packed(&rows, 128, Some(plan));
    assert_eq!(later(&rows, 128, plan, Some(64)).len(), small.len());
    let k = 256;
    let (direct, _) = packed(&rows, k, Some(plan));
    let eager = coded(&rows, k, plan, 64);
    let late = later(&rows, k, plan, None);
    assert_eq!(&eager[..eager.len() - FOOTER], &late[..late.len() - FOOTER]);
    let strict = later(&rows, k, plan, Some(0));
    let priced = later(&rows, k, plan, Some(64));
    assert!(
        late.len() <= strict.len() && strict.len() <= priced.len() && priced.len() < direct.len()
    );
    for order in ORDERS {
        for anchor in [[0, 0, 0], [3, 0, 4], [5, 0, 3], [u64::MAX, 0, 7]] {
            let key = order.map(|i| anchor[i]);
            for n in 0..=3 {
                let q = Query::new(order, &key[..n], 0, None).unwrap();
                for (batch, stop) in [(7, 1), (7, 133), (17, usize::MAX), (k, usize::MAX)] {
                    let (expected, base) = read(&direct, q, batch, stop).unwrap();
                    for (data, fee) in [(&late, None), (&strict, Some(0)), (&priced, Some(64))] {
                        let (got, t) = read(data, q, batch, stop).unwrap();
                        assert_eq!(got, expected);
                        assert_eq!(t.schedule.reopened, base.schedule.reopened);
                        assert_eq!(t.schedule.peak_rows, base.schedule.peak_rows);
                        if let Some(fee) = fee {
                            assert!(cost(&t, fee) <= cost(&base, fee));
                            assert!(cost(&t, 0) <= cost(&base, 0));
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn first_result_skips_later_axis_pages_before_abort() {
    let rows: Vec<_> = (0..1024u64).map(|i| [0, 0, i * 997]).collect();
    let plan = Plan::Known(rows.len() as u64);
    let eager = coded(&rows, 128, plan, 64);
    let late = later(&rows, 128, plan, None);
    let q = Query::new(ORDERS[0], &[], 0, None).unwrap();
    let (a, all) = read(&eager, q, 128, 1).unwrap();
    let (b, one) = read(&late, q, 128, 1).unwrap();
    assert_eq!(a, b);
    assert_eq!(one.schedule.projection.pages, 1);
    assert!(all.schedule.projection.pages > one.schedule.projection.pages);
    assert!(one.directory < all.directory);
}

#[test]
fn projected_occurrences_preserve_all_orders_costs_and_early_stops() {
    let mut reopens = 0;
    let mut slots = 0;
    let mut shared = 0;
    let mut paused = false;
    let mut rows: Vec<_> = (0..1511)
        .map(|i| [i * 65537, 0, (i * 17 % 19) * 13457])
        .collect();
    rows.extend((1511..1601).map(|i| [i * 65537, i % 2, i]));
    rows.push([u64::MAX, u64::MAX, 0]);
    for k in [128, 159, 256, 300] {
        let plan = Plan::Known(rows.len() as u64);
        let mut local = Vec::new();
        let policy = Policy {
            strategy: Strategy::Occurrences,
            ..Policy::default()
        };
        grid(
            rows.iter().copied().map(Ok),
            &mut local,
            k,
            plan,
            policy,
            |_, _, _| 1,
        )
        .unwrap();
        let mut last = 0;
        for fee in [None, Some(0), Some(64)] {
            let mut image = Vec::new();
            deferred(
                rows.iter().copied().map(Ok),
                &mut image,
                k,
                plan,
                fee,
                Strategy::Occurrences,
            )
            .unwrap();
            assert!(last <= image.len() && image.len() <= local.len());
            if fee.is_none() && k == 128 {
                assert!(image.len() < local.len());
            }
            last = image.len();
            for order in ORDERS {
                for anchor in [rows[401], [5, 0, 7], *rows.last().unwrap()] {
                    let key = order.map(|i| anchor[i]);
                    for n in 0..=3 {
                        let q = Query::new(order, &key[..n], 0, None).unwrap();
                        for (batch, stop) in [(3, 1), (11, 511), (k, usize::MAX)] {
                            let (expected, base) = read(&local, q, batch, stop).unwrap();
                            let (got, t) = read(&image, q, batch, stop).unwrap();
                            for direction in [
                                RunOrder::Stored,
                                RunOrder::Rotated,
                                RunOrder::Minimum,
                                RunOrder::Forward,
                            ] {
                                let (streamed, reader) =
                                    reader(&image, q, batch, stop, Some(direction)).unwrap();
                                assert_eq!(streamed, expected);
                                assert_eq!(t.images, reader.images);
                                assert_eq!(t.directory, reader.directory);
                                assert_eq!(t.schedule.reopened, reader.schedule.reopened);
                                assert_eq!(t.schedule.peak_rows, reader.schedule.peak_rows);
                                assert_eq!(
                                    t.schedule.peak_queue_bytes,
                                    reader.schedule.peak_queue_bytes
                                );
                                assert_eq!(reader.schedule.synthesis.rows, 0);
                                let walk = reader.schedule.traversal.unwrap();
                                assert_eq!(walk.slots, t.schedule.synthesis.rows);
                                assert_eq!(walk.parts, t.schedule.synthesis.parts);
                                slots += walk.slots;
                                if walk.slots > 0 {
                                    reopens += reader.schedule.reopened;
                                    shared += reader.schedule.projection.pages;
                                    paused |= walk.chosen > walk.native + walk.reverse;
                                }
                            }
                            assert_eq!(got, expected);
                            assert_eq!(t.schedule.peak_rows, base.schedule.peak_rows);
                            assert_eq!(t.schedule.reopened, base.schedule.reopened);
                            if let Some(fee) = fee {
                                assert!(cost(&t, 0) <= cost(&base, 0));
                                assert!(cost(&t, fee as u64) <= cost(&base, fee as u64));
                            }
                        }
                    }
                }
            }
        }
    }
    assert!(slots > 0 && reopens > 0 && shared > 0 && paused);
}
