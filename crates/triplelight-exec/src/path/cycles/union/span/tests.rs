use super::*;
use crate::Interrupt;

fn build<'a>(xs: &[u64], budget: Option<&'a MemoryBudget>) -> Option<Ids<'a>> {
    Ids::collect::<false>(budget, &|| {}, &mut 0, |emit| {
        xs.iter().try_for_each(|&x| emit(TermId(x), Route::Either))
    })
}

fn differential(xs: &[u64]) {
    let budget = MemoryBudget::new(u64::MAX);
    let ids = build(xs, Some(&budget)).unwrap();
    assert_eq!(ids.len(), xs.len());
    assert_eq!(ids.select(xs.len()), None);
    assert_eq!(ids.select(usize::MAX), None);
    assert_eq!(ids.lower_bound(0, TermId(0)), 0);
    assert_eq!(
        ids.lower_bound(0, TermId(u64::MAX)),
        xs.partition_point(|&x| x < u64::MAX)
    );
    for (rank, &x) in xs.iter().enumerate().rev() {
        assert_eq!(ids.select(rank), Some(TermId(x)));
        for target in [x - 1, x, x.saturating_add(1)] {
            let at = xs.partition_point(|&v| v < target);
            assert_eq!(ids.lower_bound(0, TermId(target)), at);
            for start in [rank, (rank + 1).min(xs.len()), xs.len()] {
                assert_eq!(ids.lower_bound(start, TermId(target)), start.max(at));
            }
            assert_eq!(ids.select(at), xs.get(at).copied().map(TermId));
        }
    }
    let headers = ids.blocks.capacity() * size_of::<Block>();
    let payload = ids
        .blocks
        .iter()
        .map(|b| b.words.capacity() * size_of::<u64>())
        .sum::<usize>();
    assert_eq!(ids.bytes(), (headers + payload) as u64);
    assert_eq!(budget.used(), ids.bytes());
    drop(ids);
    assert_eq!(budget.used(), 0);
}

#[test]
fn every_width_and_maximum_endpoint() {
    for w in 0..=WORD {
        let d = u64::MAX
            .checked_shr((WORD - w) as u32)
            .unwrap_or(0)
            .min(u64::MAX - BLOCK as u64);
        let first = u64::MAX - LANES as u64 - d;
        let xs: Vec<_> = (0..BLOCK)
            .map(|i| first + i as u64 + (u128::from(d) * i as u128 / LANES as u128) as u64)
            .collect();
        let ids = build(&xs, None).unwrap();
        assert_eq!(ids.blocks[0].header.width(), w);
        assert_eq!(xs.last(), Some(&u64::MAX));
        differential(&xs);
    }
}

#[test]
fn gaps_straddling_blocks_and_every_partial_length() {
    differential(&[]);
    differential(&[1, u64::MAX]);
    let mut xs: Vec<_> = (1..=BLOCK as u64).collect();
    xs.extend((0..BLOCK as u64).map(|j| (1 << 54) + 19 * j));
    for suffix in 1..=BLOCK {
        xs.truncate(2 * BLOCK);
        xs.extend((0..suffix as u64).map(|j| u64::MAX - (suffix as u64 - j - 1) * 3));
        differential(&xs);
    }
    let mut random: Vec<_> = (1..=2048_u64)
        .map(|x| {
            x.wrapping_mul(0x9e37_79b9_7f4a_7c15)
                .rotate_left((x % 64) as u32)
        })
        .collect();
    random.sort_unstable();
    random.dedup();
    differential(&random);
}

