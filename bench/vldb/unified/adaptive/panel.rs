//! One independent diagnostic process. Inputs are training-only. All
//! timings include answer consumption, separate from serialization.
#[path = "mod.rs"]
mod adaptive;
#[path = "../contract.rs"]
mod contract;
#[path = "../operations.rs"]
mod operations;
mod paged;
#[path = "../permutations.rs"]
mod permutations;
#[path = "diagnostics/scan.rs"]
mod scan_meter;
#[path = "diagnostics/source.rs"]
mod stream_meter;
#[path = "diagnostics/broad.rs"]
mod sweep_meter;
use adaptive::{Policy, Relation, Strategy};
use contract::{Index, Triple, Work, ORDERS};
use operations::{aggregate, contains, forward, neighbors, predicates, reverse, scan, triangles};
use permutations::Copies;
use std::{collections::BTreeMap, fs, hint::black_box, time::Instant};

fn source(name: &str) -> Vec<Triple> {
    let mut rows = Vec::new();
    match name {
        "dense" => {
            for s in 0..1000 {
                for o in 0..1000 {
                    rows.push([s, 0, o]);
                }
            }
        }
        "hubs" => {
            for k in 0..2000 {
                for i in 0..64 {
                    for j in 0..64 {
                        if i < 4 || j < 4 {
                            rows.push([64 * k + i, 0, 64 * k + j]);
                        }
                    }
                }
            }
        }
        "random" => {
            for s in 0..62500u64 {
                let mut group = [[0u64; 3]; 16];
                for (j, row) in group.iter_mut().enumerate() {
                    let p = j as u64 / 4;
                    let base = mix(s.wrapping_mul(4) + p);
                    let o = (base + (j as u64 % 4) * 104729) % 62501;
                    *row = [s, p, o];
                }
                group.sort_unstable();
                rows.extend(group);
            }
        }
        "repeated" => {
            for s in 0..31250u64 {
                let base = 32 * ((s / 73) % 256);
                for j in 0..32 {
                    rows.push([s, 0, base + j]);
                }
            }
        }
        file => {
            let bytes = fs::read(file).unwrap();
            let (blocks, tail) = bytes.as_chunks::<24>();
            assert!(tail.is_empty());
            rows = blocks
                .iter()
                .map(|rec| {
                    std::array::from_fn(|i| {
                        u64::from_le_bytes(rec[8 * i..8 * i + 8].try_into().unwrap())
                    })
                })
                .collect();
        }
    }
    assert!(!rows.is_empty() && rows.windows(2).all(|w| w[0] < w[1]));
    rows
}

fn mix(mut z: u64) -> u64 {
    z = z.wrapping_add(0x9e3779b97f4a7c15);
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
    z ^ (z >> 31)
}

fn trace(rows: &[Triple], n: usize, seed: u64) -> Vec<Triple> {
    (0..n)
        .map(|i| {
            // One hot request in four. The two seeds differ. The eight
            // high-demand endpoints are shared by design.
            let x = mix(seed + i as u64);
            let slot = if i % 4 == 0 { mix(x % 8) } else { x };
            rows[slot as usize % rows.len()]
        })
        .collect()
}

fn training(rows: &[Triple]) -> impl Fn(u64, bool, u64) -> u16 {
    let mut heat = BTreeMap::<_, u16>::new();
    for [s, p, o] in trace(rows, 4096, 0x154837) {
        *heat.entry((p, false, s)).or_default() += 1;
        *heat.entry((p, true, o)).or_default() += 1;
    }
    move |p, r, id| heat.get(&(p, r, id)).copied().unwrap_or(0)
}

#[derive(Default)]
struct Digest {
    hash: u64,
    count: u64,
    weight_calls: u64,
}

impl Digest {
    fn word(&mut self, v: u64) {
        self.hash = (self.hash ^ v)
            .rotate_left(23)
            .wrapping_mul(0x9e3779b97f4a7c15);
    }

    fn id(&mut self, v: u64) -> bool {
        self.count += 1;
        self.word(v);
        true
    }

