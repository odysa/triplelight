//! Locate sorted candidate words in the existing upper-fence array.
//! One cursor follows each target through query-local reorderings.
use crate::model::TermId;
use std::{ops::Range, sync::OnceLock};

type Fence = [TermId; 3];

#[derive(Clone, Copy, PartialEq, Eq)]
enum Policy {
    Restart,
    Resume,
    Gallop,
}

fn policy() -> Policy {
    static POLICY: OnceLock<Policy> = OnceLock::new();
    *POLICY.get_or_init(|| match std::env::var("TL_PACKED_SEARCH").as_deref() {
        Ok("resume") => Policy::Resume,
        Ok("gallop") => Policy::Gallop,
        _ => Policy::Restart,
    })
}

/// Search samples at distances 1, 3, 7, ... from the lower bound.
fn gallop<T>(slice: &[T], mut before: impl FnMut(&T) -> bool) -> usize {
    let mut base = 0;
    let mut span = 1;
    while span <= slice.len() - base {
        let end = base + span - 1;
        if !before(&slice[end]) {
            return base + slice[base..end].partition_point(before);
        }
        base += span;
        span = span.saturating_mul(2);
    }
    base + slice[base..].partition_point(before)
}

pub(super) struct Cursor {
    policy: Policy,
    position: usize,
    measure: bool,
    words: u64,
    comparisons: u64,
}

impl Cursor {
    pub(super) fn new(measure: bool) -> Self {
        Self {
            policy: policy(),
            position: 0,
            measure,
            words: 0,
            comparisons: 0,
        }
    }

    pub(super) fn start_batch(&mut self) {
        if self.policy == Policy::Restart {
            self.position = 0;
        }
    }

    pub(super) fn window(
        &mut self,
        fences: &[Fence],
        low: Fence,
        high: Fence,
    ) -> Option<Range<usize>> {
        if self.measure {
            self.locate::<true>(fences, low, high)
        } else {
            self.locate::<false>(fences, low, high)
        }
    }

    fn locate<const TRACK: bool>(
        &mut self,
        fences: &[Fence],
        low: Fence,
        high: Fence,
    ) -> Option<Range<usize>> {
        let rest = &fences[self.position..];
        if rest.is_empty() {
            return None;
        }
        if TRACK {
            self.words += 1;
        }
        let mut before = |f: &Fence| {
            if TRACK {
                self.comparisons += 1;
            }
            *f < low
        };
        self.position += if self.policy == Policy::Gallop {
            gallop(rest, before)
        } else if before(&rest[0]) {
            rest.partition_point(before)
        } else {
            0
        };
        let start = self.position;
        if start == fences.len() {
            return None;
        }
        while self.position + 1 < fences.len() {
            if TRACK {
                self.comparisons += 1;
            }
            if fences[self.position] >= high {
                break;
            }
            self.position += 1;
        }
        Some(start..self.position + 1)
    }
}

pub(super) fn report<'a>(targets: impl Iterator<Item = &'a Cursor>) {
    let mut words = 0;
    let mut comparisons = 0;
    for cursor in targets {
        words += cursor.words;
        comparisons += cursor.comparisons;
    }
    let method = match policy() {
        Policy::Restart => "restart",
        Policy::Resume => "resume",
        Policy::Gallop => "gallop",
    };
    eprintln!("packed_directory method={method} words={words} comparisons={comparisons}");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_rank_is_found_with_a_logarithmic_bound_in_distance_advanced() {
        for n in [0, 1, 2, 3, 4, 7, 8, 15, 257, 65535, 65536] {
            let data = (0..n).collect::<Vec<usize>>();
            for rank in 0..=n {
                let mut work = 0;
                let actual = gallop(&data, |&id| {
                    work += 1;
                    id < rank
                });
                assert_eq!(actual, rank);
                assert!(work <= 2 * (rank + 1).ilog2() + 2);
            }
        }
    }

    #[test]
    fn skipping_batches_and_short_last_frames_preserve_window_coverage() {
        let tuple = |x| [TermId(2), TermId(5), TermId(x)];
        let fences: Vec<_> = (1..=1001)
            .map(|i| tuple(i * 256))
            .chain([tuple(1001 * 256 + 2)])
            .collect();
        for policy in [Policy::Restart, Policy::Resume, Policy::Gallop] {
            for trace in [false, true] {
                let mut cursor = Cursor {
                    policy,
                    ..Cursor::new(trace)
                };
                for i in 0..=1002 {
                    if i % 7 == 2 {
                        continue;
                    }
                    cursor.start_batch();
                    for j in [1, 60, 129, 228] {
                        let low = tuple(i * 256 + j);
                        let high = tuple(i * 256 + j + 2);
                        let first = fences.partition_point(|&f| f < low);
                        let end = (fences.partition_point(|&f| f < high) + 1).min(fences.len());
                        let expected = (first < end).then_some(first..end);
                        assert_eq!(cursor.window(&fences, low, high), expected);
                    }
                }
                assert_eq!(cursor.comparisons > 0, trace);
            }
        }
    }
}
