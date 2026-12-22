//! Stateful source-order navigation pays at most one rank interval per
//! moved column per touched predicate. A strict prefix can stop before
//! that investment. No admitted or declined transition repeats a row.
use super::super::alphabet::Roles;
use super::super::bands::{Purchase, WindowMode};
use super::{scale, OnceLock, Order, Relation, Triple, Work};

#[cfg(feature = "frontier_trace")]
mod compare;
mod root;

struct Trial {
    policy: Purchase,
    roles: Roles,
    receipt: [u64; 12],
    events: [u64; 4],
    range: [u64; 9],
}

impl Trial {
    fn environment() -> Self {
        Self {
            policy: Purchase::configured(),
            roles: Roles::configured(),
            receipt: [0; 12],
            events: [0; 4],
            range: [0; 9],
        }
    }
}
#[cfg(test)]
mod tests;

#[cfg(feature = "frontier_trace")]
thread_local! {
    static RECEIPT: std::cell::Cell<[u64; 28]> = const { std::cell::Cell::new([0; 28]) };
}

#[derive(Clone, Copy)]
struct Plan {
    order: Order,
    bounds: (u64, Option<u64>),
    delay: u32,
    source: Source,
    window: WindowMode,
    budget: usize,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Source {
    Scalar,
    Stream,
    Staged,
    Rank,
    Ordinal,
    Probe,
    Combined,
    Seeded,
}

impl Source {
    fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "scalar" => Self::Scalar,
            "stream" => Self::Stream,
            "staged" => Self::Staged,
            "rank" => Self::Rank,
            "ordinal" => Self::Ordinal,
            "probe" => Self::Probe,
            "combined" => Self::Combined,
            "seeded" => Self::Seeded,
            _ => return None,
        })
    }

    fn ranked(self) -> bool {
        !matches!(self, Self::Scalar | Self::Stream | Self::Staged)
    }

    fn ordinal(self) -> bool {
        matches!(self, Self::Ordinal | Self::Combined | Self::Seeded)
    }

    fn probes(self) -> bool {
        matches!(self, Self::Probe | Self::Combined | Self::Seeded)
    }
}

#[derive(Clone, Copy)]
enum Route {
    Root,
    Detached(u32),
}

fn enabled() -> Option<(Route, Source, WindowMode)> {
    static POLICY: OnceLock<Option<(Route, Source, WindowMode)>> = OnceLock::new();
    *POLICY.get_or_init(|| {
        let route = match std::env::var("TL_SUCCINCT_CONTINUATION").as_deref() {
            Ok("root") => Route::Root,
            Ok("ordinary") => Route::Detached(u32::MAX),
            Ok("frontier") => Route::Detached(1),
            Ok("eager") => Route::Detached(0),
            _ => return None,
        };
        let source = std::env::var("TL_SUCCINCT_FRONTIER_SOURCE")
            .ok()
            .and_then(|v| Source::parse(&v))
            .unwrap_or(Source::Scalar);
        let window = match std::env::var("TL_SUCCINCT_FRONTIER_WINDOW").as_deref() {
            Ok("fixed") => WindowMode::Fixed,
            Ok("credit") => WindowMode::Credit,
            Ok("cached") => WindowMode::Cached,
            Ok("ranked") => WindowMode::Ranked,
            Ok("prepaid") => WindowMode::Prepaid,
            Ok("refund") => WindowMode::Refund,
            _ => WindowMode::Off,
        };
        Some((route, source, window))
    })
}

impl Relation {
    /// Available only to the standalone research driver. One receipt
    /// per visit on its calling thread, never attached to an index.
    #[cfg(feature = "frontier_trace")]
    pub fn take_frontier() -> [u64; 28] {
        RECEIPT.take()
    }

    pub(in super::super) fn try_continuation(
        &self,
        order: Order,
        prefix: &[u64],
        bounds: (u64, Option<u64>),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        if order[2] != 2 || prefix.len() > 1 {
            return false;
        }
        let Some((route, source, window)) = enabled() else {
            return false;
        };
        let plan = Plan {
            order,
            bounds,
            delay: match route {
                Route::Detached(delay) => delay,
                Route::Root => 0,
            },
            source,
            window,
            budget: scale::grant(),
        };
        let counts = match route {
            Route::Root => self.root_scan(plan, prefix, w, emit),
            Route::Detached(_) if self.bands.is_detached() && !source.ranked() => {
                self.frontier_scan(plan, prefix, w, emit)
            }
            Route::Detached(_) => return false,
        };
        #[cfg(feature = "frontier_trace")]
        RECEIPT.set(counts.unwrap_or_default());
        counts.is_some()
    }