    fn row(&mut self, r: Triple) -> bool {
        self.word(r[0]);
        self.word(r[1]);
        self.id(r[2])
    }
}

fn batch(name: &str, n: usize, mut run: impl FnMut(usize, &mut Work, &mut Digest)) {
    let mut times = Vec::with_capacity(n);
    let mut checksum = Digest::default();
    let mut work = Work::default();
    let mut multi_buffered = 0;
    for i in 0..n {
        let prior = work.buffered;
        let start = Instant::now();
        run(black_box(i), &mut work, &mut checksum);
        black_box(&checksum);
        times.push(start.elapsed().as_nanos());
        multi_buffered += usize::from(work.buffered >= prior + 2);
        checksum.word(i as u64);
        checksum.word(checksum.count);
    }
    let Work {
        read_bytes,
        decoded,
        buffered,
        sorted,
    } = work;
    let Digest {
        hash,
        count,
        weight_calls,
    } = checksum;
    println!(
        r#"{{"op":"{name}","ns":{times:?},"bytes":{read_bytes},"decoded":{decoded},"sorted":{sorted},"buffered":{buffered},"multi_buffered":{multi_buffered},"weight_calls":{weight_calls},"results":{count},"hash":{hash}}}"#
    );
}

// A local trace isolates the shared-segment operator. Form adjacent
// pairs independently of every physical layout, before timing calls.
fn neighboring_subjects(rows: &[Triple], keys: &[Triple]) -> Vec<Triple> {
    let mut by_predicate = BTreeMap::<u64, Vec<u64>>::new();
    for &[s, p, _] in rows {
        let axis = by_predicate.entry(p).or_default();
        if axis.last() != Some(&s) {
            axis.push(s);
        }
    }
    keys.iter()
        .map(|&[s, p, _]| {
            let axis = &by_predicate[&p];
            let i = axis.binary_search(&s).unwrap();
            let j = if i ^ 1 < axis.len() {
                i ^ 1
            } else {
                i.saturating_sub(1)
            };
            [s, p, axis[j]]
        })
        .collect()
}

fn materialized<T: Index>(index: &T, [s, p, t]: Triple, w: &mut Work) -> u64 {
    let mut left = Vec::new();
    neighbors(index, forward(s, p), w, &mut |v| {
        left.push(v);
        true
    });
    w.buffered += left.len() as u64;
    let (mut i, mut count) = (0, 0);
    neighbors(index, forward(t, p), w, &mut |v| {
        while i < left.len() && left[i] < v {
            i += 1;
        }
        if left.get(i) == Some(&v) {
            count += 1;
            i += 1;
        }
        i < left.len()
    });
    count
}

fn prepare<T: Index>(rows: &[Triple], build: impl FnOnce(&[Triple]) -> T) -> T {
    let start = Instant::now();
    let built = build(black_box(rows));
    let build_ns = start.elapsed().as_nanos();
    let size = built.size();
    let start = Instant::now();
    let mut image = Vec::new();
    built.write(&mut image).unwrap();
    let write_ns = start.elapsed().as_nanos();
    let total = image.len();
    assert_eq!(
        total as u64,
        size.payload + size.replicas + size.navigation + size.framing
    );
    drop(built);
    let start = Instant::now();
    let index = T::open(&image).unwrap();
    let open_ns = start.elapsed().as_nanos();
    assert_eq!(size, index.size());
    let contract::Size {
        payload,
        navigation,
        replicas,
        framing,
    } = size;
    println!(
        r#"{{"engine":"{}","metered":{},"rows":{},"build_ns":{build_ns},"write_ns":{write_ns},"open_ns":{open_ns},"bytes":{total},"payload":{payload},"navigation":{navigation},"replicas":{replicas},"framing":{framing}}}"#,
        T::NAME,
        T::METERED,
        rows.len()
    );
    drop(image);
    index
}

