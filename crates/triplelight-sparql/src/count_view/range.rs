//! Algebra-only declaration and subtree matching for the exact `(R, X) -> bag COUNT` view.
//! The caller still has to check the view's manifest, snapshot, overlay, interval proof and budget.
use super::{bgp_variables, field, permutations, supported_term};
use crate::rdf::Variable;
use crate::{AggregateExpression, AggregateFunction, Expression, GraphPattern, NamedNodePattern, Query, TermPattern, TriplePattern};

const XSD_DATE: &str = "http://www.w3.org/2001/XMLSchema#date";

#[derive(Clone, Debug)]
pub struct RangeCountDefinition {
    build_query: Query,
    signature: Vec<String>,
    predicates: Vec<String>,
    range_predicate: String,
}

/// A match is for the *entire* grouped BGP. `filters` are the original expressions;
/// the executor must apply them to each R run after the interval proof.
#[derive(Debug)]
pub struct RangeCountMatch<'a> {
    pub range: Variable,
    pub group: Variable,
    /// Every repeated COUNT occurrence (for example one in SELECT and one in HAVING).
    /// All receive the same value from the one range-sum operation.
    pub counts: Vec<Variable>,
    pub range_predicate: String,
    pub filters: Vec<&'a Expression>,
}

impl RangeCountDefinition {
    /// The first GROUP BY key is R, the second X. The declaration has no FILTER;
    /// query-specific bounds are checked by `match_group` and kept residual.
    pub fn parse(text: &str) -> Result<Self, String> {
        let query = crate::parse_query(text, None).map_err(|e| e.to_string())?;
        let Query::Select { dataset: None, pattern, .. } = &query else {
            return Err("range count view needs a default-graph SELECT".into());
        };
        let GraphPattern::Project { inner, variables: projected } = pattern else {
            return Err("range count view needs a projection".into());
        };
        let (group_node, alias) = if let GraphPattern::Extend {
            inner,
            variable,
            expression: Expression::Variable(source),
        } = inner.as_ref() {
            (inner.as_ref(), Some((variable, source)))
        } else {
            (inner.as_ref(), None)
        };
        let GraphPattern::Group { inner, variables: keys, aggregates } = group_node else {
            return Err("range count view needs a grouped BGP".into());
        };
        let [range, group] = keys.as_slice() else {
            return Err("range count view needs exactly two group keys: R then X".into());
        };
        let [(count, AggregateExpression::CountSolutions { distinct: false })] = aggregates.as_slice() else {
            return Err("range count view needs exactly one bag COUNT(*)".into());
        };
        let output = match alias {
            Some((output, source)) if source == count => output,
            Some(_) => return Err("range count alias must name the COUNT output".into()),
            None => count,
        };
        if range == group || count == range || count == group || projected.len() != 3
            || !projected.contains(range) || !projected.contains(group) || !projected.contains(output)
        {
            return Err("range count view must project R, X and COUNT".into());
        }
        let GraphPattern::Bgp { patterns } = inner.as_ref() else {
            return Err("range count view needs a pure BGP".into());
        };
        let range_predicate = sole_range_predicate(patterns, range)
            .ok_or("R must be the object of exactly one fixed-predicate triple")?;
        let (signature, predicates) = canonical_two(patterns, range, group)
            .ok_or("unsupported range count BGP")?;
        Ok(Self { build_query: query.clone(), signature, predicates, range_predicate })
    }

    pub fn build_query(&self) -> Query { self.build_query.clone() }
    pub fn predicates(&self) -> &[String] { &self.predicates }
    pub fn range_predicate(&self) -> &str { &self.range_predicate }

    /// Versioned definition bytes. A change to this normalization requires a new prefix.
    pub fn definition_bytes(&self) -> Vec<u8> {
        let mut bytes = b"range-count-view-2\0".to_vec();
        for part in &self.signature {
            bytes.extend_from_slice(&(part.len() as u32).to_le_bytes());
            bytes.extend_from_slice(part.as_bytes());
        }
        bytes
    }

