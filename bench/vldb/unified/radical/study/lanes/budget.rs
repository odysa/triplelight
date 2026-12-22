//! Candidate enumeration keeps raw physical orientations, equal-width
//! divisors and variable segmentations on the same byte scale.
use super::{
    chains::{Census, Chain},
    frontier::Frontier,
    invalid, marks,
    prices::Profile,
    Policy, Shape, LIMIT,
};
use std::io;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Scope {
    Raw,
    Aligned,
    Variable,
    Single,
    All,
}

fn parse(mode: &str) -> io::Result<(Scope, Option<Policy>)> {
    if mode == "single" {
        return Ok((Scope::Single, None));
    }
    if mode == "all" {
        return Ok((Scope::All, None));
    }
    let (encoding, decoder) = mode.split_once('-').ok_or(invalid("unknown policy"))?;
    let scope = match encoding {
        "raw" => Scope::Raw,
        "aligned" => Scope::Aligned,
        "variable" => Scope::Variable,
        _ => return Err(invalid("unknown encoding")),
    };
    let policy = match decoder {
        "posting" => Policy::Posting,
        "subject" => Policy::Subject,
        "mixed" => Policy::Mixed,
        "dual" => Policy::Dual,
        _ => return Err(invalid("unknown decoder")),
    };
    Ok((scope, Some(policy)))
}

pub(crate) struct Plan {
    pub(super) shape: Shape,
    pub(super) starts: Vec<u64>,
    pub(super) reversed: Vec<u64>,
    price: u64,
}

impl Plan {
    pub fn score(&self) -> u64 {
        self.price
    }
    pub fn workspace(&self) -> usize {
        8 * (self.starts.capacity() + self.reversed.capacity())
    }
}

struct Candidate {
    shape: Shape,
    score: u64,
    segments: Vec<u32>,
}

impl Candidate {
    fn consider(self, limit: usize, best: &mut Option<Self>) {
        let rank = |c: &Self| {
            (
                c.score,
                c.shape.bytes(),
                c.shape.policy,
                std::cmp::Reverse(c.shape.width),
            )
        };
        if self.shape.bytes() <= limit && best.as_ref().is_none_or(|b| rank(&self) < rank(b)) {
            *best = Some(self);
        }
    }
}

pub(crate) struct Search {
    census: Census,
    chains: Vec<Chain>,
    tables: Vec<Profile>,
    calls: u64,
    work: Frontier,
    starts_peak: usize,
    chosen_edges: usize,
    chosen_gaps: usize,
}

impl Search {
    pub fn price(p: &[u32], mass: &[[u32; 2]]) -> io::Result<Self> {
        if p.len() != mass.len() || p.len() > LIMIT {
            return Err(invalid("invalid slot count"));
        }
        let (census, chains) = Census::discover(p)?;
        let mut tables = Vec::with_capacity(chains.len());
        let mut calls = 0;
        for &chain in &chains {
            let table = Profile::new(chain, p, mass, census.marked())?;
            calls += table.calls();
            tables.push(table);
        }
        if calls > u32::MAX as u64 {
            return Err(invalid("forecast mass exceeds u32"));
        }
        Ok(Self {
            census,
            chains,
            tables,
            calls,
            work: Frontier::default(),
            starts_peak: 0,
            chosen_edges: 0,
            chosen_gaps: 0,
        })
    }

    fn fixed(&mut self, n: usize, width: usize, policy: Policy) -> Candidate {
        let mut shape = Shape {
            n,
            width,
            policy,
            r: 0,
            m: 0,
        };
        let mut score = if width == 0 { 20 * self.calls } else { 0 };
        let mixed = policy == Policy::Mixed;
        if mixed {
            score += 8 * self.calls;
        }
        for (chain, table) in self.chains.iter().zip(&self.tables) {
            let step = if width == 0 { chain.width } else { width };
            let k = chain.width / step;
            shape.r += k * chain.period;
            if policy != Policy::Dual {
                shape.m += k * marks(chain.period);
            }
            score += if mixed {
                (0..chain.width)
                    .step_by(step)
                    .map(|a| self.work.score(table, a, a + step))
                    .sum()
            } else {
                table.uniform(policy)
            };
        }
        Candidate {
            shape,
            score,
            segments: Vec::new(),
        }
    }

    fn variable(&mut self, n: usize, limit: usize) -> io::Result<Option<Candidate>> {
        let base = 12 * n.div_ceil(64);
        let Some(cap) = limit.checked_sub(base) else {
            return Ok(None);
        };
        let word = if self.census.marked() { 20 } else { 8 };
        let chains = &self.chains;
        let Some(result) = self.work.optimum(chains, &self.tables, cap, word)? else {
            return Ok(None);
        };
        let mut shape = Shape {
            n,
            width: 0,
            policy: Policy::Mixed,
            r: 0,
            m: 0,
        };
        let mut left = result.starts.as_slice();
        for c in chains {
            let count = left.partition_point(|&i| (i as usize) < c.origin + c.width);
            shape.r += count * c.period;
            shape.m += count * marks(c.period);
            left = &left[count..];
        }
        assert_eq!(shape.bytes(), base + result.bytes);
        self.starts_peak = 4 * result.starts.capacity();
        Ok(Some(Candidate {
            shape,
            score: result.cost + 28 * self.calls,
            segments: result.starts,
        }))
    }