fn panel<T: Index>(rows: &[Triple], q: usize, build: impl FnOnce(&[Triple]) -> T) {
    let index = prepare(rows, build);
    let keys = trace(rows, q, 0x8840628);
    for (n, order) in ORDERS.into_iter().enumerate() {
        let name = ["spo", "sop", "pso", "pos", "osp", "ops"][n];
        batch(name, 1, |_, w, h| {
            index.visit(order, &[], 0, None, w, &mut |r| h.row(r))
        });
    }
    batch("contains", q, |i, w, h| {
        let mut r = keys[i];
        if i % 3 == 0 {
            r[2] ^= 0x8000000000000000;
        }
        h.id(u64::from(contains(&index, r, w)));
    });
    batch("seek", q, |i, w, h| {
        let [s, p, o] = keys[i];
        if let Some(r) = index.seek(ORDERS[0], &[s, p], o, w) {
            h.row(r);
        }
    });
    batch("fwd", q, |i, w, h| {
        let [s, p, _] = keys[i];
        neighbors(&index, forward(s, p), w, &mut |v| h.id(v));
    });
    batch("rev", q, |i, w, h| {
        let [_, p, o] = keys[i];
        neighbors(&index, reverse(o, p), w, &mut |v| h.id(v));
    });
    batch("predicates", q, |i, w, h| {
        let [s, _, o] = keys[i];
        neighbors(&index, predicates(s, o), w, &mut |v| h.id(v));
    });
    batch("pattern", q, |i, w, h| {
        let [s, _, _] = keys[i];
        scan(&index, [Some(s), None, None], w, &mut |r| h.row(r));
    });
    batch("count", q, |i, w, h| {
        let [_, p, o] = keys[i];
        h.id(index.count(ORDERS[5], &[o, p], w));
    });
    batch("intersect", q, |i, w, h| {
        let [s, p, _] = keys[i];
        let [t, a, _] = keys[(i + 1) % q];
        index.intersect(forward(s, p), forward(t, a), w, &mut |v| h.id(v));
    });
    batch("intersect_count", q, |i, w, h| {
        let [s, p, _] = keys[i];
        let [t, a, _] = keys[(i + 1) % q];
        h.id(index.intersect_count(forward(s, p), forward(t, a), w));
    });
    batch("join", q.min(4), |i, w, h| {
        let [s, p, _] = keys[i];
        triangles(&index, s, [p, p, p], w, &mut |x, y| {
            h.word(x);
            h.id(y)
        });
    });
    batch("aggregate", q.min(4), |i, w, h| {
        let [s, p, _] = keys[i];
        let n = aggregate(&index, s, [p, p, p], w);
        h.word((n >> 64) as u64);
        h.id(n as u64);
    });
    let pairs = neighboring_subjects(rows, &keys);
    batch("adjacent_count", q, |i, w, h| {
        let [s, p, t] = pairs[i];
        h.id(index.intersect_count(forward(s, p), forward(t, p), w));
    });
    batch("adjacent_merge", q, |i, w, h| {
        h.id(materialized(&index, pairs[i], w));
    });
}

fn streamed_count<T: Index>(index: &T, s: u64, [p, q, r]: Triple, w: &mut Work) -> u128 {
    let mut n = 0;
    let mut visit = Work::default();
    neighbors(index, forward(s, p), &mut visit, &mut |x| {
        n += u128::from(index.intersect_count(forward(x, q), forward(s, r), w));
        true
    });
    w.read_bytes += visit.read_bytes;
    w.buffered += visit.buffered;
    w.sorted += visit.sorted;
    w.decoded += visit.decoded;
    n
}

fn reversed_count<T: Index>(
    index: &T,
    s: u64,
    [p, q, r]: Triple,
    w: &mut Work,
    lazy: bool,
    mut weight: impl FnMut(u64, &mut Work) -> u64,
) -> u128 {
    let mut roots = Vec::new();
    neighbors(index, forward(s, p), w, &mut |x| {
        roots.push(x);
        true
    });
    w.buffered += roots.len() as u64;
    let mut endpoints = Vec::new();
    if p != r {
        neighbors(index, forward(s, r), w, &mut |y| {
            endpoints.push(y);
            true
        });
        w.buffered += endpoints.len() as u64;
    }
    let ys = if p == r { &roots } else { &endpoints };
    let mut n = 0;
    for &y in ys {
        let value = if lazy { 1 } else { weight(y, w) };
        if value == 0 {
            continue;
        }
        let mut i = 0;
        let mut hits = 0u64;
        neighbors(index, reverse(y, q), w, &mut |x| {
            i += roots[i..].partition_point(|&id| id < x);
            if roots.get(i) == Some(&x) {
                hits += 1;
                i += 1;
            }
            i < roots.len()
        });
        if hits != 0 {
            let amount = if lazy { weight(y, w) } else { value };
            n += u128::from(hits) * u128::from(amount);
        }
    }
    n
}