    /// Match one Group node, after the caller has established a default dataset and
    /// that its surrounding algebra cannot observe an unstable group order.
    pub fn match_group<'a>(&self, node: &'a GraphPattern) -> Option<RangeCountMatch<'a>> {
        let GraphPattern::Group { inner, variables: keys, aggregates } = node else { return None };
        let [group] = keys.as_slice() else { return None };
        if aggregates.is_empty() { return None }
        let (patterns, filters) = filtered_bgp(inner)?;
        if filters.is_empty() { return None }
        let vars = bgp_variables(patterns);
        // Repeated COUNTs in SELECT/HAVING are separate aggregate variables in the AST.
        // Every one must count the same BGP bag; DISTINCT and other aggregates refuse.
        if !aggregates.iter().all(|(_, aggregate)| match aggregate {
            AggregateExpression::CountSolutions { distinct: false } => true,
            AggregateExpression::FunctionCall {
                name: AggregateFunction::Count,
                expr: Expression::Variable(v),
                distinct: false,
            } => vars.contains(&v),
            _ => false,
        }) { return None }
        // The range variable must be one of the BGP's bound variables and must
        // be the sole variable named by every range conjunct.
        for range in vars {
            if range == group || sole_range_predicate(patterns, range).as_deref() != Some(self.range_predicate()) {
                continue;
            }
            if !filters.iter().all(|expr| date_bound(expr, range)) { continue }
            if canonical_two(patterns, range, group).is_some_and(|(sig, _)| sig == self.signature) {
                return Some(RangeCountMatch {
                    range: range.clone(),
                    group: group.clone(),
                    counts: aggregates.iter().map(|(v, _)| v.clone()).collect(),
                    range_predicate: self.range_predicate.clone(),
                    filters,
                });
            }
        }
        None
    }
}

fn filtered_bgp<'a>(node: &'a GraphPattern) -> Option<(&'a [TriplePattern], Vec<&'a Expression>)> {
    let mut filters = Vec::new();
    let mut node = node;
    while let GraphPattern::Filter { expr, inner } = node {
        conjuncts(expr, &mut filters);
        node = inner;
    }
    let GraphPattern::Bgp { patterns } = node else { return None };
    Some((patterns, filters))
}

fn conjuncts<'a>(expr: &'a Expression, out: &mut Vec<&'a Expression>) {
    if let Expression::And(a, b) = expr {
        conjuncts(a, out);
        conjuncts(b, out);
    } else {
        out.push(expr);
    }
}

fn date_bound(expr: &Expression, range: &Variable) -> bool {
    let (a, b) = match expr {
        Expression::Greater(a, b) | Expression::GreaterOrEqual(a, b)
        | Expression::Less(a, b) | Expression::LessOrEqual(a, b) => (a.as_ref(), b.as_ref()),
        _ => return false,
    };
    matches!((a, b), (Expression::Variable(v), Expression::Literal(l))
        if v == range && l.datatype().as_str() == XSD_DATE)
        || matches!((a, b), (Expression::Literal(l), Expression::Variable(v))
        if v == range && l.datatype().as_str() == XSD_DATE)
}

fn sole_range_predicate(patterns: &[TriplePattern], range: &Variable) -> Option<String> {
    let mut hit = None;
    for triple in patterns {
        let mentions_range = matches!(&triple.subject, TermPattern::Variable(v) if v == range)
            || matches!(&triple.object, TermPattern::Variable(v) if v == range);
        if !mentions_range { continue }
        let (NamedNodePattern::NamedNode(p), TermPattern::Variable(v)) = (&triple.predicate, &triple.object)
        else { return None };
        if v != range || hit.is_some() { return None }
        hit = Some(p.as_str().to_owned());
    }
    hit
}