    fn materialize(&mut self, p: &[u32], candidate: Candidate) -> Plan {
        let Candidate {
            shape,
            score,
            segments,
        } = candidate;
        let mut starts = vec![0; shape.variable_words()];
        let mixed = shape.policy == Policy::Mixed;
        let mut reversed = vec![0; if mixed { p.len().div_ceil(64) } else { 0 }];
        let mut cuts = segments.iter().copied().map(|x| x as usize).peekable();
        if mixed || shape.width == 0 {
            for (c, prices) in self.chains.iter().zip(&self.tables) {
                let mut lo = 0;
                while lo < c.width {
                    let mut raw = c.origin + lo;
                    let hi = if shape.width != 0 {
                        lo + shape.width
                    } else if mixed {
                        assert_eq!(cuts.next(), Some(raw));
                        cuts.peek()
                            .map_or(c.width, |&x| (x - c.origin).min(c.width))
                    } else {
                        c.width
                    };
                    let mut flip = false;
                    self.chosen_edges += c.period;
                    for pos in 0..c.period {
                        if mixed && pos % super::STRIDE == 0 {
                            self.chosen_gaps += 1;
                            flip = prices.reverse(lo, hi, pos / super::STRIDE);
                        }
                        if shape.width == 0 {
                            starts[raw / 64] |= 1 << (raw % 64);
                        }
                        if flip {
                            reversed[raw / 64] |= 1 << (raw % 64);
                        }
                        raw = p[raw] as usize;
                    }
                    lo = hi;
                }
            }
        }
        Plan {
            shape,
            starts,
            reversed,
            price: score,
        }
    }

    pub fn choose(&mut self, p: &[u32], limit: usize, mode: &str) -> io::Result<Option<Plan>> {
        let (scope, policy) = parse(mode)?;
        let mut best = None;
        let n = p.len();
        for key in [
            Policy::Posting,
            Policy::Subject,
            Policy::Dual,
            Policy::Mixed,
        ] {
            if policy.is_some_and(|v| v != key) || scope == Scope::Single && key == Policy::Dual {
                continue;
            }
            if scope != Scope::Variable {
                let h = if scope == Scope::Raw {
                    1
                } else {
                    self.census.width()
                };
                self.fixed(n, h, key).consider(limit, &mut best);
                // Every proper equal-width refinement at least doubles
                // the number of slots. A dual at h then fits and wins.
                if key == Policy::Mixed && scope != Scope::All {
                    for d in 1..h {
                        if h % d == 0 {
                            self.fixed(n, d, key).consider(limit, &mut best);
                        }
                    }
                }
            }
            if matches!(scope, Scope::All | Scope::Single | Scope::Variable) {
                if key != Policy::Mixed {
                    self.fixed(n, 0, key).consider(limit, &mut best);
                } else if best.as_ref().is_none_or(|b| b.score >= 32 * self.calls) {
                    // A variable mixed lookup cannot cost under 32 B.
                    if let Some(c) = self.variable(n, limit)? {
                        c.consider(limit, &mut best);
                    }
                }
            }
        }
        Ok(best.map(|b| self.materialize(p, b)))
    }

    pub fn report(&self, n: usize, selected: Option<&Plan>) {
        let [lanes, chains, coarse, marks, discovery_reads] = self.census.report();
        let [conflicts, cells, steps, joins, states, peak] = self.work.report();
        let descriptor = self.chains.capacity() * size_of::<Chain>();
        let tables = self.tables.capacity() * size_of::<Profile>()
            + self.tables.iter().map(Profile::bytes).sum::<usize>();
        let selection = self.starts_peak + selected.map_or(0, Plan::workspace);
        let scratch = descriptor + tables + selection.max(peak as usize);
        // Include possible simultaneous old and new descriptor allocations.
        let discovery = 2 * descriptor + 8 * n.div_ceil(64);
        println!("lanes={lanes} chains={chains} coarse={coarse} marks={marks} divisor={} discovery_reads={discovery_reads} profile_reads={} forecasts={} conflict_tests={conflicts} gap_prices={cells} relaxations={steps} joins={joins} retained_states={states} tracing_reads={} tracing_gaps={} plan_scratch={}",self.census.width(),12*n,self.calls,4*self.chosen_edges,self.chosen_gaps,scratch.max(discovery));
    }
}