fn endpoint(
    index: &impl Index,
    y: u64,
    p: u64,
    degree: bool,
    w: &mut Work,
    calls: &mut u64,
) -> u64 {
    *calls += 1;
    if degree {
        index.count(ORDERS[0], &[y, p], w)
    } else {
        mix(y)
    }
}

fn weighted<T: Index>(
    index: T,
    keys: &[Triple],
    run: impl Fn(&T, u64, u64, bool, &mut Work, &mut u64) -> u128,
) {
    for (op, degree) in [("weight", false), ("degree", true)] {
        batch(op, keys.len(), |i, w, h| {
            let [s, p, _] = keys[i];
            let n = run(&index, s, p, degree, w, &mut h.weight_calls);
            h.word((n >> 64) as u64);
            h.id(n as u64);
        });
    }
}

fn weighted_reverse<T: Index>(
    index: &T,
    s: u64,
    p: u64,
    degree: bool,
    w: &mut Work,
    calls: &mut u64,
) -> u128 {
    reversed_count(index, s, [p, p, p], w, false, |y, w| {
        endpoint(index, y, p, degree, w, calls)
    })
}

fn sums<T: Index>(index: T, keys: &[Triple], compute: impl Fn(&T, u64, Triple, &mut Work) -> u128) {
    batch("sum", keys.len(), |i, w, h| {
        let [s, p, _] = keys[i];
        let n = compute(&index, s, [p, p, p], w);
        h.word((n >> 64) as u64);
        h.id(n as u64);
    });
}

