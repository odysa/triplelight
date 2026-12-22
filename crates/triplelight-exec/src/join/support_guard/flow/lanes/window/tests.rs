use super::super::super::super::frontier::Queue;
use super::Window;
use crate::{ComponentOutcome as Stop, MemoryBudget, TermId};

#[test]
fn every_sixteen_lane_partition_preserves_random_access() {
    assert_eq!(size_of::<Window>(), 8);
    for cuts in 0u16..1 << 15 {
        let mut lengths = [0; 16];
        let mut expected = [(0, 0); 16];
        let mut part = 0;
        for (i, slot) in expected.iter_mut().enumerate() {
            if i != 0 && cuts & (1 << (i - 1)) != 0 {
                part += 1;
            }
            *slot = (part, lengths[part]);
            lengths[part] += 1;
        }
        let get = |p: usize| lengths[..=part].get(p).copied();
        let anchor = Window::default().advance(16, get);
        assert_eq!(anchor.position(0), None);
        let batch = anchor.advance(16, get);
        assert_eq!(batch.len(), 16);
        for k in 0..16 {
            let i = (11 * k + cuts as usize) % 16;
            assert_eq!(batch.position(i), Some(expected[i]));
        }
        assert_eq!(batch.advance(16, get).len(), 0);
    }
}

#[test]
fn a_partial_segment_can_grow_past_the_previous_window() {
    let mut w = Window::default().advance(8, |_| None);
    for i in 0..24 {
        w = w.advance(8, |part| (part == 0).then_some(i + 1));
        assert_eq!((w.len(), w.position(0)), (1, Some((0, i))));
    }
    w = w.advance(8, |part| [27, 2, 4].get(part).copied());
    let expected = [
        (0, 24),
        (0, 25),
        (0, 26),
        (1, 0),
        (1, 1),
        (2, 0),
        (2, 1),
        (2, 2),
    ];
    for (i, slot) in expected.into_iter().enumerate().rev() {
        assert_eq!(w.position(i), Some(slot));
    }
    w = w.advance(8, |part| [27, 2, 4].get(part).copied());
    assert_eq!((w.len(), w.position(0)), (1, Some((2, 3))));
}

#[test]
fn every_lane_can_own_a_different_clipped_segment() {
    for linear in [false, true] {
        let width = if linear { 16 } else { 24 };
        let budget = MemoryBudget::new(19 * width).with_component_guard(20, 1 << 20, true);
        let budget = if linear {
            budget.with_component_linear_frontier()
        } else {
            budget
        };
        let mut meter = budget.component_attempt().unwrap();
        meter.add_vertex().unwrap();
        let mut queue = Queue::new(&budget, &|| {}, TermId(u64::MAX));
        let mut append = |queue: &mut Queue<'_>, i: u64| {
            let held = budget.try_charge(budget.available() - width).unwrap();
            queue.discover(TermId(i + 1), &mut meter).unwrap();
            drop(held);
        };
        for i in 0..16 {
            append(&mut queue, i);
        }
        let initial = Window::default().advance(16, |_| None);
        let batch = initial.advance(16, |p| queue.resident_len(p));
        // Append and potentially relink during active window expansion.
        append(&mut queue, 16);
        append(&mut queue, 17);
        let mut seed = 13u64;
        for _ in 0..4096 {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
            let i = (seed >> 60) as usize;
            let (part, k) = batch.position(i).unwrap();
            assert_eq!((part, k), (i, 0));
            assert_eq!(queue.resident(part, k), TermId(i as u64 + 1));
        }
        let tail = batch.advance(16, |p| queue.resident_len(p));
        assert_eq!((tail.len(), tail.position(1)), (2, Some((17, 0))));
        assert_eq!(queue.discover(TermId(19), &mut meter), Err(Stop::Workspace));
        drop(queue);
        assert_eq!(budget.used(), 0);
    }
}
