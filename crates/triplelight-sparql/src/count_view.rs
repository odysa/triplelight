//! Algebra matching for administrator-declared exact join-count views.
//! Storage, snapshot eligibility and entailment checks belong to the caller.
use crate::rdf::Variable;
use crate::{
    AggregateExpression, AggregateFunction, Expression, GraphPattern, NamedNodePattern, Query,
    TermPattern, TriplePattern,
};

mod registry;
pub use registry::CountViewRegistry;
pub mod range;

/// A validated `GROUP BY ?key` witness-count declaration over a pure BGP.
#[derive(Clone, Debug)]
pub struct CountViewDefinition {
    build_query: Query,
    pattern_count: usize,
    signature: Vec<String>,
    shape: Shape,
    key_profile: Vec<String>,
    predicates: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Shape {
    predicates: Vec<String>,
    constants: Vec<String>,
    variable_count: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CountViewAggregate {
    All,
    DistinctKey,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CountViewMatch {
    pub aggregate: CountViewAggregate,
    pub output: Variable,
}

impl CountViewDefinition {
    /// Parses a declaration. Unsupported algebra is an error, not a partial match.
    pub fn parse(text: &str) -> Result<Self, String> {
        let query = crate::parse_query(text, None).map_err(|e| e.to_string())?;
        Self::from_query(&query).ok_or_else(|| {
            "count view requires SELECT ?key (COUNT(*) AS ?count) over a pure BGP GROUP BY ?key"
                .into()
        })
    }

    pub fn from_query(query: &Query) -> Option<Self> {
        let (projected, group_keys, aggregates, patterns, alias) = select_group(query)?;
        let [key] = group_keys else { return None };
        let [(aggregate_var, AggregateExpression::CountSolutions { distinct: false })] = aggregates
        else {
            return None;
        };
        if projected.len() != 2
            || !projected.contains(key)
            || !projected.contains(&alias.output)
            || alias.source != *aggregate_var
            || alias.output == *key
        {
            return None;
        }
        let shape = shape(patterns)?;
        let key_profile = key_profile(patterns, key);
        let (signature, predicates) = canonical(patterns, key)?;
        Some(Self {
            build_query: query.clone(),
            pattern_count: patterns.len(),
            signature,
            shape,
            key_profile,
            predicates,
        })
    }

    /// Only matches query algebra. A caller must additionally check the base identity,
    /// declaration hash, simple entailment, default-graph mode and the same-snapshot
    /// overlay predicate set before serving a view.
    pub fn match_algebra(&self, query: &Query) -> Option<CountViewMatch> {
        let (projected, group_keys, aggregates, patterns, alias) = select_group(query)?;
        if !group_keys.is_empty() || projected.len() != 1 || projected[0] != alias.output {
            return None;
        }
        let [(aggregate_var, aggregate)] = aggregates else {
            return None;
        };
        if alias.source != *aggregate_var {
            return None;
        }
        if patterns.len() != self.pattern_count || shape(patterns)? != self.shape {
            return None;
        }
        let (kind, candidates): (CountViewAggregate, Vec<&Variable>) = match aggregate {
            AggregateExpression::CountSolutions { distinct: false } => {
                (CountViewAggregate::All, bgp_variables(patterns))
            }
            AggregateExpression::FunctionCall {
                name: AggregateFunction::Count,
                expr: Expression::Variable(key),
                distinct: true,
            } => (CountViewAggregate::DistinctKey, vec![key]),
            _ => return None,
        };
        if candidates.into_iter().any(|key| {
            key_profile(patterns, key) == self.key_profile
                && canonical(patterns, key).is_some_and(|(sig, _)| sig == self.signature)
        }) {
            Some(CountViewMatch {
                aggregate: kind,
                output: alias.output,
            })
        } else {
            None
        }
    }

    /// The validated declaration as one algebra value for the view builder.
    pub fn build_query(&self) -> Query { self.build_query.clone() }
    pub fn predicates(&self) -> &[String] {
        &self.predicates
    }

    /// Versioned, unambiguous bytes for the storage definition hash. A changed
    /// normalization algorithm must bump this prefix and rebuild persisted views.
    pub fn definition_bytes(&self) -> Vec<u8> {
        let mut bytes = b"count-view-1\0".to_vec();
        for triple in &self.signature {
            bytes.extend_from_slice(&(triple.len() as u32).to_le_bytes());
            bytes.extend_from_slice(triple.as_bytes());
        }
        bytes
    }
}

struct Alias {
    output: Variable,
    source: Variable,
}

/// Accepts only the outer `Project` and its optional aggregate-alias `Extend`.
/// This deliberately rejects slices, order, distinct, reduced and HAVING.
fn select_group(
    query: &Query,
) -> Option<(
    &[Variable],
    &[Variable],
    &[(Variable, AggregateExpression)],
    &[TriplePattern],
    Alias,
)> {
    let Query::Select {
        dataset: None,
        pattern,
        ..
    } = query
    else {
        return None;
    };
    let GraphPattern::Project {
        inner,
        variables: projected,
    } = pattern
    else {
        return None;
    };
    let (inner, alias) = if let GraphPattern::Extend {
        inner,
        variable,
        expression: Expression::Variable(source),
    } = inner.as_ref()
    {
        (
            inner.as_ref(),
            Some(Alias {
                output: variable.clone(),
                source: source.clone(),
            }),
        )
    } else {
        (inner.as_ref(), None)
    };
    let GraphPattern::Group {
        inner,
        variables: keys,
        aggregates,
    } = inner
    else {
        return None;
    };
    let GraphPattern::Bgp { patterns } = inner.as_ref() else {
        return None;
    };
    let [(aggregate_var, _)] = aggregates.as_slice() else {
        return None;
    };
    let alias = alias.unwrap_or_else(|| Alias {
        output: aggregate_var.clone(),
        source: aggregate_var.clone(),
    });
    Some((projected, keys, aggregates, patterns, alias))
}

fn bgp_variables(patterns: &[TriplePattern]) -> Vec<&Variable> {
    let mut vars = Vec::new();
    for pattern in patterns {
        for term in [&pattern.subject, &pattern.object] {
            if let TermPattern::Variable(var) = term
                && !vars.contains(&var)
            {
                vars.push(var)
            }
        }
    }
    vars
}

/// A cheap pattern fingerprint that retains predicate and constant multiplicity.
fn shape(patterns: &[TriplePattern]) -> Option<Shape> {
    if patterns.is_empty() || patterns.len() > 16 {
        return None;
    }
    let variable_count = bgp_variables(patterns).len();
    if variable_count > 7 {
        return None;
    }
    let mut predicates = Vec::with_capacity(patterns.len());
    let mut constants = Vec::new();
    for pattern in patterns {
        let NamedNodePattern::NamedNode(predicate) = &pattern.predicate else {
            return None;
        };
        predicates.push(predicate.as_str().to_owned());
        for (position, term) in [("S", &pattern.subject), ("O", &pattern.object)] {
            let value = match term {
                TermPattern::NamedNode(n) => Some(format!("I{}", field(n.as_str()))),
                TermPattern::Literal(l) => Some(format!("L{}", field(&l.to_string()))),
                TermPattern::Variable(_) => None,
                _ => return None,
            };
            if let Some(value) = value {
                constants.push(format!("{position}{value}"))
            }
        }
    }
    predicates.sort();
    constants.sort();
    Some(Shape {
        predicates,
        constants,
        variable_count,
    })
}

fn key_profile(patterns: &[TriplePattern], key: &Variable) -> Vec<String> {
    let mut profile = Vec::new();
    for pattern in patterns {
        let NamedNodePattern::NamedNode(predicate) = &pattern.predicate else {
            continue;
        };
        if matches!(&pattern.subject, TermPattern::Variable(v) if v == key) {
            profile.push(format!("S{}", field(predicate.as_str())));
        }
        if matches!(&pattern.object, TermPattern::Variable(v) if v == key) {
            profile.push(format!("O{}", field(predicate.as_str())));
        }
    }
    profile.sort();
    profile
}

/// Pins the declared group key to slot zero, then takes the smallest encoding
/// over all other variable bijections. Triple order is sorted, multiplicity kept.
fn canonical(patterns: &[TriplePattern], key: &Variable) -> Option<(Vec<String>, Vec<String>)> {
    if patterns.is_empty() || patterns.len() > 16 {
        return None;
    }
    let mut variables = bgp_variables(patterns);
    if variables.len() > 7 || !variables.contains(&key) {
        return None;
    }
    variables.retain(|v| *v != key);
    variables.sort_by(|a, b| a.as_str().cmp(b.as_str()));
    let mut predicates = Vec::new();
    for pattern in patterns {
        let NamedNodePattern::NamedNode(predicate) = &pattern.predicate else {
            return None;
        };
        predicates.push(predicate.as_str().to_owned());
        // Blank nodes and RDF-star need their own scope and equality rules.
        if !supported_term(&pattern.subject) || !supported_term(&pattern.object) {
            return None;
        }
    }
    predicates.sort();
    predicates.dedup();
    let mut best = None;
    permutations(&mut variables, 0, &mut |order| {
        let mut triples = Vec::with_capacity(patterns.len());
        for pattern in patterns {
            let subject = encode_term(&pattern.subject, key, order).expect("validated term");
            let object = encode_term(&pattern.object, key, order).expect("validated term");
            let NamedNodePattern::NamedNode(predicate) = &pattern.predicate else {
                unreachable!()
            };
            triples.push(format!(
                "{}{}{}",
                field(&subject),
                field(predicate.as_str()),
                field(&object)
            ));
        }
        triples.sort();
        if best.as_ref().is_none_or(|prev| triples < *prev) {
            best = Some(triples)
        }
    });
    Some((best?, predicates))
}

fn supported_term(term: &TermPattern) -> bool {
    matches!(
        term,
        TermPattern::NamedNode(_) | TermPattern::Literal(_) | TermPattern::Variable(_)
    )
}

fn encode_term(term: &TermPattern, key: &Variable, others: &[&Variable]) -> Option<String> {
    match term {
        TermPattern::NamedNode(n) => Some(format!("I{}", field(n.as_str()))),
        TermPattern::Literal(l) => Some(format!("L{}", field(&l.to_string()))),
        TermPattern::Variable(v) if v == key => Some("V0".into()),
        TermPattern::Variable(v) => others
            .iter()
            .position(|other| *other == v)
            .map(|i| format!("V{}", i + 1)),
        _ => None,
    }
}

fn field(s: &str) -> String {
    format!("{}:{s}", s.len())
}

fn permutations<T>(items: &mut [T], first: usize, f: &mut impl FnMut(&[T])) {
    if first == items.len() {
        f(items);
        return;
    }
    for i in first..items.len() {
        items.swap(first, i);
        permutations(items, first + 1, f);
        items.swap(first, i);
    }
}

#[cfg(test)]
mod tests;
