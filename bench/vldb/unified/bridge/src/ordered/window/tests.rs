use super::*;
use crate::{meter::Meter, ordered::Relation};
use production::contract::{Order, Triple, Work};
use std::cell::Cell;
use triplelight::model::Perm;

struct Rows(Vec<Triple>);

impl Relation for Rows {
    fn range(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        assert_eq!(order, [0, 1, 2]);
        for &triple in &self.0 {
            if triple.starts_with(prefix) && (prefix.len() == 3 || triple[prefix.len()] >= lo) {
                w.decoded += 1;
                if !emit(triple) {
                    break;
                }
            }
        }
    }

    fn first(&self, order: Order, prefix: &[u64], lo: u64, w: &mut Work) -> Option<Triple> {
        let mut result = None;
        self.range(order, prefix, lo, w, &mut |row| {
            result = Some(row);
            false
        });
        result
    }

    fn cardinality(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        let mut n = 0;
        self.range(order, prefix, 0, w, &mut |_| {
            n += 1;
            true
        });
        n
    }
}

fn read<'a>(rows: &'a Rows, meter: &'a Meter) -> Read<'a> {
    Read {
        source: rows,
        meter: Some(meter),
        rows: rows.0.len() as u64,
        order: Perm::Spo,
    }
}

const P: Key = [TermId(0), TermId(0)];

#[test]
fn every_stopping_point_pays_for_less_than_twice_the_delivered_keys() {
    let rows = Rows((0..513).map(|i| [0, 0, 2 * i]).collect());
    let meter = Meter::default();
    let mut probe = Windows::Adaptive.probe(read(&rows, &meter), &mut |_| true);
    let mut prev = None;
    for i in 0..=513 {
        let lo = TermId(if i == 0 { 0 } else { 2 * i - 1 });
        let next = prev
            .and_then(|x| probe.next_in_frame(&P, x))
            .unwrap_or_else(|| probe.seek(&P, lo).unwrap());
        assert_eq!(next, (i < 513).then_some(TermId(2 * i)));
        let work = meter.totals();
        assert_eq!(work.streamed, work.traffic.buffered);
        assert_eq!(work.streamed, work.traffic.decoded);
        assert!(work.streamed < 2 * (i + 1));
        prev = next;
    }
    assert_eq!(meter.totals().streamed, 513);
    assert_eq!(probe.frame_work().reads, 11);
}

#[test]
fn hints_are_exact_after_nonmonotone_probes_collisions_and_exhaustion() {
    let rows = Rows(
        (0..32)
            .flat_map(|j| {
                [0, 1, 7, 8, 11, 22, 45, 49, 52, u64::MAX]
                    .into_iter()
                    .map(move |x| [j, 0, x])
            })
            .collect(),
    );
    let meter = Meter::default();
    let reader = read(&rows, &meter);
    for policy in [Windows::Tiny, Windows::Wide, Windows::Adaptive] {
        let mut probe = policy.probe(reader, &mut |_| true);
        let mut state = 3_u64;
        for step in 0..3000 {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            let key = [TermId((state >> 32) % 37), TermId(0)];
            let lo = TermId(if step % 13 == 0 { u64::MAX } else { state % 58 });
            assert_eq!(
                probe.seek(&key, lo).unwrap(),
                reader.seek(&key, lo).unwrap()
            );
            for x in [0, 3, 7, 11, 22, 45, 49, 52, u64::MAX] {
                let id = TermId(x);
                if let Some(hit) = probe.in_frame(&key, id) {
                    assert_eq!(hit, reader.seek(&key, id).unwrap() == Some(id));
                }
                if let Some(next) = probe.next_in_frame(&key, id) {
                    assert_eq!(reader.seek(&key, id).unwrap(), Some(id));
                    assert_eq!(
                        next,
                        x.checked_add(1)
                            .and_then(|y| reader.seek(&key, TermId(y)).unwrap())
                    );
                }
            }
            assert_eq!(
                probe.seek(&key[..1], lo).unwrap(),
                reader.seek(&key[..1], lo).unwrap()
            );
        }
    }
}

