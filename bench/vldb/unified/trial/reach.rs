//! Single-call physical diagnostic. A process owns one input image, one
//! preparation, one complete product and every charge, including refusal.
use super::{contract::Work, invalid, stats, succinct::hybrid::Fibers, Index};
use crate::succinct::hybrid::reach::{
    Guard, Learning, Navigator, Preparation, Projection, Reuse, Routing, Schedule, Seed, Stats,
    Support,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{fs, io, time::Instant};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    predicate: u64,
    star: bool,
    left: Vec<(u64, u64)>,
    right: Vec<(u64, u64)>,
    projection: String,
    policy: String,
    mask_words: usize,
    #[serde(default)]
    positions: bool,
    #[serde(default)]
    retire: bool,
    #[serde(default)]
    defer: bool,
    #[serde(default)]
    support: Option<String>,
    #[serde(default)]
    reuse: Option<String>,
    #[serde(default)]
    guard: Option<String>,
    #[serde(default)]
    learn: Option<(String, usize)>,
    #[serde(default)]
    routes: Option<(String, usize)>,
    owner_keys: usize,
    records: usize,
}

fn work(w: Work) -> Value {
    json!({"read_bytes":w.read_bytes,"decoded":w.decoded,"sorted":w.sorted,"buffered":w.buffered})
}

