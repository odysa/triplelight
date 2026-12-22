//! The source buffer is live alongside the target only in rolling mode.
//! Preserve the full charge for all other components. Reserve the largest
//! feasible source cap without lending from another order.
use super::{Pool, Reservation, TailRange, Workspace, tracing};
use crate::disk_index::{
    invalid,
    reader::{READ_BYTES, TRIPLE_FRAME_BYTES},
};
use std::{io, sync::OnceLock};

fn parse(value: &str) -> Option<usize> {
    if value == "frame" {
        return Some(TRIPLE_FRAME_BYTES);
    }
    let bytes = value.parse().ok()?;
    (TRIPLE_FRAME_BYTES..=READ_BYTES)
        .contains(&bytes)
        .then_some(bytes)
}

pub(super) fn floor() -> Option<usize> {
    static FLOOR: OnceLock<Option<usize>> = OnceLock::new();
    *FLOOR.get_or_init(|| parse(&std::env::var("TL_PACKED_SOURCE_FLOOR").ok()?))
}

pub(super) fn grant(
    pool: &Pool,
    span: TailRange<'static>,
    requested: usize,
    floor: usize,
) -> io::Result<Option<(Workspace, TailRange<'static>)>> {
    let TailRange::All(rows, ceiling) = span else {
        return Err(invalid("unexpected filtered source"));
    };
    let minimum = requested - ceiling.saturating_sub(floor);
    let grant = pool.reserve(requested, Reservation::SourceScratch(minimum))?;
    let (charged, cap) = match &grant {
        Some((debit, _)) => (debit.bytes, ceiling - (requested - debit.bytes)),
        None => (0, 0),
    };
    if tracing() {
        eprintln!(
            "packed_read_floor requested={requested} minimum={minimum} ceiling={ceiling} floor={floor} charged={charged} cap={cap}"
        );
        if charged == 0 {
            eprintln!("packed_scratch source=declined requested={requested}");
        } else {
            eprintln!("packed_scratch source=local requested={charged}");
        }
    }
    Ok(grant.map(|(debit, _)| {
        let mut guard = Workspace::default();
        guard.0[0] = Some(debit);
        (guard, TailRange::All(rows, cap))
    }))
}

#[cfg(test)]
mod tests;
