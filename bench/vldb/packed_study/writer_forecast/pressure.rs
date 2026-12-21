//! Compare direct admission and local split costs on the same arrival order.
use super::{ENTRY, Journal, MAX_PAGES, PAGE_SIZE, SLOTS, Schedule};

const MIN_WIDTH: u64 = (22 + ENTRY) as u64;

#[derive(Clone, Copy)]
enum Policy {
    Size,
    Next,
    Area,
    Step,
    Two,
    Future,
}

impl Policy {
    const MODES: [Self; 6] = [
        Self::Size,
        Self::Next,
        Self::Area,
        Self::Step,
        Self::Two,
        Self::Future,
    ];

    fn label(self) -> &'static str {
        match self {
            Self::Size => "size",
            Self::Next => "next",
            Self::Area => "area",
            Self::Step => "step",
            Self::Two => "two",
            Self::Future => "future",
        }
    }
}

fn pages(body: usize, directory: usize) -> usize {
    body.div_ceil(PAGE_SIZE) + directory.div_ceil(PAGE_SIZE)
}

pub(super) struct Trial<'a> {
    policy: Policy,
    admit: bool,
    lengths: &'a [u16],
    inspected: usize,
    second: usize,
    bypass: usize,
}

impl<'a> Trial<'a> {
    pub(super) fn baseline(lengths: &'a [u16]) -> Self {
        Self {
            policy: Policy::Size,
            admit: false,
            lengths,
            inspected: 0,
            second: 0,
            bypass: 0,
        }
    }

    fn key(
        &mut self,
        journal: &Journal,
        now: u32,
        j: usize,
        [body, directory]: [usize; 2],
    ) -> (u64, u32, usize) {
        self.inspected += 1;
        let at = |i: usize| journal.ranks[i].arrival;
        let needed = pages(body, directory);
        let next = at(j);
        let a = (body + directory) as u64;
        let width = |i: usize| u64::from(self.lengths[i]) + ENTRY as u64;
        let gap = |i: usize| width(i) + MIN_WIDTH * u64::from(at(i) - at(i - 1) - 1);
        let score = match self.policy {
            Policy::Size => needed as u64,
            Policy::Next => u64::from(next),
            Policy::Area => a * gap(j),
            Policy::Step => a * (gap(j) + width(j - 1)),
            Policy::Two | Policy::Future => {
                let mut relief = gap(j) + width(j - 1);
                if j + 1 < self.lengths.len()
                    && at(j + 1) > next
                    && pages(
                        body + usize::from(self.lengths[j]) + usize::from(self.lengths[j + 1]),
                        directory + 2 * ENTRY,
                    ) <= MAX_PAGES
                {
                    relief += gap(j + 1) + width(j);
                    self.second += 1;
                }
                if matches!(self.policy, Policy::Future) {
                    relief -= MIN_WIDTH * u64::from((now - at(j - 1)).saturating_sub(1));
                }
                a * relief
            }
        };
        (score, next, needed)
    }

    /// Return a waiting rank to split or None to write a fresh singleton directly.
    pub(super) fn evict(
        &mut self,
        journal: &Journal,
        plan: &Schedule,
        rank: usize,
    ) -> Option<usize> {
        let now = journal.ranks[rank].arrival;
        let (top, victim) = plan
            .wanted
            .iter()
            .map(|(&j, &slot)| (self.key(journal, now, j, plan.waiting[slot].spans()), j))
            .max()
            .expect("pressure with no pending prefixes");
        if self.admit
            && !plan.wanted.contains_key(&rank)
            && self.key(
                journal,
                now,
                rank + 1,
                [usize::from(self.lengths[rank]), ENTRY],
            ) > top
        {
            self.bypass += 1;
            return None;
        }
        Some(victim)
    }

    fn print(self, out: Schedule, name: &str, chains: usize) {
        assert!(out.wanted.is_empty() && out.slots == 0 && out.live == 0);
        let (runs, direct, pressure, oversized) =
            (out.runs, out.direct, out.pressure, out.oversized);
        let (inserted, grants) = (out.inserted, out.granted);
        let (active, peak) = (out.peak_active, out.peak_pages);
        assert_eq!(runs, chains + pressure + oversized + self.bypass);
        assert!(active <= SLOTS && peak <= MAX_PAGES && self.bypass <= direct);
        let spans = 2 * (runs - direct);
        assert!(PAGE_SIZE * grants <= inserted + (PAGE_SIZE - 1) * spans);
        let [views, longest, batches] = out.layouts.dyadic(grants, spans);
        let calls = batches + 2 * direct + 2;
        let Self {
            policy,
            admit,
            inspected,
            second,
            bypass,
            ..
        } = self;
        let policy = policy.label();
        let admit = usize::from(admit);
        println!(
            "output_admission scenario={name} policy={policy} admit={admit} chains={chains} runs={runs} calls={calls} direct={direct} bypass={bypass} pressure={pressure} oversized={oversized} inserted={inserted} grants={grants} active={active} peak={peak} views={views} longest={longest} batches={batches} inspected={inspected} second={second}"
        );
    }
}

pub(super) fn report(journal: &Journal, lengths: &[u16], name: &str) {
    let chains = journal
        .ranks
        .windows(2)
        .filter(|w| w[0].arrival > w[1].arrival)
        .count()
        + usize::from(!lengths.is_empty());
    for policy in Policy::MODES {
        for admit in [false, true] {
            let mut trial = Trial {
                policy,
                admit,
                ..Trial::baseline(lengths)
            };
            let mut out = Schedule::new();
            for &i in &journal.order {
                let rank = i as usize;
                out.schedule(journal, rank, usize::from(lengths[rank]), &mut trial);
            }
            trial.print(out, name, chains);
        }
    }
}