#[test]
fn a_skipped_position_cannot_finance_growth() {
    let rows = Rows((0..25).map(|n| [0, 0, n]).collect());
    let meter = Meter::default();
    let mut probe = Windows::Adaptive.probe(read(&rows, &meter), &mut |_| true);
    for (x, paid) in [(0, 1), (1, 3), (2, 3), (3, 7), (6, 7), (7, 8)] {
        assert_eq!(probe.seek(&P, TermId(x)).unwrap(), Some(TermId(x)));
        assert_eq!(meter.totals().streamed, paid);
    }
}

#[test]
fn refusal_keeps_plain_probes_and_invalid_refills_are_never_reused() {
    let rows = Rows(vec![[0, 0, 1], [0, 0, 1]]);
    let meter = Meter::default();
    let bytes = Cell::new(0);
    let mut plain = Windows::Wide.probe(read(&rows, &meter), &mut |n| {
        bytes.set(n);
        false
    });
    assert_eq!(bytes.get(), size_of::<WindowsProbe<'_, 128>>());
    assert_eq!(plain.seek(&P, TermId(1)).unwrap(), Some(TermId(1)));
    assert_eq!(plain.next_in_frame(&P, TermId(1)), None);
    assert_eq!(meter.totals().streamed, 0);
    let mut probe = Windows::Wide.probe(read(&rows, &meter), &mut |_| true);
    assert!(probe.seek(&P, TermId(1)).is_err());
    assert_eq!(probe.in_frame(&P, TermId(1)), None);
    assert_eq!(meter.totals().malformed, 1);
}

#[test]
fn the_adaptive_bound_survives_suspension_skips_and_reused_answers() {
    let rows = Rows(
        (0..13)
            .flat_map(|j| (0..29).map(move |x| [j, j % 3, x * 3]))
            .collect(),
    );
    let meter = Meter::default();
    let mut probe = Windows::Adaptive.probe(read(&rows, &meter), &mut |_| true);
    let mut delivered = 0_u64;
    let mut resumes = [None; 15];
    for n in 0..4000_u64 {
        let j = (n / 11 + 7 * (n % 3)) % 15;
        let key = [TermId(j), TermId(j % 3)];
        let prev: Option<TermId> = resumes[j as usize];
        let base = prev.map_or(0, |x| x.0 + 1);
        let low = match n % 37 {
            0 => 0,
            1 => base + 8,
            2 => base.saturating_sub(1),
            3 => u64::MAX,
            _ => base,
        };
        let next = prev
            .filter(|_| low == base)
            .and_then(|last| probe.next_in_frame(&key, last))
            .unwrap_or_else(|| probe.seek(&key, TermId(low)).unwrap());
        let expected = (j < 13 && low <= 84).then(|| TermId(low.div_ceil(3) * 3));
        assert_eq!(next, expected);
        resumes[j as usize] = next;
        delivered += u64::from(next.is_some());
        let loaded = meter.totals().streamed;
        assert!(loaded == 0 || loaded < 2 * delivered);
        if let Some(found) = next {
            assert_eq!(probe.in_frame(&key, found), Some(true));
        }
    }
}

#[test]
fn a_single_unbroken_list_saturates_the_online_refill_limit() {
    let rows = Rows((0..1024).map(|i| [0, 0, i]).collect());
    let meter = Meter::default();
    let mut probe = Windows::Adaptive.probe(read(&rows, &meter), &mut |_| true);
    let mut previous = None;
    let mut capacity = 0_u64;
    let mut fills = 0;
    for i in 0..1024 {
        let next = previous
            .and_then(|x| probe.next_in_frame(&P, x))
            .unwrap_or_else(|| probe.seek(&P, TermId(i)).unwrap());
        assert_eq!(next, Some(TermId(i)));
        if capacity == i {
            // Even a policy told how many keys remain must allow the
            // consumer to stop as soon as this one has been returned.
            let safe = 2 * (i + 1) - 1 - capacity;
            capacity += safe.min(128).min(1024 - i);
            fills += 1;
        }
        assert_eq!(probe.frame_work().reads, fills);
        assert_eq!(meter.totals().streamed, capacity);
        previous = next;
    }
}
