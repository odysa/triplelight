//! Warm, embedded BI Q3 comparison. Each process opens a snapshot and builds stats once.
//! Usage: weighted_count SNAPSHOT OUTPUT_DIR ROUNDS QUERY.rq...
use std::{env, fs, path::Path, time::Instant};
use triplelight::{
    exec::{Options, plan_trace, query_with, results},
    opt::Stats,
    storage::DiskSnapshot,
};

fn main() {
    let args: Vec<_> = env::args().collect();
    let [_, store, output, rounds, paths @ ..] = args.as_slice() else {
        panic!("usage: weighted_count SNAPSHOT OUTPUT_DIR ROUNDS QUERY.rq...")
    };
    let rounds = rounds.parse::<usize>().unwrap();
    assert!(rounds > 0 && rounds.is_multiple_of(4) && !paths.is_empty());
    let snap = DiskSnapshot::open(store).unwrap();
    let stats = Stats::from_snapshot(&snap).unwrap();
    let dir = Path::new(output);
    fs::create_dir_all(dir).unwrap();
    println!("query,round,slot,arm,us");
    for path in paths {
        let text = fs::read_to_string(path).unwrap();
        let name = Path::new(path).file_stem().unwrap().to_str().unwrap();
        // Swap the two independent patterns of the second subquery, keeping all slots
        // and the result identical but preventing the exact-shape sharing rule.
        let mut lines: Vec<_> = text.lines().collect();
        let i = lines
            .iter()
            .rposition(|l| l.trim() == "?review bsbm:reviewFor ?product .")
            .unwrap();
        assert_eq!(lines[i + 1].trim(), "?review dc:date ?date .");
        lines.swap(i, i + 1);
        let separate = lines.join("\n");
        let run = |arm| {
            let opts = Options {
                stats: Some(&stats),
                count_pushdown: arm != "baseline",
                range_pushdown: arm != "merge",
                ..Options::default()
            };
            let q = if arm == "separate" { &separate } else { &text };
            let start = Instant::now();
            let result = query_with(&snap, q, &opts).unwrap();
            let elapsed = start.elapsed().as_micros();
            (elapsed, results::serialize(&result).1)
        };
        let (_, expected) = run("baseline");
        let arms = ["baseline", "merge", "separate", "fused"];
        for arm in arms {
            let ((_, answer), trace) = plan_trace::capture(|| run(arm));
            assert_eq!(answer, expected);
            for line in trace {
                eprintln!("{name} {arm} {line}");
            }
        }
        fs::write(dir.join(format!("{name}.srj")), &expected).unwrap();
        // A balanced Latin square. Each arm occupies each slot and follows
        // each other arm once per four rounds (excluding round boundaries).
        for round in 0..rounds {
            for (slot, offset) in [0, 1, 3, 2].into_iter().enumerate() {
                let arm = arms[(round + offset) % 4];
                let (us, answer) = run(arm);
                assert_eq!(answer, expected);
                println!("{name},{round},{slot},{arm},{us}");
            }
        }
    }
}
