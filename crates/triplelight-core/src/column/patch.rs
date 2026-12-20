//! A delta changes individual pages. Rebuild those pages in the base column's
//! code space. Replacing a whole page, even with an empty page, makes deletions
//! exact without requiring an inverse for the caller's accumulator.
use super::encode::{MAX_LANES, MAX_PAGE_EDGES};
use super::pages::{self, page_number};
use super::{Changes, PredicateColumn, TermId};
use std::collections::HashMap;
use std::sync::Arc;

fn take_page<'a>(rows: &mut &'a [[TermId; 3]], id: u64) -> &'a [[TermId; 3]] {
    let end = rows.partition_point(|r| page_number(r[1]) == id);
    let (page, rest) = rows.split_at(end);
    *rows = rest;
    page
}

impl PredicateColumn {
    /// Apply disjoint PSO additions and deletions for this predicate. Both are
    /// sorted, and reference the same dictionary as the base. Additions may
    /// also reference new terms. Large deltas use the ordinary merged scan.
    pub fn patched(
        self: &Arc<Self>,
        mut adds: &[[TermId; 3]],
        mut dels: &[[TermId; 3]],
        check: &dyn Fn(),
    ) -> Option<Arc<Self>> {
        if adds.is_empty() && dels.is_empty() {
            return Some(self.clone());
        }
        if adds.len().saturating_add(dels.len()) > 4096 || self.patch.is_some() {
            return None;
        }
        let rows = self.rows.checked_sub(dels.len())?.checked_add(adds.len())?;
        let mut dirty: Vec<_> = adds.iter().chain(dels).map(|r| page_number(r[1])).collect();
        dirty.sort_unstable();
        dirty.dedup();
        if dirty.len() > 32 {
            return None;
        }

        // A term introduced at a new subject may already have a code on
        // another page. Only hash IDs present in the additions.
        let mut map: HashMap<_, _> = adds.iter().map(|r| (r[2], 0)).collect();
        let mut objects = self.objects().to_vec();
        if !map.is_empty() {
            for (i, &o) in objects.iter().enumerate().skip(1) {
                if i.is_multiple_of(4096) {
                    check();
                }
                if let Some(code) = map.get_mut(&o) {
                    *code = i as u32;
                }
            }
        }
        let views = self.views();
        let mut changed = Vec::with_capacity(dirty.len());
        let mut builder = pages::Builder::default();
        let mut work = 0;
        for id in dirty {
            check();
            let removed = take_page(&mut dels, id);
            let added = take_page(&mut adds, id);
            let mut edges = Vec::new();
            let mut r = 0;
            if let Ok(i) = views.binary_search_by_key(&id, |p| p.id) {
                for (s, c) in views[i].edges() {
                    if removed
                        .get(r)
                        .is_some_and(|row| (row[1], row[2]) == (s, objects[c as usize]))
                    {
                        r += 1;
                    } else {
                        edges.push((s, c));
                    }
                }
            }
            if r != removed.len() || edges.len() + added.len() > MAX_PAGE_EDGES {
                return None;
            }
            work += edges.len() + added.len();
            if work > 262_144 {
                return None;
            }
            for &[_, s, o] in added {
                let code = map.get_mut(&o)?;
                if *code == 0 {
                    if o.0 == 0 || objects.len() == MAX_LANES {
                        return None;
                    }
                    *code = objects.len() as u32;
                    objects.push(o);
                }
                edges.push((s, *code));
            }
            if !added.is_empty() {
                edges.sort_unstable_by_key(|&(s, c)| (s, objects[c as usize]));
                if edges.windows(2).any(|w| w[0] == w[1]) {
                    return None;
                }
            }
            for (s, c) in edges {
                builder.push(s, c);
            }
            changed.push(if builder.len() == 0 {
                pages::Page::empty(id)
            } else {
                builder.finish()
            });
        }
        if !adds.is_empty() || !dels.is_empty() {
            return None;
        }
        Some(Arc::new(Self {
            rows,
            layout: self.layout.clone(),
            patch: Some(Changes {
                objects: objects.into_boxed_slice(),
                pages: changed.into_boxed_slice(),
            }),
        }))
    }
}
