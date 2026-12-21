//! Replay every physical placement from anonymous rank and length
//! records. This verifier is standalone and makes no engine calls.
mod pages;
mod pressure;
mod price;

use super::{Journal, PAGE, SCENARIOS};
use pages::{Layouts, Prefix};
use std::{array, collections::BTreeMap};

const ENTRY: usize = 36;
const PAGE_SIZE: usize = 512;
const MAX_PAGES: usize = 496;
const SLOTS: usize = 96;

fn scalar(journal: &Journal, lengths: &[u16], name: &str, accepted: bool) {
    let original = journal.original(lengths);
    let mut best = (original, 0);
    for k in [1, 2, 4, 8, 16, 32] {
        best = best.min((journal.cascade(lengths, PAGE / k - 64, k).0, k));
    }
    let (runs, slots) = best;
    let mut inserted = 0;
    let mut moved = 0;
    if slots == 0 {
        inserted = lengths.iter().map(|&w| ENTRY + usize::from(w)).sum();
    } else {
        let limit = PAGE / slots - 64;
        let mut waiting = BTreeMap::new();
        let mut count = 0;
        for (now, &rank) in journal.order.iter().enumerate() {
            let i = rank as usize;
            let (before, n) = waiting.remove(&(now as u32)).unwrap_or((0, 0));
            let width = usize::from(lengths[i]) + ENTRY;
            let used = before + width;
            assert!(used <= limit);
            let successor = journal.ranks.get(i + 1).filter(|next| {
                next.arrival > now as u32 && used + ENTRY + usize::from(lengths[i + 1]) <= limit
            });
            if let Some(next) = successor {
                assert!(waiting.insert(next.arrival, (used, n + 1)).is_none());
                if waiting.len() > slots {
                    let (victim, (_, size)) = waiting.pop_last().unwrap();
                    count += 1;
                    if victim == next.arrival {
                        assert_eq!(n, 0);
                        continue;
                    }
                    moved += 2 * ENTRY * (size / 2);
                }
            } else {
                count += 1;
                if n == 0 {
                    continue;
                }
                moved += 2 * ENTRY * ((n + 1) / 2);
            }
            inserted += width;
        }
        assert!(waiting.is_empty());
        assert_eq!(count, runs);
    }
    println!(
        "output_scalar scenario={name} accepted={} original={original} slots={slots} runs={runs} inserted={inserted} moved={moved}",
        usize::from(accepted)
    );
}

struct Schedule {
    wanted: BTreeMap<usize, usize>,
    waiting: [Prefix; SLOTS],
    slots: u128,
    layouts: Layouts,
    live: usize,
    runs: usize,
    direct: usize,
    pressure: usize,
    oversized: usize,
    inserted: usize,
    granted: usize,
    peak_active: usize,
    peak_pages: usize,
}

impl Schedule {
    fn new() -> Self {
        Self {
            wanted: BTreeMap::new(),
            waiting: array::from_fn(|_| Prefix::default()),
            slots: 0,
            layouts: Layouts::new(),
            live: 0,
            runs: 0,
            direct: 0,
            pressure: 0,
            oversized: 0,
            inserted: 0,
            granted: 0,
            peak_active: 0,
            peak_pages: 0,
        }
    }

    fn retire(&mut self, slot: usize) {
        let prefix = &mut self.waiting[slot];
        self.live -= prefix.used();
        self.slots &= !(1 << slot);
        self.layouts.retire(prefix);
        self.runs += 1;
    }

