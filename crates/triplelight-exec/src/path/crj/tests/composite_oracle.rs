//! Opt-in native trace capture for fixed graph challenges. No oracle logic.
//! Use a fresh output directory and one test thread.
use super::protocol::{Race, Ratio};
use super::*;
use std::io::Write;

struct Fixture {
    name: &'static str,
    edges: &'static [[u64; 2]],
    roots: &'static [u64],
    goal: u64,
    star: bool,
    known: bool,
    extra: &'static [[u64; 3]],
}

#[test]
#[ignore = "explicit private composite trace capture"]
fn capture_composite_oracle() {
    let output = std::path::PathBuf::from(
        std::env::var_os("TL_COMPOSITE_OUT").expect("set a new output directory"),
    );
    let trace = std::env::var_os("TL_COMPOSITE_NO_TRACE").is_none();
    let arm = std::env::var_os("TL_COMPOSITE_SCHEDULE");
    let schedule: fn(bool, Ratio) -> Race = match arm.as_deref().map(|s| s.to_str().expect("non-UTF8 schedule")) {
        None | Some("composite") => |meeting, price| Race::Composite { meeting, price },
        Some("rebate") => |meeting, price| Race::Rebate { meeting, price },
        Some("opposite") => |meeting, price| Race::OppositeTie { meeting, price },
        Some(name) => panic!("unregistered schedule {name}"),
    };
    std::fs::create_dir(&output).unwrap();
    let mut answers = std::fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(output.join("answers.jsonl"))
        .unwrap();
    for fixture in FIXTURES {
        for price in [Ratio::Quarter, Ratio::Equal, Ratio::Double] {
            for meeting in [false, true] {
                for reverse in [false, true] {
                    for inverse in [false, true] {
                        let schedule = schedule(meeting, price);
                        let mut cfg = options(Mode::Rolling { reverse, schedule });
                        cfg.trace = trace.then(|| output.join("trace.jsonl"));
                        cfg.log = Some(output.join("meters.jsonl"));
                        let edges: Vec<_> = fixture
                            .edges
                            .iter()
                            .map(|&[x, y]| {
                                if reverse != inverse {
                                    [y, 8, x]
                                } else {
                                    [x, 8, y]
                                }
                            })
                            .chain(fixture.extra.iter().copied())
                            .collect();
                        let db = Triples::new(&edges);
                        let mut walk = link(inverse, fixture.star);
                        if !fixture.known {
                            walk.predicate = None;
                        }
                        let mut batch = Crj::new(&db, walk, &cfg, None, 0, None).unwrap();
                        let mut rows: Vec<Row> = fixture
                            .roots
                            .iter()
                            .enumerate()
                            .map(|(i, &x)| {
                                let (s, t) = if reverse {
                                    (fixture.goal, x)
                                } else {
                                    (x, fixture.goal)
                                };
                                vec![TermId(s), TermId(t), TermId(i as u64 + 1)]
                            })
                            .collect();
                        let ok = batch.filter(&mut rows, (0, 1)).is_some();
                        batch.finish_producer(fixture.roots.len(), ok);
                        let triples: Vec<_> = rows
                            .iter()
                            .map(|row| {
                                assert_eq!(row.len(), 3);
                                [row[0].0, row[1].0, row[2].0]
                            })
                            .collect();
                        writeln!(
                            answers,
                            r#"{{"case":"{}-{}-i{}","ok":{},"rows":{:?}}}"#,
                            fixture.name,
                            cfg.name(cfg.mode),
                            u8::from(inverse),
                            ok,
                            triples
                        )
                        .unwrap();
                    }
                }
            }
        }
    }
    answers.flush().unwrap();
}

