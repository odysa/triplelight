//! Additional child of the staged test worker. It leaves the prior controls unchanged.
mod planner;

use super::{
    super::Batch, DiskIndex, Lease, Reader, ResultRow, Scratch, acquire, common, fixture, invalid,
    issue, measure, part, phases, report, width,
};
use planner::{Problem, Work};
use std::{io, ops::Range, os::unix::fs::FileExt};

fn open<'a>(
    index: &'a DiskIndex,
    cap: usize,
    demand: Range<usize>,
    keep: Range<usize>,
    arm: &str,
    work: &mut Work,
    mut check: impl FnMut() -> io::Result<()>,
) -> io::Result<(Lease<'a>, ResultRow, Scratch)> {
    if matches!(arm, "forward" | "shrink" | "exact") {
        return acquire(index, cap, demand, keep, false, check);
    }
    let planner = Problem::checked(index, cap, demand.clone(), keep.clone())?;
    if !matches!(arm, "both" | "memory" | "extra")
        || !index.supports_lanes()
        || index.projected
        || common(&demand, &keep) != keep
        || index
            .blocks
            .windows(2)
            .any(|bs| bs[0].offset.checked_add(u64::from(bs[0].length)) != Some(bs[1].offset))
    {
        return Err(invalid());
    }
    let slot = width(index, keep.clone());
    if slot > 131072 - 176 {
        return Err(invalid());
    }
    let plan = planner.opening(arm == "both", arm == "extra", work, &mut check)?;
    if plan.peak > planner.cap {
        work.refused = true;
        return acquire(index, cap, demand, keep, true, check);
    }
    let mut row = ResultRow {
        slot,
        scratch: planner.cap,
        ..ResultRow::default()
    };
    let mut buffers = Scratch::default();
    check()?;
    let mut data = vec![0; slot];
    let mut bytes = vec![0; plan.temporary];
    if data.capacity() != slot || bytes.capacity() != plan.temporary {
        return Err(invalid());
    }
    buffers.add(bytes.capacity(), plan.table);
    let mut first = demand.start;
    for stop in plan.cuts {
        while first < stop {
            let next = planner
                .jump(first, stop, plan.temporary, plan.table, work)
                .ok_or_else(invalid)?;
            let group = Reader::new(index, cap, first..next, keep.clone(), false)
                .next()
                .ok_or_else(invalid)?;
            if group.frames.end != next {
                return Err(invalid());
            }
            let pieces = 1
                + usize::from(group.source.start > 0)
                + usize::from(group.source.start < group.temporary);
            if !group.source.is_empty() && pieces > 1 && 16 * pieces > plan.table {
                return Err(invalid());
            }
            issue(index, group, &mut data, &mut bytes, &mut row, &mut check)?;
            first = next;
        }
    }
    if first != demand.end || row.meter.groups != plan.calls {
        return Err(invalid());
    }
    check()?;
    Ok((
        Lease {
            index,
            cap,
            frames: keep,
            data,
        },
        row,
        buffers,
    ))
}

fn replay(
    slot: &Lease<'_>,
    demand: Range<usize>,
    arm: &str,
    work: &mut Work,
    mut check: impl FnMut() -> io::Result<()>,
) -> io::Result<ResultRow> {
    if arm == "forward" {
        return slot.replay(demand, check);
    }
    let planner = Problem::checked(slot.index, slot.cap, demand.clone(), slot.frames.clone())?;
    let (scratch, calls) = planner.replay(arm == "shrink", work, &mut check)?;
    let mut batch = Batch {
        index: slot.index,
        bytes: vec![0; scratch],
        result: ResultRow {
            slot: slot.data.len(),
            scratch,
            ..ResultRow::default()
        },
    };
    if batch.bytes.capacity() != scratch {
        return Err(invalid());
    }
    let hit = common(&demand, &slot.frames);
    if hit.is_empty() {
        batch.read(demand, None, &mut check)?;
    } else {
        batch.read(demand.start..hit.start, None, &mut check)?;
        for i in hit.clone() {
            check()?;
            let block = part(slot.index, slot.frames.start, i..i + 1);
            batch.result.reused += block.len();
            batch.result.verify(slot.index, i, &slot.data[block])?;
        }
        batch.read(hit.end..demand.end, None, &mut check)?;
    }
    check()?;
    if batch.result.meter.groups != calls {
        return Err(invalid());
    }
    Ok(batch.result)
}

fn ledger(work: &Work) {
    let Work {
        trials,
        jumps,
        probes,
        refused,
    } = work;
    eprintln!(
        "planner trials={trials} jumps={jumps} probes={probes} refused={}",
        usize::from(*refused)
    );
}