fn factors(rows: &[Triple], n: usize, arm: &str) {
    let keys = trace(rows, n, 0x8840628);
    if arm == "sum_six" {
        return sums(prepare(rows, Copies::<6>::build), &keys, aggregate);
    }
    if arm == "weight_six" {
        return weighted(prepare(rows, Copies::<6>::build), &keys, weighted_reverse);
    }
    let dual = arm.ends_with("_dual");
    let options = Policy {
        strategy: if dual {
            Strategy::Dual
        } else {
            Strategy::Anchors
        },
        replicas: dual,
        band_bits: arm.starts_with("sum_10_").then_some(10),
        ..Policy::default()
    };
    let index = prepare(rows, |rows| {
        Relation::with_policy(rows, options, |_, _, _| 0)
    });
    if arm.starts_with("weight_") {
        if arm == "weight_cross" {
            return weighted(index, &keys, |index, s, p, degree, w, calls| {
                index.weighted_aggregate(s, [p, p, p], w, |y, w| {
                    endpoint(index, y, p, degree, w, calls)
                })
            });
        }
        if arm == "weight_lazy" {
            return weighted(index, &keys, |index, s, p, degree, w, calls| {
                let mut total = 0;
                index.endpoint_counts(s, [p, p, p], w, |y, n, w| {
                    total += u128::from(n) * u128::from(endpoint(index, y, p, degree, w, calls));
                    true
                });
                total
            });
        }
        if arm == "weight_delay" {
            return weighted(index, &keys, |index, s, p, degree, w, calls| {
                reversed_count(index, s, [p, p, p], w, true, |y, w| {
                    endpoint(index, y, p, degree, w, calls)
                })
            });
        }
        return weighted(index, &keys, weighted_reverse);
    }
    match arm.split('_').next_back().unwrap() {
        "fold" => sums(index, &keys, Relation::local_aggregate),
        "cross" => sums(index, &keys, Relation::aggregate),
        "reverse" => sums(index, &keys, |index, s, p, w| {
            reversed_count(index, s, p, w, false, |_, _| 1)
        }),
        "stream" => sums(index, &keys, streamed_count),
        "dual" | "pair" => sums(index, &keys, aggregate),
        _ => panic!("unknown aggregate arm"),
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let data = args.next().unwrap();
    let arm = args.next().unwrap();
    if let Some(mode) = arm.strip_prefix("sweep_") {
        sweep_meter::run(&data, mode, args).unwrap();
        return;
    }
    if matches!(
        arm.split_once('+')
            .filter(|(base, _)| base.starts_with("reach_"))
            .map_or(arm.as_str(), |(base, _)| base),
        "reach_neighbors"
            | "reach_reject"
            | "reach_occupied"
            | "reach_cardinality"
            | "reach_shared_output"
            | "reach_siblings"
            | "reach_split"
            | "reach_exact"
            | "reach_density"
            | "reach_serial"
            | "reach_cache"
            | "reach_pair"
            | "reach_shared"
            | "reach_packed"
            | "reach_prune"
            | "reach_choose"
            | "reach_fold"
            | "reach_forced"
            | "joint_cache"
            | "joint_delay"
            | "joint_layer"
            | "joint_label"
            | "joint_line"
            | "joint_exact"
            | "route_local"
            | "route_handles"
            | "route_links"
            | "route_packed"
            | "route_light"
            | "route_full"
            | "route_strict"
    ) {
        let trace = args.next().unwrap();
        assert!(args.next().is_none());
        scan_meter::reach::probe(&data, &arm, &trace).unwrap();
        return;
    }
    if matches!(
        arm.as_str(),
        "many_single"
            | "many_pages"
            | "many_stars"
            | "many_classes"
            | "many_cut"
            | "many_ranks"
            | "many_planes"
            | "many_sweep"
            | "many_proof"
            | "many_admit"
            | "many_coalesce"
            | "many_hybrid"
    ) {
        let trace = args.next().unwrap();
        assert!(args.next().is_none());
        scan_meter::group::probe(&data, &arm, &trace).unwrap();
        return;
    }
    if let Some(mode) = arm.strip_prefix("degree_") {
        let cap = args.next().unwrap().parse().unwrap();
        let trace = args.next().unwrap();
        assert!(args.next().is_none());
        scan_meter::degree::probe(&data, mode, cap, &trace).unwrap();
        return;
    }
    if matches!(
        arm.as_str(),
        "disk" | "disk_direct" | "disk_rotated" | "disk_minimum" | "disk_forward" | "disk_physical"
    ) || paged::Retain::parse(&arm).is_some()
    {
        let order = args.next().unwrap().parse().unwrap();
        let batch = args.next().unwrap().parse().unwrap();
        assert!(args.next().is_none());
        scan_meter::probe(&data, order, batch, &arm).unwrap();
        return;
    }
    if arm == "truth" {
        let rows = args.next().unwrap().parse::<u64>().unwrap();
        let trace = args.next();
        assert!(args.next().is_none());
        assert_eq!(fs::metadata(&data).unwrap().len(), 24 * rows);
        scan_meter::truth(source(&data), trace.as_deref());
        return;
    }
    if matches!(
        arm.as_str(),
        "peek" | "peek_direct" | "peek_rotated" | "peek_minimum" | "peek_forward" | "peek_physical"
    ) {
        let batch = args.next().unwrap().parse().unwrap();
        let trace = args.next().unwrap();
        assert!(args.next().is_none());
        scan_meter::prefix::probe(&data, batch, &trace, &arm).unwrap();
        return;
    }
    if matches!(arm.as_str(), "join_forest" | "join_repeat" | "join_peel") {
        let batch = args.next().unwrap().parse().unwrap();
        let trace = args.next().unwrap();
        assert!(args.next().is_none());
        scan_meter::join::probe(&data, &arm, batch, &trace).unwrap();
        return;
    }
    if arm == "native" {
        let action = args.next().unwrap();
        let count = args.next().unwrap().parse().unwrap();
        assert!(args.next().is_none());
        if let Err(error) = stream_meter::native(&data, &action, count) {
            eprintln!("native {action} failed ({:?}) {error}", error.kind());
            std::process::exit(2);
        }
        return;
    }
    if arm == "stream" {
        let cap = args.next().unwrap();
        let scratch = args.next().unwrap();
        let output = args.next().unwrap();
        assert!(args.next().is_none());
        stream_meter::probe(&data, &cap, &scratch, &output).unwrap();
        return;
    }
    let q = args.next().unwrap().parse::<usize>().unwrap();
    assert!(args.next().is_none() && q > 0);
    let rows = source(&data);
    if arm.starts_with("sum_") || arm.starts_with("weight_") {
        return factors(&rows, q, &arm);
    }
    match arm.as_str() {
        "one" => panel::<Copies<1>>(&rows, q, Copies::build),
        "cyclic" => panel::<Copies<3>>(&rows, q, Copies::build),
        "six" => panel::<Copies<6>>(&rows, q, Copies::build),
        "auto" => panel::<Relation>(&rows, q, Relation::build),
        "window4" | "window64" | "route4" | "route64" | "trained_route4" | "trained_route64" => {
            panel::<Relation>(&rows, q, |input| {
                let cap = if arm.ends_with("64") { 65536 } else { 4096 };
                let options = Policy {
                    strategy: Strategy::Anchors,
                    route_fragments: arm.contains("route"),
                    ..Policy::default()
                };
                let forecast = arm.starts_with("trained_").then(|| training(input));
                Relation::streamed(
                    input.iter().copied().map(Ok),
                    None,
                    cap,
                    options,
                    |p, r, id| forecast.as_ref().map_or(1, |f| f(p, r, id)),
                )
                .unwrap()
            })
        }
        "sparse" | "tiled" | "trained" | "copy" | "adjacent" | "matched" | "trained_pairs"
        | "complete" | "margins" | "cover" | "trained_cover" | "dual" | "bands" | "balanced"
        | "band4" | "band7" | "anchors" | "anchor4" | "anchor7" | "pruned" | "catalog"
        | "pruned7" | "catalog7" => panel::<Relation>(&rows, q, |rows| {
            let strategy = match arm.as_str() {
                "sparse" => Strategy::Sparse,
                "adjacent" => Strategy::Adjacent,
                "margins" => Strategy::Margins,
                "cover" | "trained_cover" => Strategy::Cover,
                "dual" => Strategy::Dual,
                "bands" | "band4" | "band7" => Strategy::Bands,
                "balanced" => Strategy::Balanced,
                "anchors" | "anchor4" | "anchor7" => Strategy::Anchors,
                "pruned" | "catalog" | "pruned7" | "catalog7" => Strategy::Pruned,
                "matched" | "trained_pairs" | "complete" => Strategy::Matched,
                _ => Strategy::Tiled,
            };
            let mut options = Policy {
                strategy,
                replicas: matches!(
                    arm.as_str(),
                    "copy" | "complete" | "cover" | "trained_cover" | "dual"
                ),
                ..Policy::default()
            };
            if strategy == Strategy::Pruned {
                options.band_bits = arm.ends_with('7').then_some(7);
                if arm.starts_with("catalog") {
                    return Relation::with_policy(rows, options, |_, _, _| 1);
                }
            }
            if matches!(strategy, Strategy::Bands | Strategy::Anchors) {
                options.band_bits = match arm.as_str() {
                    "band4" | "anchor4" => Some(4),
                    "band7" | "anchor7" => Some(7),
                    _ => None,
                };
                return Relation::with_policy(rows, options, |_, _, _| 0);
            }
            if matches!(arm.as_str(), "cover" | "dual") {
                options.prices.build_record = 0;
                return Relation::with_policy(rows, options, |_, _, _| 0);
            }
            if matches!(
                arm.as_str(),
                "sparse" | "tiled" | "adjacent" | "matched" | "margins"
            ) {
                return Relation::with_policy(rows, options, |_, _, _| 1);
            }
            Relation::with_policy(rows, options, training(rows))
        }),
        _ => panic!("unknown arm"),
    }
}
