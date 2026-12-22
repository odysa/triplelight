use super::*;
use std::collections::BTreeSet;

fn apply(p: &[u64], trace: &[Probe], mode: Mode, repeats: u32) -> Outcome {
    let mut col = Column::new(p);
    let index = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    let job = Batch {
        trace,
        mode,
        repeats,
    };
    if matches!(mode, Mode::Window | Mode::Single) {
        let mut out = Outcome::default();
        let program = job.compile(&index, &col, &mut out).unwrap();
        let lines = program.manifest().iter().copied().collect::<BTreeSet<_>>();
        assert_eq!(lines.len(), program.manifest().len());
        for _ in 0..2 {
            let mut actual = BTreeSet::new();
            program.turn(&index, &mut col, |line| {
                actual.insert(line);
            });
            assert_eq!(lines, actual);
        }
        assert!(col == Column::new(p));
    }
    let result = job.execute(&index, &mut state, &mut col).unwrap();
    assert!(col == Column::new(p));
    assert_eq!(state.layout(), Orientation::Posting);
    result
}
fn cycles(n: usize, blocks: &[(usize, usize)]) -> Vec<u64> {
    let mut p = (0..n as u64).collect::<Vec<_>>();
    for &(start, len) in blocks {
        p[start..start + len].rotate_left(1);
    }
    p
}
fn inverse(p: &[u64], slot: usize) -> Probe {
    Probe {
        source: slot as u32,
        expected: p.iter().position(|&x| x == slot as u64).unwrap() as u32,
        backward: true,
    }
}

#[test]
fn four_requests_can_be_necessary_and_sufficient_after_line_sharing() {
    let p = cycles(256, &[(0, 16), (16, 16), (64, 17)]);
    let trace = [inverse(&p, 3), inverse(&p, 23)];
    for r in 1..=4 {
        let out = apply(&p, &trace, Mode::Window, r);
        let other = apply(&p, &trace, Mode::Single, r);
        assert_eq!(out.cost.posting, other.applied);
        assert_eq!(out.cost.posting - out.applied, if r == 4 { 16 } else { 0 });
        assert_eq!(out.planning.selected, if r == 4 { 2 } else { 0 });
    }
}

#[test]
fn two_cycles_can_change_the_decoder_without_writing() {
    let p = cycles(2, &[(0, 2)]);
    let result = apply(&p, &[inverse(&p, 0)], Mode::Window, 1);
    assert_eq!(result.applied, 16);
    assert_eq!(result.cost.posting, 32);
    assert_eq!(result.moves[0].writes, 0);
}

fn alternate(p: &[u64], seed: usize) -> Vec<Probe> {
    let mut trace = Vec::new();
    for (i, &x) in p.iter().enumerate() {
        let direct = Probe {
            source: i as u32,
            expected: x as u32,
            backward: false,
        };
        let back = Probe {
            source: x as u32,
            expected: i as u32,
            backward: true,
        };
        if (i * 11 + seed) % 7 < 2 {
            trace.push(direct);
        }
        if (x as usize * 3 + seed) % 7 < 4 {
            trace.push(back);
            if i % 3 == 1 {
                trace.push(back);
            }
        }
    }
    trace.reverse();
    trace
}

#[test]
fn arbitrary_paths_restore_every_role_and_packed_fragment() {
    let mut seed = 12012u64;
    for n in (1..=165).chain([255, 256, 257, 509, 512, 513, 1025, 4097]) {
        let mut p = (0..n as u64).collect::<Vec<_>>();
        for i in 1..n {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            p.swap(i, ((seed >> 32) as usize) % (i + 1));
        }
        for r in [1, 3, 5, 29] {
            let trace = alternate(&p, n + r);
            let w = apply(&p, &trace, Mode::Window, r as u32);
            let s = apply(&p, &trace, Mode::Single, r as u32);
            let b = apply(&p, &trace, Mode::Stay, r as u32);
            assert_eq!(w.cost.posting, b.applied);
            assert_eq!(w.cost.independent, s.applied);
            assert!(w.applied <= s.applied && s.applied <= b.applied);
        }
    }
}

