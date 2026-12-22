//! The counting wrapper sees actual Read and Seek calls. Directory
//! accounting and predicted bounds are computed by the reader itself.
#[path = "degree.rs"]
pub(crate) mod degree;
#[path = "group.rs"]
pub(crate) mod group;
#[path = "join.rs"]
pub(crate) mod join;
#[path = "prefix.rs"]
pub(crate) mod prefix;
#[path = "reach.rs"]
pub(crate) mod reach;
use crate::{
    contract::{Triple, Work, ORDERS},
    paged::{Archive, Query, Retain, Schedule, Traffic},
    Digest,
};
use std::{
    fs::File,
    io::{self, Read, Seek, SeekFrom},
    time::Instant,
};

struct Meter {
    file: File,
    bytes: u64,
    reads: u64,
    seeks: u64,
}

impl Read for Meter {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        self.reads += 1;
        let n = self.file.read(out)?;
        self.bytes += n as u64;
        Ok(n)
    }
}
impl Seek for Meter {
    fn seek(&mut self, pos: SeekFrom) -> io::Result<u64> {
        self.seeks += 1;
        self.file.seek(pos)
    }
}

fn storage_bytes() -> Option<u64> {
    let stats = std::fs::read_to_string("/proc/self/io").ok()?;
    stats
        .lines()
        .find_map(|line| line.strip_prefix("read_bytes: ")?.parse().ok())
}

fn finish(mut digest: Digest) -> u64 {
    digest.word(0);
    digest.word(digest.count);
    digest.hash
}

pub(super) fn projection(s: &Schedule) -> String {
    let c = &s.projection;
    let a = &s.synthesis;
    let b = &s.screening;
    format!(
        r#","axis_pages":{},"axis_bytes":{},"axis_ids":{},"axis_rejected":{},"peak_axis_bytes":{},"generated_parts":{},"generated_slots":{},"generated_literals":{},"expanded_slots":{},"link_bytes":{},"representatives":{},"rank_planes":{},"rank_reads":{},"peak_rank_bytes":{},"reorder_reads":{},"reorder_slots":{},"private_fields":{},"private_bytes":{},"private_ids":{},"private_literals":{},"private_keys":{},"screen_records":{},"screen_metadata":{},"screen_tests":{},"screen_joint":{},"screen_rejected":{},"screen_rows":{},"screen_subtree_bytes":{}"#,
        c.pages,
        c.bytes,
        c.ids,
        c.rejected,
        c.peak,
        a.parts,
        a.rows,
        a.literals,
        a.expanded,
        a.link_bytes,
        a.representatives,
        a.planes,
        a.reads,
        a.peak,
        a.reorder_reads,
        a.reorder_slots,
        a.local.fields,
        a.local.bytes,
        a.local.ids,
        a.local.literals,
        a.local.keys,
        b.records,
        b.metadata,
        b.tests,
        b.joint,
        b.rejects,
        b.rows,
        b.bytes,
    )
}

fn variant(arm: &str) -> Option<crate::adaptive::Traversal> {
    use crate::adaptive::RunOrder;
    let order = match arm.split_once('_')?.1 {
        "direct" => RunOrder::Stored,
        "rotated" => RunOrder::Rotated,
        "minimum" => RunOrder::Minimum,
        "forward" => RunOrder::Forward,
        "physical" => RunOrder::Physical,
        _ => unreachable!(),
    };
    Some(crate::adaptive::Traversal {
        order,
        ..Default::default()
    })
}

fn traversal(s: &Schedule) -> String {
    let Some(t) = &s.traversal else {
        return String::new();
    };
    format!(
        r#","walk_parts":{},"walk_slots":{},"walk_runs":{},"walk_chosen":{},"walk_intervals":{},"walk_prefix_intervals":{},"walk_trees":{},"walk_native":{},"walk_reverse":{},"walk_refills":{},"walk_copies":{},"walk_literal_reads":{},"walk_comparisons":{},"walk_updates":{},"walk_packed_reads":{},"walk_cache_reads":{},"walk_cursor_bytes":{},"walk_peak_cursor_bytes":{},"walk_peak_parts_bytes":{},"walk_peak_stream_bytes":{},"walk_peak_control_bytes":{}"#,
        t.parts,
        t.slots,
        t.runs,
        t.chosen,
        t.intervals,
        t.prefix_intervals,
        t.trees,
        t.native,
        t.reverse,
        t.refills,
        t.copies,
        t.literal_reads,
        t.comparisons,
        t.updates,
        t.packed_reads,
        t.cache_reads,
        t.cursor_bytes,
        t.peak_cursor_bytes,
        t.peak_parts_bytes,
        t.peak_stream_bytes,
        t.peak_control_bytes
    ) + &format!(
        r#","walk_peers":{},"walk_natural":{},"walk_splits":{},"walk_jumps":{},"walk_followed":{},"walk_jump_reads":{},"walk_span":{},"walk_steps":{},"walk_table_reads":{},"walk_table_entries":{},"walk_setup_reads":{},"walk_peak_table_bytes":{},"walk_private_fields":{},"walk_private_bytes":{},"walk_private_ids":{},"walk_private_literals":{},"walk_private_keys":{}"#,
        t.peers,
        t.natural,
        t.splits,
        t.jumps,
        t.followed,
        t.jump_reads,
        t.span,
        t.steps,
        t.table_reads,
        t.table_entries,
        t.setup_reads,
        t.peak_table_bytes,
        t.local.fields,
        t.local.bytes,
        t.local.ids,
        t.local.literals,
        t.local.keys,
    )
}

