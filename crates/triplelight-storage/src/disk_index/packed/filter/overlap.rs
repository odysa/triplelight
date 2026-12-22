//! A prefix can prove its closed tail extent using two rows already
//! decoded by range discovery or a directory fence. The resulting proof
//! contains only two integers. No cache pin or lock survives selection.
use super::super::progressive::Source;
use super::{BLOCK_ROWS, DiskIndex, Key, TermId, invalid, tracing};
use std::{
    io,
    ops::Range,
    sync::{OnceLock, atomic::Ordering},
};

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Policy {
    Off,
    Empty,
    Mask,
    Source,
    All,
    Words,
    Coverage,
}

fn configured() -> Policy {
    static POLICY: OnceLock<Policy> = OnceLock::new();
    *POLICY.get_or_init(|| match std::env::var("TL_PACKED_OVERLAP").as_deref() {
        Ok("empty") => Policy::Empty,
        Ok("mask") => Policy::Mask,
        Ok("source") => Policy::Source,
        Ok("all") => Policy::All,
        Ok("words") => Policy::Words,
        Ok("coverage") => Policy::Coverage,
        _ => Policy::Off,
    })
}

impl DiskIndex<3> {
    /// Rank is the position of an actual prefix member, including when the
    /// strict upper bound is at end of file. Never seek on a cache miss.
    fn known_tail(&self, key: Key, position: u64) -> io::Result<Option<u64>> {
        if position >= self.rows {
            return Err(invalid("invalid prefix endpoint rank"));
        }
        let frame = position / BLOCK_ROWS;
        let at = (position % BLOCK_ROWS) as usize;
        let row = if position + 1 == self.rows || (position + 1).is_multiple_of(BLOCK_ROWS) {
            self.last_keys.get(frame as usize).copied()
        } else {
            let epoch = self.epoch.load(Ordering::Acquire);
            let saved = self
                .memo_lookup(epoch, frame, |rows| rows.get(at).copied())
                .or_else(|| self.peek_shared(frame).map(|rows| rows.get(at).copied()));
            let Some(hit) = saved else { return Ok(None) };
            hit
        };
        match row {
            Some(row) if row[..2] == key => Ok(Some(row[2].0)),
            _ => Err(invalid("invalid prefix endpoint")),
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Domain {
    policy: Policy,
    low: u64,
    high: u64,
}

pub(super) struct Selection {
    pub(super) domain: Domain,
    pub(super) source: Option<Source>,
}

impl Selection {
    const FULL: Self = Self {
        domain: Domain::FULL,
        source: None,
    };
}

impl Domain {
    const FULL: Self = Self {
        policy: Policy::Off,
        low: 0,
        high: u64::MAX,
    };

    /// All inputs must supply both endpoints. Even a partial disjointness
    /// proof declines when another input's endpoint cannot be checked.
    pub(super) fn select<'a>(
        progressive: bool,
        inputs: impl Iterator<Item = (&'a DiskIndex<3>, Key, &'a Range<u64>)>,
        check: &dyn Fn(),
    ) -> io::Result<Option<Selection>> {
        // Only the explicit coverage control combines the per-request
        // bounds with an independently keyed persistent projection.
        let policy = match configured() {
            Policy::Coverage => Policy::Words,
            Policy::Off => return Ok(Some(Selection::FULL)),
            _ if progressive => return Ok(Some(Selection::FULL)),
            other => other,
        };
        let mut common = Self {
            policy,
            ..Self::FULL
        };
        let mut source = None;
        for (i, (index, key, rows)) in inputs.enumerate() {
            check();
            if rows.is_empty() {
                return Err(invalid("empty filtered input"));
            }
            let (Some(low), Some(high)) = (
                index.known_tail(key, rows.start)?,
                index.known_tail(key, rows.end - 1)?,
            ) else {
                if tracing() {
                    eprintln!("packed_overlap state=missing");
                }
                return Ok(Some(Selection::FULL));
            };
            if low > high || high - low < rows.end - rows.start - 1 {
                return Err(invalid("inconsistent tail bounds"));
            }
            if i == 0 && progressive {
                // Only the explicit coverage policy reaches this loop
                // with progressive reads enabled.
                source = Source::selected(rows, low, high);
            }
            common.low = common.low.max(low);
            common.high = common.high.min(high);
        }
        check();
        if common.low > common.high {
            if tracing() {
                eprintln!("packed_overlap state=empty");
            }
            return Ok(None);
        }
        Ok(Some(Selection {
            domain: common,
            source,
        }))
    }

    pub(super) fn selected(self, source: bool) -> Option<(TermId, TermId)> {
        let min = if source { Policy::Source } else { Policy::All };
        (self.policy >= min).then_some((TermId(self.low), TermId(self.high)))
    }

    /// Each retained source word must occupy one integer in this interval.
    /// Unsigned IDs include u64::MAX, so shift before taking the difference.
    pub(super) fn limit(self) -> u64 {
        if self.policy == Policy::Words {
            (self.high >> 6) - (self.low >> 6) + 1
        } else {
            u64::MAX
        }
    }

    pub(super) fn clipping(self) -> bool {
        self.policy >= Policy::Mask
    }

    pub(super) fn mask(self, word: u64, bits: u64) -> io::Result<u64> {
        if bits == 0 {
            return Err(invalid("empty candidate mask"));
        }
        let (a, b) = (self.low >> 6, self.high >> 6);
        if word < a || word > b {
            return Ok(0);
        }
        let bottom = if word == a {
            u64::MAX << (self.low & 63)
        } else {
            u64::MAX
        };
        let top = if word == b {
            u64::MAX >> (63 - (self.high & 63))
        } else {
            u64::MAX
        };
        Ok(bits & bottom & top)
    }

    pub(super) fn report(self, rows: u64, source: usize, targets: usize) {
        if self.policy != Policy::Off && tracing() {
            let words = rows.min(self.limit());
            eprintln!(
                "packed_overlap state=selected scan_rows={rows} source_blocks={source} target_blocks={targets} words={words}"
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clipped_words_match_every_bit_across_both_unsigned_extremes() {
        for base in [0, u64::MAX - 191] {
            for i in 0..192 {
                for j in i..192 {
                    let d = Domain {
                        policy: Policy::Words,
                        low: base + i,
                        high: base + j,
                    };
                    let mut count = 0u64;
                    for k in 0..3 {
                        let first = base + k * 64;
                        let mask = d.mask(first >> 6, u64::MAX).unwrap();
                        count += u64::from(mask != 0);
                        for bit in 0..64 {
                            assert_eq!(
                                mask & (1 << bit) != 0,
                                (d.low..=d.high).contains(&(first + bit))
                            );
                        }
                    }
                    assert_eq!(d.limit(), count);
                    assert!(d.mask(base >> 6, 0).is_err());
                }
            }
        }
        let all = Domain {
            policy: Policy::Words,
            ..Domain::FULL
        };
        assert_eq!(all.limit(), 1 << 58);
    }
}