/// Pin R and X to slots 0 and 1; minimize over bijections of every other variable.
/// Sorting triples retains multiplicity and makes triple order immaterial.
fn canonical_two(patterns: &[TriplePattern], range: &Variable, group: &Variable) -> Option<(Vec<String>, Vec<String>)> {
    if patterns.is_empty() || patterns.len() > 16 || range == group { return None }
    let mut others = bgp_variables(patterns);
    if others.len() > 7 || !others.contains(&range) || !others.contains(&group) { return None }
    others.retain(|v| *v != range && *v != group);
    others.sort_by(|a, b| a.as_str().cmp(b.as_str()));
    let mut predicates = Vec::new();
    for triple in patterns {
        let NamedNodePattern::NamedNode(p) = &triple.predicate else { return None };
        if !supported_term(&triple.subject) || !supported_term(&triple.object) { return None }
        predicates.push(p.as_str().to_owned());
    }
    predicates.sort();
    predicates.dedup();
    let mut best: Option<Vec<String>> = None;
    permutations(&mut others, 0, &mut |order| {
        let encode = |term: &TermPattern| -> String {
            match term {
                TermPattern::NamedNode(n) => format!("I{}", field(n.as_str())),
                TermPattern::Literal(l) => format!("L{}", field(&l.to_string())),
                TermPattern::Variable(v) if v == range => "V0".into(),
                TermPattern::Variable(v) if v == group => "V1".into(),
                TermPattern::Variable(v) => format!("V{}", order.iter().position(|other| *other == v).unwrap() + 2),
                _ => unreachable!("validated term"),
            }
        };
        let mut triples: Vec<String> = patterns.iter().map(|t| {
            let NamedNodePattern::NamedNode(p) = &t.predicate else { unreachable!() };
            format!("{}{}{}", field(&encode(&t.subject)), field(p.as_str()), field(&encode(&t.object)))
        }).collect();
        triples.sort();
        if best.as_ref().is_none_or(|old| triples < *old) { best = Some(triples) }
    });
    Some((best?, predicates))
}

#[cfg(test)]
mod tests {
    use super::*;

    const PREFIX: &str = "PREFIX ex: <http://example.com/> PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>";
    const BGP: &str = "?review ex:reviewFor ?product . ?review ex:date ?date .";

    fn declaration() -> RangeCountDefinition {
        RangeCountDefinition::parse(&format!(
            "{PREFIX} SELECT ?date ?product (COUNT(*) AS ?n) WHERE {{ {BGP} }} GROUP BY ?date ?product"
        )).unwrap()
    }

    fn group_node(node: &GraphPattern) -> &GraphPattern {
        match node {
            GraphPattern::Group { .. } => node,
            GraphPattern::Project { inner, .. } | GraphPattern::Extend { inner, .. }
            | GraphPattern::Filter { inner, .. } => group_node(inner),
            _ => panic!("expected Group"),
        }
    }

    fn query_group(body: &str, count: &str) -> GraphPattern {
        let text = format!(
            "{PREFIX} SELECT ?product ({count} AS ?n) WHERE {{ {body} }} GROUP BY ?product"
        );
        let Query::Select { pattern, .. } = crate::parse_query(&text, None).unwrap() else { unreachable!() };
        group_node(&pattern).clone()
    }

    #[test]
    fn matches_bag_count_with_alpha_renaming_and_one_sided_date_bound() {
        let def = declaration();
        let renamed = "?r ex:date ?d . ?r ex:reviewFor ?p . FILTER(?d >= \"2008-04-26\"^^xsd:date)";
        let text = format!("{PREFIX} SELECT ?p (COUNT(?r) AS ?n) WHERE {{ {renamed} }} GROUP BY ?p");
        let Query::Select { pattern, .. } = crate::parse_query(&text, None).unwrap() else { unreachable!() };
        let matched = def.match_group(group_node(&pattern)).unwrap();
        assert_eq!(matched.range.as_str(), "d");
        assert_eq!(matched.group.as_str(), "p");
        assert_eq!(matched.filters.len(), 1);
    }

    #[test]
    fn refuses_distinct_and_non_equivalent_bgps() {
        let def = declaration();
        let range = "FILTER(?date < \"2008-05-24\"^^xsd:date)";
        assert!(def.match_group(&query_group(&format!("{BGP} {range}"), "COUNT(DISTINCT ?review)")).is_none());
        assert!(def.match_group(&query_group(&format!("{BGP} {range}"), "COUNT(DISTINCT *)")).is_none());
        assert!(def.match_group(&query_group(&format!("{BGP} ?review ex:score ?s . {range}"), "COUNT(*)")).is_none());
        assert!(def.match_group(&query_group(&format!("?review ex:date ?date . {range}"), "COUNT(*)")).is_none());
        let with_constant = RangeCountDefinition::parse(&format!(
            "{PREFIX} SELECT ?date ?product (COUNT(*) AS ?n) WHERE {{ {BGP} ?review ex:kind ex:Book . }} GROUP BY ?date ?product"
        )).unwrap();
        assert!(with_constant.match_group(&query_group(&format!(
            "{BGP} ?review ex:kind ex:Movie . {range}"
        ), "COUNT(*)")).is_none());
    }
}
