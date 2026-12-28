//! Trusted UTF-8 TSV input in strict (case, subject, object) order.
use std::{
    fs::File,
    io::{BufRead, BufReader},
    path::Path,
};

type Edge = (u64, u64);
pub struct Case {
    pub id: u64,
    pub name: String,
    pub raw: Vec<Edge>,
    pub wants: Vec<Edge>,
}

fn demand(raw: &[Edge]) -> Vec<Edge> {
    let anchors: [Edge; 4] = std::array::from_fn(|j| raw[(raw.len() - 1) * j / 3]);
    let mut result = Vec::with_capacity(20);
    for (s, _) in anchors {
        for (_, t) in anchors {
            result.push((s, t));
        }
    }
    result.extend(anchors);
    result
}

pub fn sample(path: &Path) -> Vec<Case> {
    let mut rows = BufReader::new(File::open(path).unwrap()).lines();
    assert_eq!(rows.next().unwrap().unwrap(), "case\tsubject\tobject");
    let mut cases: Vec<Case> = Vec::new();
    for line in rows {
        let line = line.unwrap();
        let mut values = line.split('\t').map(|s| {
            assert!(s.bytes().all(|c| c.is_ascii_digit()));
            s.parse::<u64>().unwrap()
        });
        let [id, x, y] = std::array::from_fn(|_| values.next().unwrap());
        assert!(values.next().is_none());
        if id == cases.len() as u64 {
            assert!(cases.len() < 7777);
            cases.push(Case {
                id,
                name: id.to_string(),
                raw: Vec::new(),
                wants: Vec::new(),
            });
        }
        let case = cases.last_mut().expect("cases start at zero");
        assert_eq!(case.id, id, "cases must be consecutive");
        assert!(case.raw.last().is_none_or(|&e| e < (x, y)), "edge order");
        assert!(case.raw.len() < 65_536);
        case.raw.push((x, y));
    }
    assert!(!cases.is_empty());
    for case in &mut cases {
        case.wants = demand(&case.raw);
    }
    cases
}
