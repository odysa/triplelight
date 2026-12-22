//! A private worker under scan. The lease and its replay path stay identical.
mod measure;
mod plan;

use super::{
    super::{fixture, phases},
    DiskIndex, Lease, Mode, ResultRow, common, invalid, part, width,
};
use plan::{Group, Reader};
use std::{
    io::{self, IoSliceMut},
    ops::Range,
    os::unix::fs::FileExt,
};

#[derive(Default)]
struct Scratch {
    allocations: usize,
    volume: usize,
    maximum: usize,
    table: usize,
    peak: usize,
}

impl Scratch {
    fn add(&mut self, capacity: usize, table: usize) {
        self.allocations += usize::from(capacity != 0);
        self.volume += capacity;
        self.maximum = self.maximum.max(capacity);
        self.table = self.table.max(table);
        self.peak = self.peak.max(capacity + table);
    }

    fn fixed(row: &ResultRow, vector: bool) -> Self {
        let mut summary = Self::default();
        let views = if row.meter.groups == 0 {
            0
        } else if vector {
            3
        } else {
            1
        };
        summary.add(row.scratch, views * size_of::<IoSliceMut<'_>>());
        summary
    }
}

fn issue(
    index: &DiskIndex,
    group: Group,
    lease: &mut [u8],
    buffer: &mut [u8],
    row: &mut ResultRow,
    check: &mut impl FnMut() -> io::Result<()>,
) -> io::Result<()> {
    let Group {
        frames,
        source,
        target,
        temporary,
        ..
    } = group;
    let held = &mut lease[target];
    let compact = buffer.get_mut(..temporary).ok_or_else(invalid)?;
    row.meter.compact(
        &mut &index.file,
        index.blocks[frames.start].offset,
        compact,
        source.start,
        held,
        check,
    )?;
    for i in frames.clone() {
        check()?;
        let raw = part(index, frames.start, i..i + 1);
        let bytes = if raw.end <= source.start {
            &compact[raw]
        } else if raw.start >= source.end {
            &compact[raw.start - source.len()..raw.end - source.len()]
        } else if raw.start >= source.start && raw.end <= source.end {
            &held[raw.start - source.start..raw.end - source.start]
        } else {
            return Err(invalid());
        };
        row.verify(index, i, bytes)?;
    }
    Ok(())
}

fn acquire(
    index: &DiskIndex,
    cap: usize,
    demand: Range<usize>,
    keep: Range<usize>,
    aligned: bool,
    mut check: impl FnMut() -> io::Result<()>,
) -> io::Result<(Lease<'_>, ResultRow, Scratch)> {
    if !(6171..=262144).contains(&cap)
        || !index.supports_lanes()
        || index.projected
        || demand.is_empty()
        || demand.end > index.blocks.len()
        || keep.is_empty()
        || common(&demand, &keep) != keep
        || index
            .blocks
            .windows(2)
            .any(|b| b[0].offset.checked_add(u64::from(b[0].length)) != Some(b[1].offset))
    {
        return Err(invalid());
    }
    let slot = width(index, keep.clone());
    if slot > 131072 - 176 {
        return Err(invalid());
    }
    let scratch = cap.min(width(index, demand.clone()));
    let mut row = ResultRow {
        slot,
        scratch,
        ..ResultRow::default()
    };
    let mut buffers = Scratch::default();
    check()?;
    let mut cursor = Reader::new(index, cap, demand, keep.clone(), aligned);
    let mut data = vec![0; slot];
    if data.capacity() != slot {
        return Err(invalid());
    }
    while let Some(phase) = cursor.phase(scratch)? {
        check()?;
        let mut bytes = vec![0; phase.temporary];
        if bytes.capacity() + phase.table > scratch {
            return Err(invalid());
        }
        buffers.add(bytes.capacity(), phase.table);
        while cursor.start() < phase.stop {
            let group = cursor.next().ok_or_else(invalid)?;
            issue(index, group, &mut data, &mut bytes, &mut row, &mut check)?;
        }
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

fn report(
    case: &str,
    cap: usize,
    arm: &str,
    phase: usize,
    row: ResultRow,
    buffers: Scratch,
    heap: measure::Sample,
) {
    let Scratch {
        allocations,
        volume,
        maximum,
        table,
        peak,
    } = buffers;
    let measure::Sample {
        peak: heap_peak,
        requested,
        live,
    } = heap;
    eprintln!(
        "space allocations={allocations} volume={volume} maximum={maximum} table={table} peak={peak} heap_peak={heap_peak} heap_volume={requested} live={live}"
    );
    super::super::write_receipt(case, cap, arm, phase, row);
}

#[test]
fn bounded_phase_and_infeasible_capacity() {
    let (index, _owner, _) = fixture();
    for align in [false, true] {
        let mut reader = Reader::new(&index, 8383, 1..39, 15..16, align);
        assert!(reader.phase(8382).is_err());
        let first = reader.phase(8383).unwrap().unwrap();
        assert_eq!((first.stop, first.temporary, first.table), (14, 8383, 0));
        let _ = reader.next();
        let middle = reader.phase(8383).unwrap().unwrap();
        assert_eq!(
            (middle.stop, middle.temporary, middle.table),
            (26, 7849, 48)
        );
        let _ = reader.next();
        let last = reader.phase(8383).unwrap().unwrap();
        assert_eq!((last.stop, last.temporary, last.table), (39, 8383, 0));
        for keep in [0..3, 30..40, 7..7] {
            assert!(acquire(&index, 8383, 1..39, keep, align, || Ok(())).is_err());
        }
    }
}

#[test]
fn early_exit_and_corruption() {
    for align in [false, true] {
        let (index, file, _) = fixture();
        for stop in [1, 2, 3, 5, 17, 25, 40] {
            let mut steps = 0;
            let aborted = acquire(&index, 8383, 1..39, 15..16, align, || {
                steps += 1;
                if steps == stop {
                    Err(io::ErrorKind::Interrupted.into())
                } else {
                    Ok(())
                }
            });
            assert_eq!(aborted.err().unwrap().kind(), io::ErrorKind::Interrupted);
        }
        let (mut lease, row, _) = acquire(&index, 8383, 1..39, 15..16, align, || Ok(())).unwrap();
        assert_eq!(
            lease.replay(1..39, || Ok(())).unwrap().digest(),
            row.digest()
        );
        lease.corrupt();
        assert_eq!(
            lease.replay(1..39, || Ok(())).err().unwrap().kind(),
            io::ErrorKind::InvalidData
        );
        for i in [14, 15, 16] {
            let offset = index.blocks[i].offset + 10;
            let mut one = [0];
            file.read_exact_at(&mut one, offset).unwrap();
            one[0] ^= 1;
            file.write_all_at(&one, offset).unwrap();
            let failed = acquire(&index, 8383, 1..39, 15..16, align, || Ok(()));
            assert_eq!(failed.err().unwrap().kind(), io::ErrorKind::InvalidData);
            one[0] ^= 1;
            file.write_all_at(&one, offset).unwrap();
        }
        file.set_len(index.blocks[15].offset + 1).unwrap();
        let short = acquire(&index, 8383, 1..39, 15..16, align, || Ok(()));
        assert_eq!(short.err().unwrap().kind(), io::ErrorKind::UnexpectedEof);
    }
}

#[test]
#[ignore = "registered serial temporary capacity transfer"]
fn registered_scopes() {
    let (index, _owner, sha) = fixture();
    let table = size_of::<IoSliceMut<'_>>();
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
        let requests = phases(demand.clone(), keep.clone());
        let caps: &[usize] = if matches!(case, "two" | "three") {
            &[8383]
        } else {
            &[6171, 8192, 32768, 65536, 131072, 262144]
        };
        for &cap in caps {
            for arm in ["copy", "vector", "forward", "aligned"] {
                let direct = matches!(arm, "forward" | "aligned");
                let ((lease, row, buffers), sample) = measure::track(|| {
                    if direct {
                        acquire(
                            &index,
                            cap,
                            demand.clone(),
                            keep.clone(),
                            arm == "aligned",
                            || Ok(()),
                        )
                        .unwrap()
                    } else {
                        let mode = if arm == "copy" {
                            Mode::Copy
                        } else {
                            Mode::Vector
                        };
                        let (held, row) = Lease::acquire(
                            &index,
                            cap,
                            demand.clone(),
                            Some(keep.clone()),
                            mode,
                            || Ok(()),
                        )
                        .unwrap();
                        let charge = Scratch::fixed(&row, mode == Mode::Vector);
                        (held, row, charge)
                    }
                });
                report(case, cap, arm, 0, row, buffers, sample);
                for (phase, span) in requests.iter().enumerate().skip(1) {
                    let (row, sample) =
                        measure::track(|| lease.replay(span.clone(), || Ok(())).unwrap());
                    let buffers = Scratch::fixed(&row, false);
                    report(case, cap, arm, phase, row, buffers, sample);
                }
            }
        }
    }
}