/// Separate, untimed correctness process. The caller supplies a
/// maximum source size and launches it only for bounded fixtures.
pub(super) fn truth(mut rows: Vec<Triple>, trace: Option<&str>) {
    for (i, order) in ORDERS.into_iter().enumerate() {
        rows.sort_unstable_by_key(|row| order.map(|k| row[k]));
        let mut digest = Digest::default();
        for &row in &rows {
            digest.row(row);
        }
        let count = digest.count;
        let hash = finish(digest);
        println!(r#"{{"order":{i},"rows":{count},"hash":{hash}}}"#);
        if let Some(path) = trace {
            prefix::answers(path, i, &rows).unwrap();
        }
    }
}

pub(super) fn probe(path: &str, rank: usize, batch: usize, arm: &str) -> io::Result<()> {
    let order = ORDERS[rank];
    let file = File::open(path)?;
    let length = file.metadata()?.len();
    let mut meter = Meter {
        file,
        reads: 0,
        seeks: 0,
        bytes: 0,
    };
    let mut traffic = Traffic::default();
    let hold = Retain::parse(arm);
    if hold.is_none() {
        traffic.schedule.traversal = variant(arm);
    }
    let mut digest = Digest::default();
    let mut previous = None;
    let query = Query::new(order, &[], 0, None)?;
    let before = storage_bytes();
    let start = Instant::now();
    let mut archive = Archive::open(&mut meter, &mut traffic)?;
    let mut emit = |row: Triple| {
        let key = order.map(|i| row[i]);
        assert!(
            previous.is_none_or(|last| last < key),
            "incorrect global order"
        );
        previous = Some(key);
        digest.row(row)
    };
    let held = if let Some(plan) = hold {
        Some(crate::paged::retained_scan(
            &mut archive,
            query,
            batch,
            &mut traffic,
            plan,
            &mut emit,
        )?)
    } else {
        archive.buffered(query, batch, &mut traffic, &mut emit)?;
        None
    };
    let ns = start.elapsed().as_nanos();
    let storage = before
        .and_then(|n| storage_bytes()?.checked_sub(n))
        .map_or_else(|| "null".into(), |n| n.to_string());
    let count = digest.count;
    let hash = finish(digest);
    let Traffic {
        directory,
        images,
        leaves,
        parts,
        local,
        schedule,
    } = traffic;
    let Work {
        read_bytes,
        decoded,
        buffered,
        sorted,
    } = local;
    let mut extra = projection(&schedule) + &traversal(&schedule);
    if let Some(report) = held {
        extra += &report.summary();
    }
    let Schedule {
        directory_calls,
        reopened,
        repeated_bytes,
        upper_bytes,
        ranges,
        staged,
        direct,
        pushes,
        peak_heads,
        peak_rows,
        peak_queue_bytes,
        ..
    } = schedule;
    let upper = u128::from(directory) + upper_bytes;
    let Meter {
        bytes,
        reads,
        seeks,
        ..
    } = meter;
    assert_eq!(bytes, images + directory);
    assert_eq!(length + repeated_bytes, bytes);
    assert_eq!(seeks, leaves + directory_calls);
    assert!(reads >= seeks && u128::from(bytes) <= upper);
    assert_eq!(count, staged + direct);
    println!(
        r#"{{"order":{rank},"batch":{batch},"rows":{count},"hash":{hash},"ns":{ns},"file_bytes":{length},"file_reads":{reads},"file_seeks":{seeks},"file_read_bytes":{bytes},"storage_bytes":{storage},"upper_bytes":{upper},"directory_calls":{directory_calls},"directory_bytes":{directory},"window_reads":{leaves},"window_bytes":{images},"parts_opened":{parts},"reopened":{reopened},"repeat_bytes":{repeated_bytes},"ranges":{ranges},"staged":{staged},"direct":{direct},"pushes":{pushes},"peak_heads":{peak_heads},"peak_pending_rows":{peak_rows},"peak_queue_bytes":{peak_queue_bytes},"local_read_bytes":{read_bytes},"decoded":{decoded},"buffered":{buffered},"sorted":{sorted}{extra}}}"#
    );
    Ok(())
}
