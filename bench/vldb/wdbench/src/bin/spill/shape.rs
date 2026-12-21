//! Sufficient structural exclusions for the current blocking join.
//! Fail closed on every extra scope. This is not a cost predictor.
use triplelight::sparql::{GraphPattern as Pattern, Query, parse_query};

fn exclusion(pattern: &Pattern) -> Result<(), &'static str> {
    match pattern {
        Pattern::Bgp { .. } | Pattern::Path { .. } | Pattern::Values { .. } => Ok(()),
        Pattern::Join { left, right }
        | Pattern::Union { left, right }
        | Pattern::Minus { left, right }
        | Pattern::LeftJoin {
            left,
            right,
            expression: None,
        } => {
            exclusion(left)?;
            exclusion(right)
        }
        Pattern::Project { .. } => Err("possible_projection"),
        Pattern::Filter { .. } | Pattern::Extend { .. } | Pattern::LeftJoin { .. } => {
            Err("uncertain_expression")
        }
        Pattern::OrderBy { .. }
        | Pattern::Distinct { .. }
        | Pattern::Reduced { .. }
        | Pattern::Slice { .. }
        | Pattern::Group { .. } => Err("uncertain_modifier"),
        Pattern::Graph { .. } | Pattern::Service { .. } => Err("uncertain_graph"),
    }
}

pub(super) fn classify(text: &str) -> &'static str {
    let parsed = match parse_query(text, None) {
        Ok(Query::Select {
            dataset: None,
            pattern,
            ..
        }) => pattern,
        Ok(Query::Select { .. }) => return "uncertain_dataset",
        Ok(_) => return "unsupported_form",
        Err(_) => return "parse_error",
    };
    // An outer projection receives a singleton all-unbound row. It
    // returns directly, before the projected-input join and its ledger.
    let core = match &parsed {
        Pattern::Project { inner, .. } => inner.as_ref(),
        other => other,
    };
    exclusion(core).err().unwrap_or("excluded_scope_safe")
}

/// Local selection inputs only. Resolve two unary POS prefixes in
/// syntactic order, before executing any measured query.
pub(super) fn counts(
    db: &impl triplelight::storage::Snapshot,
    text: &str,
) -> Result<[u64; 2], &'static str> {
    use triplelight::model::Perm;
    use triplelight::sparql::{NamedNodePattern, TermPattern};
    let Ok(Query::Select {
        dataset: None,
        pattern,
        ..
    }) = parse_query(text, None)
    else {
        return Err("expected select");
    };
    let core = match &pattern {
        Pattern::Project { inner, .. } => inner.as_ref(),
        other => other,
    };
    let Pattern::Bgp { patterns } = core else {
        return Err("expected a two-edge pattern");
    };
    if patterns.len() != 2 || patterns[0].subject != patterns[1].subject {
        return Err("expected two shared subjects");
    }
    let mut lengths = [0; 2];
    for (out, t) in lengths.iter_mut().zip(patterns) {
        let (TermPattern::Variable(_), NamedNodePattern::NamedNode(p), TermPattern::NamedNode(o)) =
            (&t.subject, &t.predicate, &t.object)
        else {
            return Err("expected one subject variable and two IRIs");
        };
        let key = |v: &triplelight::rdf::NamedNode| {
            db.lookup(&v.clone().into()).map_err(|_| "dictionary error")
        };
        if let (Some(p), Some(o)) = (key(p)?, key(o)?) {
            *out = db
                .count(Perm::Pos, &[p, o])
                .map_err(|_| "cardinality unavailable")?;
        }
    }
    Ok(lengths)
}

#[cfg(test)]
mod tests {
    use super::classify;

    #[test]
    fn only_one_outer_projection_is_exempt() {
        for q in [
            "SELECT * WHERE { ?x <urn:k> <urn:v> . ?x <urn:p> <urn:o> }",
            "SELECT ?x WHERE { ?x <urn:k>+ ?y OPTIONAL { ?x <urn:p> ?z } }",
            "SELECT * WHERE { VALUES ?x { 1 2 } }",
        ] {
            assert_eq!(classify(q), "excluded_scope_safe");
        }
        assert_eq!(
            classify("SELECT * WHERE { VALUES ?x { 1 } { SELECT * WHERE { ?x <urn:p> ?y } } }"),
            "possible_projection"
        );
        assert_eq!(
            classify("SELECT * WHERE { VALUES ?x { 1 } FILTER(?x=1) }"),
            "uncertain_expression"
        );
        assert_eq!(
            classify("SELECT * WHERE { ?s ?p ?o } LIMIT 1"),
            "uncertain_modifier"
        );
        assert_eq!(classify("ASK { ?s ?p ?o }"), "unsupported_form");
        assert_eq!(classify("not SPARQL"), "parse_error");
    }
}
