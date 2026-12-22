//! One weighted batch with explicit duplicate replay and layer receipts.
use super::{Archive, Meter, Traffic};
use crate::{
    adaptive::{Access, Delivery, Expansion, Flow, Residency, Totals},
    paged::{
        proved, reach, retained, Account, Billing, Claims, Epoch, Proofs, Propagation, Round,
        Search, Tariff,
    },
};
use std::{
    fs::{self, File},
    io,
    time::Instant,
};

fn number(bytes: &[u8]) -> u64 {
    u64::from_le_bytes(bytes[..8].try_into().unwrap())
}

pub(crate) fn probe(path: &str, method: &str, trace: &str) -> io::Result<()> {
    let (method, delivery) = match method.split_once('+') {
        None => (method, None),
        Some((base, suffix)) => {
            let plan = match suffix {
                "events" => Delivery::Events,
                "segments" => Delivery::Segments,
                "compact" => Delivery::Compact,
                "funded" => Delivery::Funded,
                "classes" => Delivery::Classes,
                "lanes" => Delivery::Lanes,
                "cover" => Delivery::Cover,
                _ => return Err(io::ErrorKind::InvalidInput.into()),
            };
            (base, Some(plan))
        }
    };
    let data = fs::read(trace)?;
    assert!(data.len() >= 16);
    let predicate = number(&data);
    let star = match number(&data[8..]) {
        0 => false,
        1 => true,
        _ => panic!("invalid closure"),
    };
    let (rows, tail) = data[16..].as_chunks::<24>();
    assert!(tail.is_empty());
    let pairs: Vec<_> = rows.iter().map(|r| [number(r), number(&r[8..])]).collect();
    let expansion = match method {
        "reach_neighbors"
        | "reach_reject"
        | "reach_occupied"
        | "reach_cardinality"
        | "reach_shared_output"
        | "reach_siblings"
        | "reach_cache"
        | "reach_pair"
        | "reach_shared"
        | "reach_prune"
        | "reach_choose"
        | "reach_forced"
        | "joint_cache"
        | "joint_delay"
        | "joint_layer"
        | "joint_label"
        | "joint_line"
        | "route_local"
        | "route_handles"
        | "route_links"
        | "route_light"
        | "route_full"
        | "route_strict" => Expansion::Neighbors,
        "reach_split" => Expansion::Split,
        "reach_exact" | "reach_packed" | "reach_fold" | "joint_exact" | "route_packed" => {
            Expansion::Exact
        }
        "reach_density" | "reach_serial" => Expansion::Density,
        _ => unreachable!(),
    };
    let access = match method {
        "route_handles" | "route_packed" => Access::Handles,
        "route_links" => Access::Links,
        "route_light" => Access::Paid(12),
        "route_full" => Access::Paid(80),
        "route_strict" => Access::Paid(256),
        _ => Access::Local,
    };
    let search = Search {
        access,
        predicate,
        star,
        expansion,
        serial: method == "reach_serial",
    };
    let mut meter = Meter {
        file: File::open(path)?,
        bytes: 0,
        reads: 0,
        seeks: 0,
    };
    let mut t = Traffic::default();
    let started = Instant::now();
    let mut archive = Archive::open(&mut meter, &mut t)?;
    let billing = match method {
        "reach_cache" | "joint_cache" => Some(Billing::Matched),
        "reach_pair" => Some(Billing::Paired),
        "reach_shared" | "reach_packed" => Some(Billing::Shared),
        "reach_prune" => Some(Billing::Prune),
        "reach_choose" | "reach_fold" | "joint_delay" => Some(Billing::Choose),
        "reach_forced" => Some(Billing::Forced),
        "joint_layer" => Some(Billing::Combined(Tariff::Layer(4096))),
        "joint_label" | "route_local" | "route_handles" | "route_links" | "route_packed"
        | "route_light" | "route_full" | "route_strict" => {
            Some(Billing::Combined(Tariff::Position(8)))
        }
        "joint_line" | "joint_exact" => Some(Billing::Combined(Tariff::Position(64))),
        _ => None,
    };
    let strategy = match method {
        "reach_neighbors" if delivery.is_some() => Some(Propagation::Bounds),
        "reach_reject" => Some(Propagation::Reject),
        "reach_occupied" => Some(Propagation::Occupied),
        "reach_cardinality" => Some(Propagation::Cardinality),
        "reach_shared_output" => Some(Propagation::Shared),
        "reach_siblings" => Some(Propagation::Siblings),
        _ => None,
    };
    if delivery.is_some() && strategy.is_none() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let (accepted, flow, rounds, epochs, residency, claims, transmission) =
        if let Some(plan) = billing {
            let Account {
                accepted,
                epochs,
                residency,
                flow,
            } = retained(&mut archive, search, &pairs, plan, &mut t)?;
            (
                accepted,
                flow,
                Vec::new(),
                epochs,
                residency,
                Claims::default(),
                Totals::default(),
            )
        } else {
            let Proofs {
                accepted,
                rounds,
                flow,
                claims,
                transmission,
            } = if let Some(plan) = strategy {
                proved(&mut archive, search, &pairs, plan, delivery, &mut t)?
            } else {
                reach(&mut archive, search, &pairs, &mut t)?
            };
            (
                accepted,
                flow,
                rounds,
                Vec::new(),
                Residency::default(),
                claims,
                transmission,
            )
        };
    let mass: u128 = accepted
        .iter()
        .map(|&i| u128::from(number(&rows[i][16..])))
        .sum();
    let ns = started.elapsed().as_nanos();
    let mut extra = if strategy.is_some() || method == "reach_neighbors" {
        receipt(claims, &t)
    } else {
        String::new()
    };
    if delivery.is_some() {
        extra.push_str(&events(transmission));
    }
    let Meter {
        bytes,
        reads,
        seeks,
        ..
    } = meter;
    let Traffic {
        directory,
        images,
        leaves,
        local: w,
        schedule,
        ..
    } = t;
    assert_eq!(bytes, directory + images);
    assert_eq!(seeks, leaves + schedule.directory_calls);
    let Flow {
        words,
        budget,
        terminals,
        tested,
        direct,
        complete,
        pruned,
        thresholds,
        entries,
    } = flow;
    let layers: usize = rounds.iter().map(|r| 2 * r.selected.len()).sum::<usize>()
        + epochs
            .iter()
            .flat_map(|e| e.advance)
            .map(|v| v.count_ones() as usize)
            .sum::<usize>();
    let count = rounds.len() + epochs.len();
    let route = method.starts_with("route_");
    if route {
        let Residency {
            vertices,
            slots,
            links,
            groups,
            retained,
            lookups,
            probes,
            hits,
            ranks,
            emitted,
            considered,
            floor,
            setup,
            allowance,
        } = residency;
        extra = format!(
            r#","vertices":{vertices},"slots":{slots},"links":{links},"groups":{groups},"retained":{retained},"lookups":{lookups},"probes":{probes},"hits":{hits},"ranks":{ranks},"emitted":{emitted},"considered":{considered},"floor":{floor},"setup":{setup},"allowance":{allowance}"#
        );
    }
    println!(
        r#"{{"ns":{ns},"bytes":{bytes},"reads":{reads},"seeks":{seeks},"images":{images},"directory":{directory},"leaves":{leaves},"layers":{layers},"rounds":{count},"mass":{mass},"accepted":{accepted:?},"words":{words},"budget":{budget},"terminals":{terminals},"tested":{tested},"direct":{direct},"complete":{complete},"pruned":{pruned},"thresholds":{thresholds},"entries":{entries},"decoded":{},"sorted":{},"buffered":{},"local_read_bytes":{}{extra}}}"#,
        w.decoded, w.sorted, w.buffered, w.read_bytes
    );
    for Round {
        selected,
        frontier,
        positions,
        reached,
        inserted,
        exhausted,
        bytes,
        leaves,
        blocks,
    } in rounds
    {
        println!(
            r#"{{"selected":{selected:?},"frontier":{frontier:?},"positions":{positions:?},"reached":{reached:?},"inserted":{inserted:?},"exhausted":{exhausted:?},"bytes":{bytes},"leaves":{leaves},"blocks":{blocks}}}"#
        );
    }
    for Epoch {
        active,
        advance,
        missing,
        opened,
        paid,
        dual,
        forced,
        residual,
        digest,
        visited,
        executed,
        positions,
        work,
    } in epochs
    {
        let extra = if route || method.starts_with("joint_") {
            format!(r#","positions":{positions},"work":{work}"#)
        } else {
            String::new()
        };
        println!(
            r#"{{"active":{active:?},"advance":{advance:?},"missing":{missing},"opened":{opened},"paid":{paid},"dual":{dual},"forced":{forced},"residual":{residual},"digest":{digest},"visited":{visited},"executed":{executed}{extra}}}"#
        );
    }
    Ok(())
}

fn receipt(claims: Claims, t: &Traffic) -> String {
    let Claims {
        examined,
        reconsidered,
        empty,
        certain,
        covered,
        subtrees,
        rows,
        regions,
        intervals,
        inputs,
        counters,
        counted,
        digest,
        arrivals,
        checked,
        labels,
        implied,
        surplus,
        peak,
    } = claims;
    let metadata = t.schedule.screening.metadata;
    let records = t.schedule.screening.records;
    format!(
        r#","examined":{examined},"reconsidered":{reconsidered},"empty":{empty},"certain":{certain},"covered":{covered},"skipped_subtree_bytes":{subtrees},"skipped_rows":{rows},"regions":{regions},"intervals":{intervals},"inputs":{inputs},"counts":{counters},"counted":{counted},"arrival_digest":{digest},"arrivals":{arrivals},"checked":{checked},"labels":{labels},"implied":{implied},"surplus":{surplus},"peak_children":{peak},"screen_metadata":{metadata},"screen_records":{records}"#
    )
}

fn events(stats: Totals) -> String {
    let Totals {
        event_parts,
        selected,
        ignored,
        ordinary,
        contacts,
        emitted,
        probes,
        groups,
        tables,
        cached,
        hits,
        reads,
        writes,
        peak,
        matrix,
    } = stats;
    format!(
        r#","event_parts":{event_parts},"selected_events":{selected},"ignored_events":{ignored},"ordinary":{ordinary},"contacts":{contacts},"emitted":{emitted},"probes":{probes},"groups":{groups:?},"tables":{tables},"cached":{cached},"hits":{hits},"table_reads":{reads},"table_writes":{writes},"peak_table":{peak},"factor_parts":{factor_parts},"factor_rows":{factor_rows:?},"factor_ranks":{factor_ranks},"factor_updates":{factor_updates},"factor_active":{factor_active},"factor_classes":{factor_classes},"factor_columns":{factor_columns},"factor_chosen":{factor_chosen},"factor_row_terms":{factor_row_terms},"factor_hybrid":{factor_hybrid},"factor_strict":{factor_strict},"factor_deposits":{factor_deposits},"factor_tests":{factor_tests},"factor_arcs":{factor_arcs},"factor_frozen":{factor_frozen},"factor_planning":{factor_planning},"factor_splits":{factor_splits},"factor_reads":{factor_reads},"factor_writes":{factor_writes},"factor_peak":{factor_peak}"#,
        factor_parts = matrix.parts,
        factor_rows = matrix.rows,
        factor_ranks = matrix.ranks,
        factor_updates = matrix.updates,
        factor_active = matrix.active,
        factor_classes = matrix.classes,
        factor_columns = matrix.columns,
        factor_chosen = matrix.chosen,
        factor_row_terms = matrix.row_terms,
        factor_hybrid = matrix.hybrid,
        factor_strict = matrix.strict,
        factor_deposits = matrix.deposits,
        factor_tests = matrix.tests,
        factor_arcs = matrix.arcs,
        factor_frozen = matrix.frozen,
        factor_planning = matrix.planning,
        factor_splits = matrix.splits,
        factor_reads = matrix.reads,
        factor_writes = matrix.writes,
        factor_peak = matrix.peak,
    )
}