#[test]
fn admission_and_replay_failure_never_publish_a_result() {
    use io::ErrorKind::{Interrupted, InvalidData, UnexpectedEof};
    for arm in ["exact", "memory", "both", "extra"] {
        let (index, file, _) = fixture();
        let call = |span, keep| {
            open(&index, 8192, span, keep, arm, &mut Work::default(), || {
                Ok(())
            })
        };
        for (span, keep) in [(0..4, 3..5), (5..5, 1..4), (2..8, 3..3), (4..258, 7..20)] {
            assert!(call(span, keep).is_err());
        }
        let (mut lease, _, _) = call(0..20, 4..9).unwrap();
        for limit in [1, 3, 9, 17] {
            let mut seen = 0;
            let mut stop = || {
                seen += 1;
                if seen == limit {
                    Err(Interrupted.into())
                } else {
                    Ok(())
                }
            };
            let cancelled = open(
                &index,
                8192,
                0..20,
                4..9,
                arm,
                &mut Work::default(),
                &mut stop,
            );
            assert_eq!(cancelled.err().unwrap().kind(), Interrupted);
        }
        let read = |s: &Lease<'_>| replay(s, 0..20, arm, &mut Work::default(), || Ok(()));
        assert_eq!(
            replay(&lease, 0..20, arm, &mut Work::default(), || Err(
                Interrupted.into()
            ))
            .err()
            .unwrap()
            .kind(),
            Interrupted
        );
        for i in [1, 5, 11] {
            let mut byte = [0];
            let at = index.blocks[i].offset + 8;
            file.read_exact_at(&mut byte, at).unwrap();
            byte[0] ^= 1;
            file.write_all_at(&byte, at).unwrap();
            assert_eq!(call(0..20, 4..9).err().unwrap().kind(), InvalidData);
            if !lease.frames.contains(&i) {
                assert_eq!(read(&lease).err().unwrap().kind(), InvalidData);
            }
            byte[0] ^= 1;
            file.write_all_at(&byte, at).unwrap();
        }
        lease.corrupt();
        assert_eq!(read(&lease).err().unwrap().kind(), InvalidData);
        lease.corrupt();
        file.set_len(index.blocks[11].offset + 2).unwrap();
        assert_eq!(call(0..20, 4..9).err().unwrap().kind(), UnexpectedEof);
        assert_eq!(read(&lease).err().unwrap().kind(), UnexpectedEof);
    }
}

const ARMS: [&str; 6] = ["forward", "shrink", "exact", "memory", "both", "extra"];

#[test]
#[ignore = "registered serial full-sequence diagnostics"]
fn registered_sequences() {
    let (index, _owner, sha) = fixture();
    let table = size_of::<std::io::IoSliceMut<'_>>();
    eprintln!("scope_index sha={sha} table={table}");
    for (case, demand, keep) in [
        ("owner", 13..79, 13..79),
        ("first", 0..257, 0..1),
        ("prefix", 0..257, 0..103),
        ("center", 0..257, 89..131),
        ("straddle", 0..257, 58..207),
        ("last", 0..257, 256..257),
        ("suffix", 0..257, 154..257),
        ("offset", 33..199, 37..188),
        ("two", 1..26, 15..16),
        ("three", 1..39, 15..16),
    ] {
        let windows = phases(demand.clone(), keep.clone());
        let caps: &[usize] = if matches!(case, "two" | "three") {
            &[8383]
        } else {
            &[6171, 8192, 32768, 65536, 131072, 262144]
        };
        for &cap in caps {
            for arm in ARMS {
                let mut work = Work::default();
                let ((slot, row, temporary), sample) = measure::track(|| {
                    open(
                        &index,
                        cap,
                        demand.clone(),
                        keep.clone(),
                        arm,
                        &mut work,
                        || Ok(()),
                    )
                    .unwrap()
                });
                ledger(&work);
                report(case, cap, arm, 0, row, temporary, sample);
                for (phase, span) in windows.iter().enumerate().skip(1) {
                    let mut work = Work::default();
                    let (row, sample) = measure::track(|| {
                        replay(&slot, span.clone(), arm, &mut work, || Ok(())).unwrap()
                    });
                    let temporary = Scratch::fixed(&row, false);
                    ledger(&work);
                    report(case, cap, arm, phase, row, temporary, sample);
                }
            }
        }
    }
}

#[test]
fn current_hit_empty_flanks_and_capacity_fallback() {
    let (index, _owner, _) = fixture();
    for arm in ARMS {
        let mut work = Work::default();
        let (slot, original, temp) =
            open(&index, 8383, 1..39, 15..16, arm, &mut work, || Ok(())).unwrap();
        assert_eq!(work.refused, matches!(arm, "both" | "memory"));
        assert!(temp.peak <= 8383);
        if work.refused {
            assert_eq!(temp.allocations, 3);
        }
        for span in [1..39, 1..10, 7..15, 16..32, 11..16, 15..27, 15..16] {
            let expected = slot.replay(span.clone(), || Ok(())).unwrap();
            let outcome =
                replay(&slot, span.clone(), arm, &mut Work::default(), || Ok(())).unwrap();
            assert_eq!(expected.digest(), outcome.digest());
            assert_eq!(expected.matched, outcome.matched);
            assert_eq!(expected.meter.transferred, outcome.meter.transferred);
            assert_eq!(expected.meter.groups, outcome.meter.groups);
            if arm != "forward" && span == slot.frames {
                assert_eq!(outcome.scratch, 0);
            }
            if span == (1..39) {
                assert_eq!(outcome.digest(), original.digest());
            }
        }
    }
}