    // With S fixed each predicate contributes at most one PS row.
    fn accepts(&self, order: Order, prefix: &[u64]) -> bool {
        self.terminals.is_none()
            && matches!((order, prefix), ([0, 1, 2], []) | ([1, 0, 2], [] | [_]))
    }

    fn scope(
        &self,
        plan: Plan,
        prefix: &[u64],
        w: &mut Work,
    ) -> Option<(std::ops::Range<usize>, std::ops::Range<usize>)> {
        let order = plan.order;
        let (lo, hi) = plan.bounds;
        let b = order[1];
        if hi.is_some_and(|bound| lo >= bound) {
            return None;
        }
        let fixed = match prefix {
            [p] => Some(self.domain[1].lookup(*p, w)?),
            _ => None,
        };
        let d = &self.domain[order[prefix.len()]];
        let band =
            (if lo == 0 { 0 } else { d.lower(lo, w) })..hi.map_or(d.len(), |h| d.lower(h, w));
        if band.is_empty() {
            return None;
        }
        let (first, second) = if let Some(p) = fixed {
            (p..p + 1, band)
        } else {
            (band, 0..self.domain[b].len())
        };
        Some((first, second))
    }

    fn frontier_scan(
        &self,
        plan: Plan,
        prefix: &[u64],
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<[u64; 28]> {
        self.frontier_report(plan, prefix, w, emit, &mut Trial::environment())
    }

    fn frontier_report(
        &self,
        plan: Plan,
        prefix: &[u64],
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
        trial: &mut Trial,
    ) -> Option<[u64; 28]> {
        let Plan {
            order,
            delay,
            source,
            window,
            budget,
            ..
        } = plan;
        let a = order[0];
        if !self.accepts(order, prefix) {
            return None;
        }
        let Some((first, second)) = self.scope(plan, prefix, w) else {
            return Some([0; 28]);
        };
        let slots = if a == 0 { self.domain[1].len() } else { 1 };
        let stop = if a == 0 { first.end } else { second.end };
        let programs = self.forest.as_ref().filter(|_| source != Source::Scalar);
        let mut board_start = first.start;
        if source == Source::Staged {
            board_start += 1;
        }
        let reserved = if a == 0 && board_start < first.end {
            programs.map_or(0, |f| f.online_slots())
        } else {
            0
        };
        let budget = trial.roles.reserve(budget, w);
        let mut frontier = self.bands.frontier(
            slots,
            self.domain[2].len(),
            budget.checked_sub(reserved)?,
            window,
            w,
        )?;
        frontier.reporting(trial.policy, plan.window);
        let role_bytes = trial.roles.heap();
        let mut send = Self::translate(emit, |j, i, w| trial.roles.get(j, &self.domain[j], i, w));
        let start = w.read_bytes;
        let (mut groups, mut object_reads, mut prepared, mut atoms, mut active) = (0, 0, 0, 0, 0);
        for id in first.clone() {
            let mut serve = |s: usize, p: usize, r: usize, w: &mut Work| {
                groups += 1;
                let slot = if a == 0 { p } else { 0 };
                let before = w.read_bytes;
                let mut cuts = 0;
                let more = frontier.row(
                    slot,
                    r,
                    |w| {
                        let initial = w.read_bytes;
                        let result = self.p_cut(p, stop, w);
                        cuts = w.read_bytes - initial;
                        result
                    },
                    delay,
                    w,
                    &mut |o, w| send([s as u32, p as u32, o as u32], w),
                );
                object_reads += w.read_bytes - before - cuts;
                more
            };
            let more = match programs {
                Some(forest) if a == 0 && id == board_start => {
                    active = reserved;
                    [prepared, atoms] = forest.subject_groups(self, id..first.end, w, &mut serve);
                    break;
                }
                Some(forest) if a == 1 => {
                    let (more, inspected) =
                        forest.predicate_groups(self, id, second.clone(), w, &mut serve);
                    atoms += inspected;
                    more
                }
                _ => self.source_groups(order, id, second.clone(), w, &mut serve),
            };
            if !more {
                break;
            }
            if a == 1 {
                frontier.reset();
            }
        }
        trial.receipt = frontier.receipt();
        trial.events = frontier.events();
        let mut result = [0; 28];
        result[..8].copy_from_slice(&frontier.counters());
        result[8..13].copy_from_slice(&[
            groups,
            w.read_bytes - start - object_reads,
            prepared,
            atoms,
            (active * 4) as u64,
        ]);
        result[7] += result[12] + role_bytes;
        result[13..].copy_from_slice(&frontier.window_counters());
        Some(result)
    }
}
