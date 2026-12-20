//! Eliminate a provably losing interval of dictionary IDs for ascending
//! literal top-k. The survivors still use the full SPARQL comparator.
use crate::model::{TermId, id_tag};
use crate::storage::Dictionary;
use crate::storage_failure;
use std::collections::BinaryHeap;
use std::ops::Range;
use triplelight_rdf::Term;

/// The canonical N-Triples bytes after the opening quote begin with a lowercase
/// ASCII letter on `[a, {)`. None of these lexical forms are numbers. Even the
/// special floating-point tokens accepted by `literal_num` start with I or N.
/// Punctuation, escaped prefixes, non-ASCII whitespace and other term kinds
/// stay outside the interval, so they cannot be silently discarded.
pub(crate) fn losing_interval(
    dict: &(impl Dictionary + ?Sized), n: usize, top: usize, id: impl Fn(usize) -> TermId,
    mut check: impl FnMut(),
) -> Option<Range<TermId>> {
    if !(1..=64).contains(&top) || !(128..=1 << 18).contains(&n) || top > n / 8 { return None }
    if id_tag::of(id(0)) != id_tag::LITERAL { return None }
    let bound = |text: &str| dict.literal_text_bound(text, false).unwrap_or_else(|e| storage_failure(e));
    let (lo, hi) = (bound("\"a")?, bound("\"{")?);
    let mut heap = BinaryHeap::with_capacity(top);
    let mut eligible = 0;
    for i in 0..n {
        if i.is_multiple_of(4096) { check() }
        let key = id(i);
        if !(lo..hi).contains(&key) { continue }
        eligible += 1;
        if heap.len() < top {
            heap.push(key);
        } else if key < *heap.peek()? {
            *heap.peek_mut()? = key;
        }
    }
    if eligible < n / 2 { return None }
    // ID order can differ from value order (escapes and prefix boundaries).
    // Resolve the provisional k witnesses and take their actual lexical maximum.
    let mut worst = String::new();
    for key in heap {
        let Term::Literal(literal) = dict.resolve(key).unwrap_or_else(|e| storage_failure(e)) else { return None };
        if literal.value() > worst.as_str() { worst = literal.destruct().0 }
    }
    // At the first differing byte, a spelling past this prefix must contain
    // a byte larger than a lowercase ASCII letter. Neither an escape ('\\')
    // nor the closing quote can occur there. Its value is therefore strictly
    // later than all k witnesses, regardless of datatype, language or ties.
    let mut next = String::from("\"");
    next.extend(worst.chars().take(8).take_while(char::is_ascii_lowercase));
    let last = next.pop()?;
    if !last.is_ascii_lowercase() { return None }
    next.push(char::from(last as u8 + 1));
    let start = bound(&next)?;
    (start < hi).then_some(start..hi)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::expr::order_cmp;
    use std::cell::Cell;
    use triplelight_rdf::vocab::xsd;
    use triplelight_rdf::{Literal, TermRef};

    const BASE: u64 = id_tag::LITERAL << 60;
    struct Ordered {
        terms: Vec<Term>,
        reads: Cell<usize>,
    }
    impl Dictionary for Ordered {
        fn lookup(&self, _: &Term) -> std::io::Result<Option<TermId>> { unreachable!() }
        fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> std::io::Result<()> { unreachable!() }
        fn resolve(&self, id: TermId) -> std::io::Result<Term> {
            self.reads.set(self.reads.get() + 1);
            Ok(self.terms[(id.0 - BASE) as usize].clone())
        }
        fn literal_text_bound(&self, text: &str, strict: bool) -> std::io::Result<Option<TermId>> {
            assert!(!strict);
            let at = self.terms.partition_point(|t| t.to_string().as_str() < text);
            Ok(Some(TermId(BASE + at as u64)))
        }
    }

    #[test]
    fn literal_prefix_preserves_numeric_precedence_escapes_and_ties() {
        let mut terms: Vec<Term> = (0..512).map(|i| {
            let first = char::from(b'a' + (i % 26) as u8);
            Literal::new_simple_literal(format!("{first}name{i:04}")).into()
        }).collect();
        for value in ["", "a", "a ", "a!", "a\n", "a\"", "a\\", "a\u{ffff}", "a😀", "😀", "\u{1}", "alpha"] {
            terms.push(Literal::new_simple_literal(value).into());
        }
        for value in ["NaN", "INF", "-INF", "nan", "inf", "infinity", "1E7", "\u{2003}9"] {
            terms.push(Literal::new_typed_literal(value, xsd::DOUBLE).into());
        }
        for lang in ["es", "it"] {
            terms.push(Literal::new_language_tagged_literal("a", lang).unwrap().into());
        }
        terms.push(Literal::new_typed_literal("a", xsd::INTEGER).into());
        terms.sort_by_cached_key(ToString::to_string);
        let dict = Ordered { terms, reads: Cell::new(0) };
        let n = dict.terms.len();
        let mut rows: Vec<_> = (0..n).map(|i| i * 101 % n).collect();
        rows.extend_from_within(..32);
        for shift in [0, 7, 31] {
            rows.rotate_left(shift);
            let mut full: Vec<_> = (0..rows.len()).collect();
            let compare = |&i: &usize, &j: &usize| {
                order_cmp(Some(&dict.terms[rows[i]]), Some(&dict.terms[rows[j]]))
            };
            full.sort_by(compare);
            for top in [1, 4, 16, 64] {
                let id = |i: usize| TermId(BASE + rows[i] as u64);
                dict.reads.set(0);
                let losing = losing_interval(&dict, rows.len(), top, id, || {}).unwrap();
                assert_eq!(dict.reads.get(), top);
                let mut kept: Vec<_> = (0..rows.len()).filter(|&i| !losing.contains(&id(i))).collect();
                assert!(kept.len() < n / 2);
                // A descending secondary key could promote a later copy at
                // the boundary. Every primary-key tie must still be present.
                for &i in &full {
                    if compare(&i, &full[top - 1]).is_gt() { break }
                    assert!(!losing.contains(&id(i)));
                }
                kept.sort_by(compare);
                assert_eq!(kept[..top], full[..top]);
            }
        }
    }

    #[test]
    fn late_escapes_can_make_the_first_spelling_a_losing_value() {
        // "\\uFFFF" precedes "a" in the dictionary but U+FFFF follows it
        // in lexical order. Later copies must retain their positions.
        for prefix in ["a", "abcde", "abcdefghijkl"] {
            let mut terms: Vec<Term> = ["\u{ffff}", "a", "ab", "é", "😀"].into_iter()
                .map(|suffix| Literal::new_simple_literal(format!("{prefix}{suffix}")).into()).collect();
            terms.extend((0..256).map(|i| Term::from(Literal::new_simple_literal(format!("winner{i}")))));
            terms.sort_by_cached_key(ToString::to_string);
            assert_eq!(terms[0], Term::from(Literal::new_simple_literal(format!("{prefix}\u{ffff}"))));
            let dict = Ordered { terms, reads: Cell::new(0) };
            let mut rows: Vec<_> = (0..dict.terms.len()).rev().collect();
            rows.extend_from_within(256..);
            for top in [1, 2, 5, 8] {
                let id = |i: usize| TermId(BASE + rows[i] as u64);
                let losing = losing_interval(&dict, rows.len(), top, id, || {}).unwrap();
                let mut reference: Vec<_> = (0..rows.len()).collect();
                reference.sort_by(|&a, &b| order_cmp(Some(&dict.terms[rows[a]]), Some(&dict.terms[rows[b]])));
                assert!(reference[..top].iter().all(|&i| !losing.contains(&id(i))));
            }
        }
    }

    #[test]
    fn accepted_numeric_tokens_do_not_start_with_lowercase_ascii() {
        for dt in [xsd::DOUBLE, xsd::FLOAT, xsd::DECIMAL, xsd::INTEGER] {
            for lexical in ["inf", "infinity", "nan", "nAn", "iNf", "z42", "e1", "x0"] {
                let term = Literal::new_typed_literal(lexical, dt).into();
                assert!(crate::expr::num(&term).is_none(), "{term}");
            }
        }
    }
}