    fn schedule(
        &mut self,
        journal: &Journal,
        rank: usize,
        width: usize,
        trial: &mut pressure::Trial<'_>,
    ) {
        let terminal = journal
            .ranks
            .get(rank + 1)
            .is_none_or(|r| r.arrival < journal.ranks[rank].arrival);
        loop {
            let pending = self.wanted.get(&rank).copied();
            if pending.is_none() && terminal {
                self.direct += 1;
                self.runs += 1;
                return;
            }
            let (before, after) = if let Some(slot) = pending {
                let prefix = &self.waiting[slot];
                (prefix.used(), prefix.after(width))
            } else {
                (0, 1 + width.div_ceil(PAGE_SIZE))
            };
            if after > MAX_PAGES {
                self.oversized += 1;
                let slot = self.wanted.remove(&rank).unwrap();
                self.retire(slot);
                continue;
            }
            let delta = after - before;
            if self.live + delta > MAX_PAGES || self.wanted.len() == SLOTS && pending.is_none() {
                let Some(victim) = trial.evict(journal, self, rank) else {
                    assert!(pending.is_none() && !terminal);
                    self.runs += 1;
                    self.direct += 1;
                    return;
                };
                self.pressure += 1;
                let slot = self.wanted.remove(&victim).unwrap();
                self.retire(slot);
                continue;
            }
            let slot = self.wanted.remove(&rank).unwrap_or_else(|| {
                let id = self.slots.trailing_ones() as usize;
                assert!(id < SLOTS);
                self.slots |= 1 << id;
                id
            });
            self.layouts.append(&mut self.waiting[slot], width);
            self.live += delta;
            self.granted += delta;
            self.inserted += width + ENTRY;
            self.peak_pages = self.peak_pages.max(self.live);
            if terminal {
                self.retire(slot);
            } else {
                assert!(self.wanted.insert(rank + 1, slot).is_none());
                self.peak_active = self.peak_active.max(self.wanted.len());
            }
            return;
        }
    }

    fn print(self, name: &str, bound: &price::Bound) {
        let Self {
            wanted,
            slots,
            layouts,
            live,
            runs,
            direct,
            pressure,
            oversized,
            inserted,
            granted,
            peak_active,
            peak_pages,
            ..
        } = self;
        assert!(wanted.is_empty() && slots == 0 && live == 0);
        assert!(bound.lower() <= runs && peak_active <= SLOTS && peak_pages <= MAX_PAGES);
        let spans = 2 * (runs - direct);
        assert!(PAGE_SIZE * granted <= inserted + (PAGE_SIZE - 1) * spans);
        println!(
            "output_pool scenario={name} runs={runs} direct={direct} pressure={pressure} oversized={oversized} inserted={inserted} granted={granted} peak_active={peak_active} peak_pages={peak_pages}"
        );
        layouts.print(name, granted, spans);
    }
}

fn arms() -> impl Iterator<Item = (&'static str, u8, u64, u64)> {
    let arms = SCENARIOS
        .into_iter()
        .enumerate()
        .map(|(i, (name, q, c))| (name, 1 << i, q, c));
    std::iter::once(("inline", 0, 0, 0)).chain(arms)
}

pub(super) fn departures(journal: &Journal) {
    for (name, mask, _, _) in arms() {
        price::departure::report(journal, &journal.widths(mask), name);
    }
}

pub(super) fn admission(journal: &Journal, inline_only: bool) {
    for (name, mask, _, _) in arms().take(if inline_only { 1 } else { SCENARIOS.len() + 1 }) {
        pressure::report(journal, &journal.widths(mask), name);
    }
}

pub(super) fn page_prices(journal: &Journal, inline_only: bool) {
    // The 64 possible joint decisions form an exact equivalence relation.
    // Identical arms share the expensive price search, preserving all rows.
    let seen = journal.ranks.iter().fold(0u64, |s, f| s | (1 << f.mask));
    let mut cache = BTreeMap::new();
    for (name, mask, _, _) in arms().take(if inline_only { 1 } else { SCENARIOS.len() + 1 }) {
        let signature = (0u8..64)
            .filter(|d| d & mask != 0)
            .fold(0u64, |s, d| s | (1 << d))
            & seen;
        let report = cache
            .entry(signature)
            .or_insert_with(|| price::rounded::summary(journal, &journal.widths(mask)));
        for line in report.iter() {
            println!("page_price scenario={name} {line}");
        }
    }
}

pub(super) fn report(journal: &Journal) {
    let base = journal.price(0, false);
    for (name, mask, q, c) in arms() {
        let lengths = journal.widths(mask);
        let admitted = q == 0 || journal.price(mask, false).score(q, c) < base.score(q, c);
        scalar(journal, &lengths, name, admitted);
        let bound = price::bound(journal, &lengths);
        bound.print(name);
        let mut plan = Schedule::new();
        let mut trial = pressure::Trial::baseline(&lengths);
        for &rank in &journal.order {
            plan.schedule(
                journal,
                rank as usize,
                usize::from(lengths[rank as usize]),
                &mut trial,
            );
        }
        plan.print(name, &bound);
    }
}