pub(super) fn run<const J: bool>(args: &[String]) -> io::Result<()> {
    let request: Request = serde_json::from_slice(&fs::read(&args[3])?)?;
    let mode = match request.projection.as_str() {
        "Raw" => Projection::Raw,
        "Group" => Projection::Group,
        "Coalesced" => Projection::Coalesced,
        "Cells" => Projection::Cells,
        "Stream" => Projection::Stream,
        "Gaps" => Projection::Gaps,
        "Indexed" => Projection::Indexed,
        "First" => Projection::First,
        "Cover" => Projection::Cover,
        "Marks" => Projection::Marks,
        _ => return Err(invalid("unknown projection")),
    };
    let policy = match request.policy.as_str() {
        "Forward" => Schedule::Forward,
        "Reverse" => Schedule::Reverse,
        "Paired" => Schedule::Paired,
        "Meeting" => Schedule::Meeting,
        "Early" => Schedule::Early,
        _ => return Err(invalid("unknown schedule")),
    };
    let support = match request.support.as_deref() {
        None => Support::All,
        Some(_) if !request.retire => return Err(invalid("support filtering needs retirement")),
        Some("support") => Support::Pending,
        Some("last") => Support::Last,
        Some("exhaust") => Support::Exhaust,
        Some("saturate") => Support::Saturate,
        Some("either") => Support::Either,
        _ => return Err(invalid("unknown support policy")),
    };
    let reuse = match request.reuse.as_deref() {
        None => Reuse::Separate,
        Some("oldest") => Reuse::Oldest,
        Some("newest") => Reuse::Newest,
        Some(_) if request.support.is_none() => {
            return Err(invalid("reuse requires pending support"));
        }
        Some("separate") => Reuse::Separate,
        Some("leader") => Reuse::Leader,
        Some("minimum") => Reuse::Minimum,
        Some("raw") => Reuse::Raw,
        Some("joint") => Reuse::Joint,
        Some("epoch") => Reuse::Epoch,
        Some("minseed") => Reuse::Refined(Seed::Implicit),
        Some("epochseed") => Reuse::Stamped(Seed::Implicit),
        Some("minlate") => Reuse::Refined(Seed::Late),
        Some("epochlate") => Reuse::Stamped(Seed::Late),
        Some("minunit") => Reuse::Refined(Seed::Unit),
        Some("epochunit") => Reuse::Stamped(Seed::Unit),
        Some("minsplit") => Reuse::Refined(Seed::Split),
        Some("epochsplit") => Reuse::Stamped(Seed::Split),
        Some("min8") => Reuse::Refined(Seed::Vector(8)),
        Some("min64") => Reuse::Refined(Seed::Vector(64)),
        Some("minall") => Reuse::Refined(Seed::Vector(usize::MAX)),
        Some("epoch8") => Reuse::Stamped(Seed::Vector(8)),
        Some("epoch64") => Reuse::Stamped(Seed::Vector(64)),
        Some("epochall") => Reuse::Stamped(Seed::Vector(usize::MAX)),
        _ => return Err(invalid("unknown discovery policy")),
    };
    let guard = match request.guard.as_deref() {
        None => None,
        Some("selected") => Some(Guard::Selected),
        Some("fallback") => Some(Guard::Fallback),
        Some("narrow") => Some(Guard::Narrow),
        Some("fold") => Some(Guard::Fold),
        Some("combined") => Some(Guard::Combined),
        Some("mask") => Some(Guard::Mask),
        Some("leaders") => Some(Guard::Leaders),
        Some("dynamic") => Some(Guard::Dynamic),
        Some("finger") => Some(Guard::Finger),
        Some("clipped") => Some(Guard::Clipped),
        Some("safe") => Some(Guard::Safe),
        Some("aligned") => Some(Guard::Aligned),
        Some("dense") => Some(Guard::Dense),
        Some("small") => Some(Guard::Small),
        Some("implicit") => Some(Guard::Implicit),
        Some("borrowed") => Some(Guard::Borrowed),
        Some("sealed") => Some(Guard::Sealed),
        _ => return Err(invalid("unknown direct guard")),
    };
    let learning = match &request.learn {
        None => None,
        Some((label, bytes)) => Some((
            match label.as_str() {
                "roles" => Learning::Roles,
                "reciprocal" => Learning::Reciprocal,
                "singletons" => Learning::Singletons,
                _ => return Err(invalid("unknown role learning policy")),
            },
            *bytes,
        )),
    };
    let routing = match &request.routes {
        None => None,
        Some((name, bytes)) => Some((
            match name.as_str() {
                "local" => Routing::Local,
                "both" => Routing::Both,
                "empty" => Routing::Empty,
                "delayed" => Routing::Delayed,
                "pinned" => Routing::Pinned,
                "fill" => Routing::Fill,
                "fill12" => Routing::Fill12,
                "fill16" => Routing::Fill16,
                "pin" => Routing::Pin,
                "replace" => Routing::Replace,
                _ => return Err(invalid("unknown route policy")),
            },
            *bytes,
        )),
    };
    let now = Instant::now();
    let db = Fibers::<J>::open(&fs::read(&args[2])?)?;
    let open = now.elapsed().as_nanos();
    let mut prep = Preparation::default();
    let now = Instant::now();
    let nav = Navigator::prepare(&db, mode, request.mask_words, request.owner_keys, &mut prep);
    let nav = match learning {
        Some((policy, bytes)) => nav.and_then(|nav| nav.learn(policy, bytes)),
        None => nav,
    };
    let nav = match routing {
        None => nav,
        Some((mode, bytes)) => nav.map(|n| n.routes(mode, bytes)),
    };
    let prepare = now.elapsed().as_nanos();
    let mut out = json!({
        "retire":request.retire, "defer":request.defer, "positions":request.positions, "schema":"fiber-reach-v2", "arm":Fibers::<J>::NAME, "size":stats(&db),
        "projection":request.projection,"policy":request.policy,"open_ns":open,
        "prepare":{"ns":prepare,"work":work(prep.work),"mask_bytes":prep.mask_bytes,
            "retained":prep.retained_aliases,"positions":prep.positions,
            "peak_owner_keys":prep.peak_owner_keys},
    });
    if let Some(label) = &request.support {
        out["support"] = json!(label);
    }
    if let Some(label) = &request.reuse {
        out["reuse"] = json!(label);
    }
    if let Some(label) = &request.guard {
        out["guard"] = json!(label);
    }
    match nav {
        Err(e) => out["failure"] = json!(format!("prepare-{e:?}")),
        Ok(nav) => {
            let nav = if request.positions {
                nav.positions()
            } else {
                nav
            };
            let nav = if request.retire { nav.retire() } else { nav };
            let nav = if request.defer { nav.defer() } else { nav };
            let nav = nav.support(support).reuse(reuse);
            let nav = if let Some(mode) = guard {
                nav.guard(mode)
            } else {
                nav
            };
            let mut counters = Stats::default();
            let now = Instant::now();
            let result = nav.count(
                [&request.left, &request.right],
                request.predicate,
                request.star,
                policy,
                request.records,
                &mut counters,
            );
            out["ns"] = json!(now.elapsed().as_nanos());
            out["search"] = json!({
                "work":work(counters.work),"events":counters.events,"ends":counters.ends,
                "alias_reads":counters.alias_reads,"suppressed":counters.suppressed,
                "positions":counters.positions,"seeks":counters.seeks,"rounds":counters.steps,"reuse":counters.reused,
                "meetings":counters.meetings,"pairs":counters.class_pairs,"starts":counters.starts,
                "diagonal":counters.diagonal.to_string(),"peak_records":counters.peak_records,
            });
            if mode == Projection::Cover {
                let c = &counters.lookahead;
                out["cover"] = json!({
                    "rows":c.rows, "heads":c.heads, "seeded":c.seeded,
                    "promised":c.promised, "improvements":c.improvements,
                    "excluded":c.excluded, "redundant":c.redundant,
                });
            }
            if matches!(mode, Projection::First | Projection::Cover) {
                out["first"] = json!({
                    "repeated_heads":counters.repeated_heads,
                    "dominated":counters.dominated,
                });
            }
            if matches!(
                mode,
                Projection::Gaps | Projection::Indexed | Projection::First | Projection::Cover
            ) {
                out["gaps"] = json!({
                    "probes":counters.gap_probes,
                    "skipped_aliases":counters.skipped_aliases,
                    "direct_heads":counters.direct_heads
                });
            }
            if let Some(spec) = &request.routes {
                let z = &counters.links;
                out["links"] = json!({
                    "requested":spec, "lookups":z.lookups, "hits":z.hits,
                    "inverse_hits":z.inverse_hits, "installed":z.installed,
                    "seeded":z.seeded, "replaced":z.replaced, "skipped":z.skipped,
                    "refused":z.refused, "payload_bytes":z.payload_bytes,
                    "capacity_bytes":z.capacity_bytes,
                });
            }
            if let Some(spec) = &request.learn {
                let t = &counters.learned;
                out["learning"] = json!({
                    "requested":spec, "activated":t.activated,"declined":t.declined,
                    "bytes":t.bytes,"hits":t.hits,"deliveries":t.deliveries,
                    "span_hits":t.span_hits,"probes":t.probes,"writes":t.writes,"unique":t.unique,"headers":t.headers,"header_bytes":t.header_bytes
                });
            }
            if request.guard.is_some() {
                let s = &counters.selection;
                out["selection"] = json!({
                    "left":s.left,"right":s.right,"collisions":s.collisions,"cells":s.cells,
                    "fallback":s.fallback,"occupied":s.occupied,"capacity":s.capacity,
                    "extra_peak":s.extra_peak,"cursor_extra":s.cursor_extra,"comparisons":s.comparisons
                });
            }
            if matches!(
                guard,
                Some(
                    Guard::Mask
                        | Guard::Leaders
                        | Guard::Dynamic
                        | Guard::Finger
                        | Guard::Clipped
                        | Guard::Safe
                        | Guard::Aligned
                        | Guard::Dense
                        | Guard::Small
                        | Guard::Implicit
                        | Guard::Borrowed
                        | Guard::Sealed
                )
            ) {
                let s = &counters.selection;
                out["rank_mask"] = json!({"wide":s.wide, "aliases":s.aliases});
                if matches!(
                    guard,
                    Some(Guard::Small | Guard::Implicit | Guard::Borrowed | Guard::Sealed)
                ) {
                    out["rank_mask"]["largest_axis"] = json!(s.largest_axis);
                    out["rank_mask"]["aligned"] = json!(s.aligned());
                }
                if matches!(
                    guard,
                    Some(
                        Guard::Dynamic
                            | Guard::Finger
                            | Guard::Clipped
                            | Guard::Safe
                            | Guard::Aligned
                            | Guard::Dense
                            | Guard::Small
                            | Guard::Implicit
                            | Guard::Borrowed
                            | Guard::Sealed
                    )
                ) {
                    let a = &s.lookup;
                    if let Some(t) = guard.and_then(|policy| a.charges(policy)) {
                        let mut plan = json!({
                            "bytes":t.size, "roots":t.roots, "nodes":t.nodes,
                            "logical_bytes":t.bytes
                        });
                        if guard != Some(Guard::Safe) {
                            plan["codes"] = json!(t.codes);
                            plan["directories"] = json!(t.directories);
                        }
                        out["decision_table"] = plan;
                    }
                    out["lookup"] = json!({
                        "setup_comparisons":a.setup_comparisons,"setup_moves":a.setup_moves,
                        "slot_bytes":a.slot_bytes,"owner_slots":a.owner_slots,
                        "empty":a.empty,"exterior":a.exterior,"boundary":a.boundary,
                        "gap":a.gap,"interior":a.interior,"comparisons":a.comparisons,
                        "probes":a.probes,"exact":a.exact,"issued":a.issued
                    });
                }
            }
            if matches!(
                guard,
                Some(
                    Guard::Narrow
                        | Guard::Fold
                        | Guard::Combined
                        | Guard::Mask
                        | Guard::Leaders
                        | Guard::Dynamic
                        | Guard::Finger
                        | Guard::Clipped
                        | Guard::Safe
                        | Guard::Aligned
                        | Guard::Dense
                        | Guard::Small
                        | Guard::Implicit
                        | Guard::Borrowed
                        | Guard::Sealed
                )
            ) {
                let f = &counters.selection.fold;
                out["fold"] = json!({
                    "rows":f.rows,"slots":f.slots,"credited":f.credited,"hits":f.hits,
                    "capacity":f.capacity,"checks":f.checks,"tested":f.tested,
                    "rejected":f.rejected,"overflow_fallback":f.overflow_fallback
                });
            }
            if guard == Some(Guard::Sealed) {
                let h = &counters.residency;
                let s = &counters.selection;
                out["terminal"] = json!({
                    "pair_bytes":h.pair_bytes,
                    "body_bytes":h.body_bytes,
                    "ends":h.ends,
                    "records_returned":h.records_returned,
                    "bytes_returned":h.bytes_returned,
                    "capacity_returned":h.capacity_returned,
                    "present":h.present,
                    "active":h.active,
                    "closed":h.closed,
                    "boxed":h.boxed,
                    "boxed_slots":h.boxed_slots,
                    "boxed_growth":h.boxed_growth,
                    "with_tables":h.with_tables.max(s.occupied),
                    "with_slots":h.with_slots.max(s.extra_peak),
                });
            }
            if request.reuse.is_some() || request.guard.is_some() {
                out["tables"] = json!({
                    "peak_bytes":counters.tables.peak[0],"peak_capacity_bytes":counters.tables.peak[1],
                    "inserted":counters.tables.inserts, "decreased":counters.tables.replacements,
                    "meeting_probes":counters.tables.probes, "payment_probes":counters.payment_probes,
                });
            }
            if matches!(
                reuse,
                Reuse::Refined(Seed::Vector(_)) | Reuse::Stamped(Seed::Vector(_))
            ) {
                let t = &counters.tables;
                out["vector"] = json!({
                    "discovery_bytes":t.peak[2],"discovery_capacity":t.peak[3],
                    "transient":t.transient[0],"transient_discovery":t.transient[1],
                    "grows":t.grows,"copied_words":t.copied_words,"shifted_words":t.shifted_words,
                    "lifts":t.lifts,"lifted_keys":t.lifted_keys,
                });
            }
            if matches!(reuse, Reuse::Oldest | Reuse::Newest) {
                let h = &counters.history;
                out["history"] = json!({
                    "pushes":h.pushes, "grows":h.grows, "copy_bound_words":h.copy_bound_words,
                    "peak_bytes":h.peak_bytes,"peak_capacity_bytes":h.peak_capacity_bytes,
                    "transient_bytes":h.transient_bytes, "peak_header_bytes":h.peak_header_bytes,
                    "restarts":h.restarts, "probes":h.probes, "hits":h.hits,
                    "table_transient_bytes":counters.tables.transient[0]
                });
            }
            if request.support.is_some() {
                out["residual"] = json!({
                    "expired_hits":counters.expired_hits, "skipped_hits":counters.skipped_hits,
                    "prepaid_pairs":counters.prepaid_pairs,"releases":counters.releases,
                });
            }
            match result {
                Ok(x) => out["mass"] = json!(x.to_string()),
                Err(e) => out["failure"] = json!(format!("query-{e:?}")),
            }
        }
    }
    println!("{out}");
    Ok(())
}
