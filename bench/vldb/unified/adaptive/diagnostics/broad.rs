//! Build once, then verify all four readers row by row against sorted
//! raw SPO before measuring any separate reader and packet order.
use crate::{
    adaptive::{BuildBill, Policy, Relation, SortPlan, Strategy, Sweep, SweepBill, SweepPlan},
    contract::{Index, Triple, Work, ORDERS},
};
use std::{
    fs,
    io::{self, BufWriter, Write},
    time::Instant,
};

#[derive(Clone, Copy)]
struct Request {
    index: usize,
    rank: usize,
    value: Option<u64>,
}

fn trace(path: &str) -> io::Result<Vec<Request>> {
    let bytes = fs::read(path)?;
    let (records, rest) = bytes.as_chunks::<24>();
    assert!(!records.is_empty() && rest.is_empty());
    Ok(records
        .iter()
        .enumerate()
        .map(|(index, raw)| {
            let [rank, n, value]: Triple = std::array::from_fn(|j| {
                u64::from_le_bytes(raw[8 * j..8 * j + 8].try_into().unwrap())
            });
            assert!(rank < 6 && n <= 1 && (n != 0 || value == 0));
            Request {
                index,
                rank: rank as usize,
                value: (n == 1).then_some(value),
            }
        })
        .collect())
}

fn account(bill: BuildBill) {
    let BuildBill {
        slot_rows,
        slot_bytes,
        scratch_peak,
        seen_bytes,
        groups,
        segments,
        subjects,
        objects,
        predicates,
    } = bill;
    println!(
        r#"{{"slot_rows":{slot_rows:?},"slot_bytes":{slot_bytes},"scratch_peak":{scratch_peak},"seen_bytes":{seen_bytes},"groups":{groups},"segments":{segments},"subjects":{subjects},"objects":{objects},"predicates":{predicates}}}"#
    );
}

fn build(data: &str, layout: &str, dest: &str, staging: Option<SortPlan>) -> io::Result<()> {
    let input = Instant::now();
    let rows = crate::source(data);
    let load_ns = input.elapsed().as_nanos();
    let count = rows.len();
    let (strategy, band_bits) = match layout {
        "anchors" => (Strategy::Anchors, None),
        "bands" => (Strategy::Bands, None),
        "one" => (Strategy::Anchors, Some(0)),
        "wide" => (Strategy::Anchors, Some(10)),
        _ => return Err(io::ErrorKind::InvalidInput.into()),
    };
    let policy = Policy {
        strategy,
        band_bits,
        ..Default::default()
    };
    let start = Instant::now();
    let (index, cost) = if let Some(plan) = staging {
        let (index, cost) = Relation::assemble(&rows, policy, plan)?;
        (index, Some(cost))
    } else {
        (Relation::with_policy(&rows, policy, |_, _, _| 1), None)
    };
    let constructor_ns = start.elapsed().as_nanos();
    drop(rows);
    if let Some(cost) = cost {
        account(cost);
    }
    let mut out = BufWriter::new(fs::File::create_new(dest)?);
    let start = Instant::now();
    index.write(&mut out)?;
    out.flush()?;
    let write_ns = start.elapsed().as_nanos();
    let size = index.size();
    let bytes = out.get_ref().metadata()?.len();
    assert_eq!(
        bytes,
        size.payload + size.navigation + size.framing + size.replicas
    );
    println!(
        r#"{{"load_ns":{load_ns},"constructor_ns":{constructor_ns},"write_ns":{write_ns},"rows":{count},"bytes":{bytes},"payload":{},"navigation":{},"framing":{},"replicas":{}}}"#,
        size.payload, size.navigation, size.framing, size.replicas
    );
    Ok(())
}

