//! Price a physical path in the direction the parser actually presents.
use std::{env, fs, process::Command};
use triplelight::{
    exec::{Options, QueryResult, query_with},
    opt::Stats,
    storage::{DiskSnapshot, MemorySnapshot, write_disk_snapshot},
};
use triplelight_rdf::{Literal, Term, vocab::xsd};

#[test]
fn optional_statistics_swap_with_the_path_and_stay_out_of_forced_decisions() {
    if let Some(log) = env::var_os("TL_TEST_DEGREE_LOG") {
        let root = std::path::Path::new(&log).parent().unwrap();
        let disk = DiskSnapshot::open(root.join("graph")).unwrap();
        let stats = Stats::from_snapshot(&disk).unwrap();
        let q = include_str!("../../../docs/vldb/example/weighted.rq");
        let inverse = q.replace("?s <urn:edge>+ ?t", "?t ^(<urn:edge>+) ?s");
        for synopsis in [None, Some(&stats)] {
            for query in [q, &inverse] {
                let QueryResult::Solutions { rows, .. } = query_with(
                    &disk,
                    query,
                    &Options {
                        stats: synopsis,
                        ..Default::default()
                    },
                )
                .unwrap() else {
                    panic!("expected projected count")
                };
                let count: Term = Literal::new_typed_literal("11", xsd::INTEGER).into();
                assert_eq!(rows, vec![vec![Some(count)]]);
            }
        }
        return;
    }
    let home = env::temp_dir().join(format!("tl-repr-degrees-{}", std::process::id()));
    fs::create_dir(&home).unwrap();
    let data: &[u8] = include_bytes!("../../../docs/vldb/example/graph.nt");
    let graph = MemorySnapshot::from_ntriples(data).unwrap();
    write_disk_snapshot(home.join("graph"), &graph).unwrap();
    for (name, sweep) in [
        ("stats", "auto"),
        ("stats", "column"),
        ("directory", "auto"),
    ] {
        let log = home.join(format!("{name}-{sweep}"));
        let mut cmd = Command::new(env::current_exe().unwrap());
        for (key, _) in env::vars_os() {
            if key.to_string_lossy().starts_with("TL_") {
                cmd.env_remove(key);
            }
        }
        let output = cmd
            .args([
                "--exact",
                std::thread::current().name().unwrap(),
                "--nocapture",
            ])
            .env("TL_CRJ", "paired")
            .env("TL_CRJ_FACTOR", "two_matched")
            .env("TL_CRJ_SWEEP", sweep)
            .env("TL_CRJ_DEGREE", name)
            .env("TL_REPR_LOG", &log)
            .env("TL_TEST_DEGREE_LOG", &log)
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        let trace = fs::read_to_string(&log).unwrap();
        let decisions: Vec<_> = trace
            .lines()
            .filter(|s| s.contains(r#""shape":"rectangle""#))
            .collect();
        assert_eq!(decisions.len(), 4, "{trace}");
        for (index, line) in decisions.iter().enumerate() {
            assert!(line.contains(r#""outcome":"Accepted""#), "{line}");
            if index < 2 || name != "stats" || sweep != "auto" {
                assert!(line.contains(r#""degree":null"#), "{line}");
            } else {
                assert!(line.contains(r#""reason":"Degree""#), "{line}");
                let roots = if index == 2 { "[5, 4]" } else { "[4, 5]" };
                assert!(line.contains(&format!(r#""roots":{roots}"#)), "{line}");
            }
        }
    }
    fs::remove_dir_all(home).unwrap();
}