#[test]
fn invalid_or_aborted_stream_never_returns_a_prefix() {
    for xs in [&[0, 1][..], &[1, 1], &[2, 1], &[u64::MAX, 0]] {
        assert!(build(xs, None).is_none());
    }
    let budget = MemoryBudget::new(1 << 20);
    for bad_id in [false, true] {
        let result = Ids::collect::<false>(Some(&budget), &|| {}, &mut 0, |emit| {
            for x in 1..=BLOCK as u64 {
                emit(TermId(x), Route::Either)?;
            }
            if bad_id {
                assert!(emit(TermId(BLOCK as u64), Route::Either).is_none());
                assert!(emit(TermId(u64::MAX), Route::Either).is_none());
                return Some(());
            }
            None
        });
        assert!(result.is_none());
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn directory_overlap_staging_and_payload_are_prepaid() {
    let header = size_of::<Block>() as u64;
    for step in [1, 3] {
        let xs: Vec<_> = (1..=3 * BLOCK as u64).map(|i| i * step).collect();
        // Step 3 has a final deviation of 256, hence nine bits per lane.
        let staged = if step == 1 {
            0
        } else {
            (LANES * size_of::<u64>()) as u64
        };
        let body = if step == 1 { 0 } else { (LANES * 9 / 8) as u64 };
        let retained = 4 * header + 3 * body;
        let peak = (staged + (6 * header + 2 * body).max(retained)).max(staged + staged / 2);
        for limit in [0, peak - 1, peak] {
            let budget = MemoryBudget::new(limit).with_accounting();
            let ids = build(&xs, Some(&budget));
            assert_eq!(ids.is_some(), limit == peak);
            if let Some(ids) = ids {
                assert_eq!(ids.bytes(), retained);
                assert_eq!(budget.used(), retained);
                assert_eq!(budget.report().unwrap().peak_reserved_bytes, peak);
            } else {
                assert!(budget.report().unwrap().refusals > 0);
            }
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn cancellation_releases_all_allocations_during_directory_growth() {
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let interrupt = Interrupt::new();
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        Ids::collect::<false>(Some(&budget), &|| interrupt.check(), &mut 0, |emit| {
            for i in 1..=2 * BLOCK as u64 {
                if i == 2 * BLOCK as u64 {
                    interrupt.cancel();
                }
                emit(TermId(i * 3), Route::Either)?;
            }
            Some(())
        })
    }));
    assert!(matches!(result, Err(p) if p.is::<crate::limits::Interrupted>()));
    assert!(budget.report().unwrap().unwound_bytes > 0);
    assert_eq!(budget.used(), 0);
}

#[test]
fn scratch_overlap_must_fit_even_if_the_final_body_would_fit() {
    let xs: Vec<_> = (1..=BLOCK as u64).map(|i| i * 3).collect();
    let staged = (LANES * size_of::<u64>()) as u64;
    let peak = staged + staged / 2;
    let tight = MemoryBudget::new(peak - 1).with_accounting();
    assert!(build(&xs, Some(&tight)).is_none());
    assert_eq!(tight.used(), 0);
    let exact = MemoryBudget::new(peak).with_accounting();
    let ids = build(&xs, Some(&exact)).unwrap();
    assert!(ids.bytes() < staged);
    assert_eq!(exact.report().unwrap().peak_reserved_bytes, peak);
    drop(ids);
    assert_eq!(exact.used(), 0);
}

#[test]
fn paid_peak_excludes_refused_growth_even_at_saturated_budget() {
    let xs: Vec<_> = (1..=3 * BLOCK as u64).map(|i| i * 3).collect();
    for limit in [0, 1, 64, 512, 1024, 1535, 1536, 1600, 4096] {
        let budget = MemoryBudget::new(u64::MAX).with_accounting();
        let before = u64::MAX - limit;
        let guard = budget.try_charge(before).unwrap();
        let mut peak = 0;
        let ids = Ids::collect::<false>(Some(&budget), &|| {}, &mut peak, |emit| {
            xs.iter().try_for_each(|&x| emit(TermId(x), Route::Either))
        });
        assert_eq!(budget.report().unwrap().peak_reserved_bytes - before, peak);
        assert!(peak <= limit);
        if let Some(ids) = ids {
            assert_eq!(budget.used() - before, ids.bytes());
        } else {
            assert!(budget.report().unwrap().refusals > 0);
        }
        assert_eq!(budget.used(), before);
        drop(guard);
        assert_eq!(budget.used(), 0);
    }
}