#[test]
fn every_positive_group_has_exact_movement_and_least_optimal_flags() {
    for n in 1..=111 {
        let p = cycles(n, &[(0, n)]);
        let mut col = Column::new(&p);
        let index = Shortcuts::build(&col).unwrap();
        let mut anchors = vec![0];
        if n > 16 {
            anchors.extend((16..n).step_by(16));
        }
        let states = [
            State::default(),
            State {
                layout: Orientation::Subject,
                directions: Vec::new(),
            },
        ];
        for repeats in [1, 4, 7, 19] {
            let mut trace = alternate(&p, n + repeats);
            for &x in &anchors {
                trace.push(inverse(&p, x));
            }
            let job = Batch {
                trace: &trace,
                repeats: repeats as u32,
                mode: Mode::Window,
            };
            let mut out = Outcome::default();
            let program = job.compile(&index, &col, &mut out).unwrap();
            let mut least = usize::MAX;
            let mut minimum = u64::MAX;
            for choice in 0..1usize << anchors.len() {
                let move_once = |col: &mut Column| {
                    let mut w = Work::default();
                    let mut bill = 0;
                    let mut lines = BTreeSet::new();
                    for (i, &a) in anchors.iter().enumerate() {
                        if choice & (1 << i) == 0 || n - a <= 2 {
                            continue;
                        }
                        let group = index.gather(col, a, &mut w);
                        bill += 8;
                        group.rewrite(col, &mut w, |word| {
                            lines.insert(word / 8);
                            bill += 8;
                        });
                    }
                    bill + w.read_bytes + 72 * lines.len() as u64
                };
                let enter = move_once(&mut col);
                let mut reads = Work::default();
                for p in &trace {
                    let src = p.source as usize;
                    let slot = if p.backward { p.expected } else { p.source };
                    let state = &states[(choice >> (slot / 16)) & 1];
                    let value = if p.backward {
                        index.incoming(state, &col, src, &mut reads)
                    } else {
                        index.outgoing(state, &col, src, &mut reads)
                    };
                    assert_eq!(value, p.expected as usize);
                }
                let leave = move_once(&mut col);
                assert!(col == Column::new(&p));
                let cost = enter + leave + reads.read_bytes * repeats as u64;
                if cost < minimum {
                    minimum = cost;
                    least = choice;
                } else if cost == minimum {
                    least &= choice;
                }
            }
            assert_eq!(minimum, out.cost.tagged);
            for (i, p) in trace.iter().enumerate() {
                let slot = if p.backward { p.expected } else { p.source };
                assert_eq!(program.turned(i), (least >> (slot / 16)) & 1 != 0);
            }
        }
    }
}

#[test]
fn invalid_inputs_refuse_and_wrong_witnesses_still_restore() {
    let p = cycles(73, &[(0, 73)]);
    let mut col = Column::new(&p);
    let index = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    for mode in [
        Mode::Window,
        Mode::Single,
        Mode::Stay,
        Mode::Cache,
        Mode::Answers,
    ] {
        for (source, expected, repeats) in [(2, 0, 33), (73, 1, 1), (2, 1, 0), (2, 1, u32::MAX)] {
            let trace = [
                inverse(&p, 1),
                Probe {
                    source,
                    expected,
                    backward: true,
                },
            ];
            let job = Batch {
                trace: &trace,
                mode,
                repeats,
            };
            assert!(job.execute(&index, &mut state, &mut col).is_err());
            assert!(col == Column::new(&p));
        }
        let empty = Batch {
            trace: &[],
            mode,
            repeats: u32::MAX,
        };
        assert_eq!(
            empty.execute(&index, &mut state, &mut col).unwrap().applied,
            0
        );
    }
}

#[test]
fn preflight_does_not_expand_with_unseen_edges_or_unexecuted_repeats() {
    let n = 1_253_567_798;
    for (q, repeats, expected) in [
        (0, 1, 48),
        (10_000, 1, 12_780_952),
        (10_000, 8, 46_886_680),
        (32_768, 4, 148_115_504),
        (100_000, 1, 125_449_736),
        (100_000, 8, 460_215_560),
    ] {
        let plan = Batch::workspace(Mode::Window, n, q, repeats).unwrap();
        assert_eq!(plan, expected);
        assert_eq!(
            plan,
            Batch::workspace(Mode::Single, u32::MAX as usize, q, repeats).unwrap()
        );
        assert_eq!(12 * q, Batch::workspace(Mode::Stay, n, q, repeats).unwrap());
    }
    assert!(Batch::workspace(Mode::Window, n, 2, u32::MAX).is_err());
    assert!(Batch::workspace(Mode::Window, n, 0, 0).is_err());
}

fn total(out: &Outcome) -> u128 {
    u128::from(out.applied) + u128::from(out.planning.packed) + out.planning.vectors
}
#[test]
fn answering_roles_dominates_the_known_trace_reversal_including_discovery() {
    let mut seed = 12024u64;
    for n in (1..=127).chain([256, 257, 311, 513, 1025]) {
        let mut p = (0..n as u64).collect::<Vec<_>>();
        for i in 1..n {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            p.swap(i, ((seed >> 32) as usize) % (i + 1));
        }
        let direct = p
            .iter()
            .enumerate()
            .map(|(i, &x)| Probe {
                source: i as u32,
                expected: x as u32,
                backward: false,
            })
            .collect::<Vec<_>>();
        for trace in [direct, alternate(&p, n), vec![inverse(&p, n - 1); 32]] {
            for r in [1, 5] {
                let w = apply(&p, &trace, Mode::Window, r);
                let a = apply(&p, &trace, Mode::Answers, r);
                let c = apply(&p, &trace, Mode::Cache, r);
                if !trace.is_empty() {
                    assert!(total(&a) < total(&w));
                }
                assert!(a.peak <= w.peak);
                assert_eq!(c.reads, w.cost.posting / u64::from(r));
                assert_eq!(c.memo, if r == 1 { 0 } else { 4 * c.probes });
                assert_eq!(a.memo, if n == 1 { 0 } else { 4 * a.probes });
                assert_eq!(a.reads, 0);
                assert_eq!(a.moves[0].switched + c.moves[0].switched, 0);
            }
        }
    }
}