const FIXTURES: &[Fixture] = &[
    Fixture {
        name: "floor",
        edges: &[[1, 20], [2, 20], [10, 20], [11, 20], [20, 21], [21, 999]],
        roots: &[10, 11, 10, 11],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "ceil",
        edges: &[
            [1, 20],
            [2, 20],
            [3, 20],
            [4, 20],
            [5, 20],
            [6, 20],
            [7, 20],
            [8, 20],
            [9, 20],
            [10, 20],
            [11, 20],
            [20, 21],
            [21, 999],
        ],
        roots: &[10, 11, 10, 11],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "meet",
        edges: &[
            [1, 999],
            [2, 999],
            [3, 999],
            [4, 999],
            [5, 999],
            [6, 999],
            [7, 999],
            [10, 20],
            [11, 20],
            [20, 21],
            [21, 999],
        ],
        roots: &[10, 11, 10, 11],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "root",
        edges: &[
            [1, 999],
            [2, 999],
            [3, 999],
            [4, 999],
            [5, 999],
            [6, 999],
            [7, 999],
            [10, 20],
            [11, 20],
            [12, 999],
            [20, 21],
            [21, 999],
        ],
        roots: &[10, 11, 12, 10, 12],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "resume",
        edges: &[
            [1, 999],
            [2, 999],
            [3, 999],
            [4, 999],
            [5, 999],
            [6, 999],
            [7, 999],
            [10, 20],
            [11, 20],
            [12, 999],
            [13, 200],
            [20, 21],
            [21, 999],
            [200, 999],
        ],
        roots: &[10, 11, 12, 13, 10, 13],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "start",
        edges: &[
            [1, 999],
            [2, 999],
            [3, 999],
            [4, 999],
            [10, 20],
            [10, 50],
            [11, 20],
            [11, 40],
            [11, 60],
            [12, 20],
            [12, 40],
            [20, 200],
            [50, 999],
            [51, 999],
            [52, 999],
            [53, 999],
            [54, 999],
            [60, 999],
            [100, 999],
            [101, 999],
            [102, 999],
            [103, 999],
            [104, 999],
            [105, 999],
            [106, 999],
            [107, 999],
            [108, 999],
            [109, 999],
            [110, 999],
            [111, 999],
            [112, 999],
            [113, 999],
            [114, 999],
            [115, 999],
            [116, 999],
            [117, 999],
            [118, 999],
            [119, 999],
            [120, 999],
            [121, 999],
            [122, 999],
            [123, 999],
            [124, 999],
            [125, 999],
            [126, 999],
            [127, 999],
            [128, 999],
            [129, 999],
            [130, 999],
            [200, 999],
        ],
        roots: &[10, 11, 12, 10, 12],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "interior",
        edges: &[
            [1, 999],
            [2, 999],
            [3, 999],
            [10, 20],
            [10, 50],
            [11, 20],
            [11, 60],
            [12, 20],
            [20, 200],
            [20, 210],
            [50, 999],
            [51, 999],
            [52, 999],
            [53, 999],
            [60, 999],
            [100, 999],
            [101, 999],
            [102, 999],
            [103, 999],
            [104, 999],
            [105, 999],
            [106, 999],
            [107, 999],
            [108, 999],
            [109, 999],
            [110, 999],
            [111, 999],
            [112, 999],
            [113, 999],
            [114, 999],
            [115, 999],
            [116, 999],
            [117, 999],
            [118, 999],
            [119, 999],
            [120, 999],
            [121, 999],
            [122, 999],
            [123, 999],
            [124, 999],
            [125, 999],
            [126, 999],
            [127, 999],
            [128, 999],
            [129, 999],
            [130, 999],
            [200, 999],
        ],
        roots: &[10, 11, 12, 10, 12],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "skip",
        edges: &[
            [1, 2],
            [3, 2],
            [3, 50],
            [10, 999],
            [11, 999],
            [12, 999],
            [13, 999],
            [14, 999],
            [15, 999],
            [16, 999],
            [17, 999],
            [18, 999],
            [19, 999],
            [20, 999],
            [21, 999],
            [22, 999],
            [23, 999],
            [24, 999],
            [25, 999],
            [26, 999],
            [27, 999],
            [28, 999],
            [29, 999],
            [30, 999],
            [31, 999],
            [32, 999],
            [33, 999],
            [34, 999],
            [35, 999],
            [36, 999],
            [37, 999],
            [38, 999],
            [39, 999],
            [40, 999],
            [50, 999],
        ],
        roots: &[1, 2, 3, 10, 1, 10],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "maximum",
        edges: &[
            [1, 200],
            [2, 200],
            [3, 999],
            [4, 999],
            [5, 999],
            [6, 999],
            [7, 999],
            [8, 999],
            [9, 999],
            [10, 999],
            [11, 999],
            [12, 999],
            [13, 999],
            [14, 999],
            [15, 999],
            [200, 18446744073709551615],
            [18446744073709551615, 999],
        ],
        roots: &[1, 2, 1, 2],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "drain",
        edges: &[
            [1, 999],
            [2, 999],
            [10, 20],
            [10, 21],
            [11, 20],
            [11, 22],
            [21, 999],
        ],
        roots: &[10, 11, 21, 10, 21],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "cycle",
        edges: &[[10, 20], [11, 12], [20, 999], [30, 999], [999, 30]],
        roots: &[999, 10, 11, 12, 999, 12],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "owners",
        edges: &[
            [20, 21],
            [21, 20],
            [22, 20],
            [23, 20],
            [23, 22],
            [23, 24],
            [24, 20],
            [24, 25],
            [25, 999],
            [26, 20],
            [26, 22],
            [26, 26],
            [70, 999],
            [71, 999],
            [72, 999],
            [73, 999],
            [74, 999],
            [75, 999],
            [76, 999],
            [77, 999],
            [78, 999],
            [79, 999],
            [80, 999],
            [81, 999],
            [82, 999],
            [83, 999],
            [84, 999],
            [85, 999],
            [86, 999],
            [87, 999],
            [88, 999],
            [89, 999],
            [90, 999],
            [91, 999],
            [92, 999],
            [93, 999],
            [94, 999],
            [95, 999],
            [96, 999],
            [97, 999],
            [98, 999],
            [99, 999],
            [100, 999],
            [101, 999],
            [102, 999],
            [103, 999],
            [104, 999],
            [105, 999],
            [106, 999],
            [107, 999],
            [108, 999],
            [109, 999],
            [110, 999],
            [111, 999],
            [112, 999],
            [113, 999],
            [114, 999],
            [115, 999],
            [116, 999],
            [117, 999],
            [118, 999],
            [119, 999],
            [120, 999],
            [121, 999],
            [122, 999],
            [123, 999],
            [124, 999],
        ],
        roots: &[20, 22, 21, 26, 23, 24, 999, 25, 20, 25],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "identity",
        edges: &[[13, 999], [20, 20], [20, 21], [999, 90]],
        roots: &[20, 999, 13, 21, 20, 21],
        goal: 999,
        star: true,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "absent",
        edges: &[[20, 21]],
        roots: &[20, 999, 21, 20, 21],
        goal: 999,
        star: true,
        known: true,
        extra: &[],
    },
    Fixture {
        name: "other_domain",
        edges: &[[20, 21]],
        roots: &[20, 999, 21, 20, 21],
        goal: 999,
        star: true,
        known: true,
        extra: &[[88, 77, 999]],
    },
    Fixture {
        name: "missing",
        edges: &[],
        roots: &[20, 999, 21, 20, 21],
        goal: 999,
        star: true,
        known: false,
        extra: &[[999, 77, 40]],
    },
    Fixture {
        name: "known_empty",
        edges: &[],
        roots: &[20, 999, 21, 20, 21],
        goal: 999,
        star: false,
        known: true,
        extra: &[[88, 77, 999]],
    },
    Fixture {
        name: "fee_boundary",
        edges: &[
            [1, 999],
            [2, 999],
            [3, 999],
            [4, 999],
            [5, 999],
            [6, 999],
            [7, 999],
            [8, 999],
            [10, 50],
            [11, 50],
            [25, 999],
            [50, 61],
            [50, 62],
            [50, 63],
            [50, 999],
            [70, 999],
        ],
        roots: &[10, 11, 25, 70, 10, 70],
        goal: 999,
        star: false,
        known: true,
        extra: &[],
    },
];
