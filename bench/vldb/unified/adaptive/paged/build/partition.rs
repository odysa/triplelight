//! Consecutive source windows. Fixed packing always ranks on three
//! axes. Adaptive windows stop when the leading dimension can pay
//! for the number of distinct predicates observed, up to a ceiling.
mod bands;
use crate::contract::Triple;
use std::{collections::BTreeSet, io};

#[derive(Clone, Copy, Debug)]
pub(crate) enum Plan {
    Fixed(usize),
    Known(u64),
    Online,
    Bounded(Option<u64>),
    Elastic(Option<u64>),
    Overlap(Option<u64>),
}

struct Budget {
    strips: u64,
    step: usize,
    limit: usize,
}

fn invalid() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidInput,
        "invalid strip packing dimensions",
    )
}

fn wrong_size() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "unexpected number of SPO rows")
}

impl Plan {
    fn declared(self) -> Option<u64> {
        match self {
            Self::Known(n) => Some(n),
            Self::Bounded(n) | Self::Elastic(n) | Self::Overlap(n) => n,
            Self::Fixed(_) | Self::Online => None,
        }
    }

    fn budget(self, cap: usize, rows: u64) -> io::Result<Budget> {
        let used = rows / cap as u64;
        let (strips, remaining) = if matches!(self, Self::Fixed(_)) {
            (0, u64::MAX)
        } else if let Some(total) = self.declared() {
            let n = total.div_ceil(cap as u64);
            (n, n - used)
        } else if used == 0 {
            (1, 1)
        } else {
            let n = 1u64 << used.ilog2();
            (n, n - (used - n))
        };
        let factor = match self {
            Self::Fixed(r) => r,
            _ => 1usize << (u64::BITS - (strips - 1).leading_zeros()).div_ceil(3),
        };
        if !factor.is_power_of_two() {
            return Err(invalid());
        }
        let step = factor.checked_mul(cap).ok_or_else(invalid)?;
        let max = factor.checked_mul(factor).ok_or_else(invalid)?;
        let limit = cap
            .checked_mul(remaining.min(max as u64) as usize)
            .ok_or_else(invalid)?;
        if limit > isize::MAX as usize / size_of::<Triple>() {
            return Err(invalid());
        }
        Ok(Budget {
            strips,
            step,
            limit,
        })
    }
}

pub(super) fn partition(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    cap: usize,
    plan: Plan,
    mut emit: impl FnMut(&mut [Triple]) -> io::Result<()>,
) -> io::Result<u64> {
    let mut source = input.into_iter().fuse();
    let mut window = Vec::new();
    let mut previous = None;
    let mut count = 0u64;
    loop {
        if let Some(total) = plan.declared() {
            if count >= total {
                if count > total || source.next().transpose()?.is_some() {
                    return Err(wrong_size());
                }
                break;
            }
        }
        let Budget {
            strips,
            step,
            limit,
        } = plan.budget(cap, count)?;
        let factor = step / cap;
        let mut labels = BTreeSet::new();
        window.clear();
        while window.len() < limit {
            let need = step.min(limit - window.len());
            let start = window.len();
            for row in source.by_ref().take(need) {
                let row = row?;
                if previous.is_some_and(|last| last >= row) {
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidData,
                        "expected ascending SPO",
                    ));
                }
                previous = Some(row);
                if strips > 0 && labels.len() <= factor {
                    labels.insert(row[1]);
                }
                window.push(row);
            }
            if window.len() - start < need {
                break;
            }
            let m = (window.len() / cap) as u128;
            if strips > 0 && m * m >= u128::from(strips) * labels.len().min(factor) as u128 {
                break;
            }
        }
        if window.is_empty() {
            break;
        }
        count = count
            .checked_add(window.len() as u64)
            .ok_or_else(|| io::Error::other("triple count overflow"))?;
        window.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
        if labels.len() > factor
            && matches!(plan, Plan::Bounded(_) | Plan::Elastic(_) | Plan::Overlap(_))
        {
            let base = (count - window.len() as u64) / cap as u64;
            bands::transpose(&mut window, cap, factor, plan, base);
        } else if strips == 0 || labels.len() > factor {
            for band in window.chunks_mut(step) {
                band.sort_unstable_by_key(|&[s, p, o]| [o, p, s]);
            }
        }
        for strip in window.chunks_mut(cap) {
            strip.sort_unstable();
            emit(strip)?;
        }
        if !window.len().is_multiple_of(cap) {
            break;
        }
    }
    if plan.declared().is_some_and(|total| total != count) {
        return Err(wrong_size());
    }
    Ok(count)
}