fn visit(
    relation: &Relation,
    query: Request,
    plan: SweepPlan,
    cap: usize,
    reference: Option<&[Triple]>,
) {
    let order = ORDERS[query.rank];
    let request = Sweep {
        order,
        prefix: query.value.as_slice(),
        lo: 0,
        hi: None,
        plan,
    };
    let mut w = Work::default();
    let mut bill = SweepBill::new(cap);
    let mut fold = 0u64;
    let mut rows = 0;
    let start = Instant::now();
    relation.sweep(request, &mut w, &mut bill, &mut |row| {
        if let Some(expected) = reference {
            assert_eq!(expected[rows], row);
        }
        rows += 1;
        for id in row {
            fold = fold.rotate_left(7).wrapping_add(id);
        }
        true
    });
    let ns = start.elapsed().as_nanos();
    let index = query.index;
    if let Some(expected) = reference {
        assert_eq!(rows, expected.len());
        println!(r#"{{"index":{index},"plan":"{plan:?}","rows":{rows},"fold":{fold}}}"#);
        return;
    }
    let Work {
        decoded,
        sorted,
        buffered,
        read_bytes,
    } = w;
    let SweepBill {
        space,
        window,
        heads,
        tails,
        heap,
        ties,
        runs,
        bursts,
        empty,
        probes,
        retired,
        controls,
        inspected,
        predicates,
        fallback,
    } = bill;
    println!(
        r#"{{"index":{index},"plan":"{plan:?}","rows":{rows},"fold":{fold},"ns":{ns},"decoded":{decoded},"sorted":{sorted},"buffered":{buffered},"read_bytes":{read_bytes},"heads":{heads},"tails":{tails},"heap":{heap},"ties":{ties},"runs":{runs},"bursts":{bursts},"empty":{empty},"probes":{probes},"retired":{retired},"controls":{controls},"inspected":{inspected},"predicates":{predicates},"fallback":{fallback},"band_limit":{limit},"band_live":{live},"band_peak":{peak},"band_allocated":{allocated},"band_writes":{writes},"band_fallback":{band_fallback},"band_direct":{direct},"band_batches":{batches},"band_links":{links},"band_oversized":{oversized},"band_refused":{refused},"band_bits":{bits},"band_segments":{segments},"band_steps":{steps},"band_changes":{changes},"band_crossed":{crossed},"full_groups":{full_groups},"full_slots":{full_slots},"missing_groups":{missing_groups},"holes":{holes},"local_reads":{local_reads},"full_segments":{full_segments},"full_entries":{full_entries},"search_segments":{search_segments},"search_entries":{search_entries},"search_calls":{search_calls},"search_reads":{search_reads},"win_followers":{win_followers},"win_cells":{win_cells},"win_clusters":{win_clusters},"win_rows":{win_rows},"win_advances":{win_advances},"win_reads":{win_reads},"win_writes":{win_writes},"win_bytes":{win_bytes},"win_fixed":{win_fixed},"win_refused":{win_refused},"win_cached":{win_cached},"win_cached_rows":{win_cached_rows},"win_rebuilt":{win_rebuilt},"win_replayed":{win_replayed}}}"#,
        limit = space.limit,
        live = space.live,
        peak = space.peak,
        allocated = space.allocated,
        writes = space.writes,
        band_fallback = space.fallback,
        direct = space.direct,
        batches = space.batches,
        links = space.links,
        oversized = space.oversized,
        refused = space.refused,
        bits = space.bits,
        segments = space.segments,
        steps = space.steps,
        changes = space.changes,
        crossed = space.crossed,
        full_groups = space.full_groups,
        full_slots = space.full_slots,
        missing_groups = space.missing_groups,
        holes = space.holes,
        local_reads = space.local_reads,
        full_segments = space.full_segments,
        full_entries = space.full_entries,
        search_segments = space.search_segments,
        search_entries = space.search_entries,
        search_calls = space.search_calls,
        search_reads = space.search_reads,
        win_followers = window.followers,
        win_cells = window.cells,
        win_clusters = window.clusters,
        win_rows = window.rows,
        win_advances = window.advances,
        win_reads = window.reads,
        win_writes = window.writes,
        win_bytes = window.bytes,
        win_fixed = window.fixed,
        win_refused = window.refused,
        win_cached = window.cached,
        win_cached_rows = window.cached_rows,
        win_rebuilt = window.rebuilt,
        win_replayed = window.replayed,
    );
}

fn proof(source: &str, relation: &Relation, queries: &[Request], cap: usize, plans: &[SweepPlan]) {
    let mut rows = crate::source(source);
    let mut current = 0;
    for &query in queries {
        let order = ORDERS[query.rank];
        if query.rank != current {
            rows.sort_unstable_by_key(|r| order.map(|c| r[c]));
            current = query.rank;
        }
        let target = if let Some(id) = query.value {
            let start = rows.partition_point(|r| r[order[0]] < id);
            let end = rows.partition_point(|r| r[order[0]] <= id);
            &rows[start..end]
        } else {
            &rows[..]
        };
        for &plan in plans {
            visit(relation, query, plan, cap, Some(target));
        }
    }
}

pub(super) fn run(
    path: &str,
    mode: &str,
    mut args: impl Iterator<Item = String>,
) -> io::Result<()> {
    let setting = args.next().unwrap();
    let file = args.next().unwrap();
    if let Some(route) = mode.strip_prefix("build") {
        assert!(args.next().is_none());
        let staging = if route.is_empty() {
            None
        } else {
            Some(
                SortPlan::ALL
                    .into_iter()
                    .find(|p| format!("_{p:?}") == route)
                    .ok_or(io::ErrorKind::InvalidInput)?,
            )
        };
        return build(path, &setting, &file, staging);
    }
    let cap = setting.parse().unwrap();
    let mut queries = trace(&file)?;
    let start = Instant::now();
    let image = fs::read(path)?;
    let bytes = image.len();
    let read_ns = start.elapsed().as_nanos();
    let start = Instant::now();
    let relation = Relation::open(&image)?;
    drop(image);
    let open_ns = start.elapsed().as_nanos();
    println!(r#"{{"read_ns":{read_ns},"open_ns":{open_ns},"bytes":{bytes}}}"#);
    if matches!(mode, "proof" | "runs" | "dense" | "windows" | "chains") {
        let plans: &[SweepPlan] = match mode {
            "proof" => &SweepPlan::ALL,
            "runs" => &SweepPlan::RUNS,
            "dense" => &SweepPlan::DENSE,
            "windows" => &SweepPlan::WINDOWS,
            _ => &SweepPlan::CHAINS,
        };
        let source = args.next().unwrap();
        proof(&source, &relation, &queries, cap, plans);
    } else {
        match args.next().as_deref() {
            Some("forward") => (),
            Some("reverse") => queries.reverse(),
            _ => return Err(io::ErrorKind::InvalidInput.into()),
        }
        let plan = SweepPlan::ALL
            .into_iter()
            .chain(SweepPlan::RUNS)
            .chain(SweepPlan::DENSE)
            .chain(SweepPlan::WINDOWS)
            .chain(SweepPlan::CHAINS)
            .find(|p| format!("{p:?}") == mode)
            .ok_or(io::ErrorKind::InvalidInput)?;
        for query in queries {
            visit(&relation, query, plan, cap, None);
        }
    }
    assert!(args.next().is_none());
    Ok(())
}
