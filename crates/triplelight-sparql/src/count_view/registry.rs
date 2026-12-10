//! Explicit registration of declared count views. Persisted bytes are inert
//! unless the administrator registers the same definition when opening a store.
use super::{CountViewDefinition, CountViewMatch};
use super::range::{RangeCountDefinition, RangeCountMatch};
use crate::Query;
use std::collections::BTreeMap;

const MAX_DECLARATIONS: usize = 64;

#[derive(Clone, Debug, Default)]
pub struct CountViewRegistry {
    entries: BTreeMap<String, CountViewDefinition>,
    range_entries: BTreeMap<String, RangeCountDefinition>,
}

impl CountViewRegistry {
    pub fn register(&mut self, id: &str, query: &str) -> Result<(), String> {
        if id.is_empty()
            || id.len() > 64
            || !id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
        {
            return Err("view id must be 1–64 ASCII letters, digits, '-' or '_'".into());
        }
        if self.entries.contains_key(id) || self.range_entries.contains_key(id)
            || self.entries.len() + self.range_entries.len() >= MAX_DECLARATIONS {
            return Err("duplicate view id or registration limit reached".into());
        }
        let definition = CountViewDefinition::parse(query)?;
        let bytes = definition.definition_bytes();
        if self
            .entries
            .values()
            .any(|existing| existing.definition_bytes() == bytes)
        {
            return Err("equivalent count view already registered".into());
        }
        self.entries.insert(id.to_owned(), definition);
        Ok(())
    }

    pub fn get(&self, id: &str) -> Option<&CountViewDefinition> {
        self.entries.get(id)
    }

    pub fn iter(&self) -> impl Iterator<Item = (&str, &CountViewDefinition)> {
        self.entries.iter().map(|(id, def)| (id.as_str(), def))
    }

    /// Register a v2 `(R, X) -> bag COUNT` view. The first GROUP BY key is R.
    pub fn register_range(&mut self, id: &str, query: &str) -> Result<(), String> {
        if id.is_empty() || id.len() > 64
            || !id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
        {
            return Err("view id must be 1–64 ASCII letters, digits, '-' or '_'".into());
        }
        if self.entries.contains_key(id) || self.range_entries.contains_key(id)
            || self.entries.len() + self.range_entries.len() >= MAX_DECLARATIONS
        {
            return Err("duplicate view id or registration limit reached".into());
        }
        let definition = RangeCountDefinition::parse(query)?;
        if self.range_entries.values().any(|existing| existing.definition_bytes() == definition.definition_bytes()) {
            return Err("equivalent range count view already registered".into());
        }
        self.range_entries.insert(id.to_owned(), definition);
        Ok(())
    }

    pub fn get_range(&self, id: &str) -> Option<&RangeCountDefinition> {
        self.range_entries.get(id)
    }

    pub fn iter_range(&self) -> impl Iterator<Item = (&str, &RangeCountDefinition)> {
        self.range_entries.iter().map(|(id, def)| (id.as_str(), def))
    }

    pub fn match_range_group<'a>(&'a self, node: &'a crate::GraphPattern)
        -> Option<(&'a str, &'a RangeCountDefinition, RangeCountMatch<'a>)>
    {
        self.iter_range().find_map(|(id, def)| def.match_group(node).map(|matched| (id, def, matched)))
    }

    /// Algebra only. The caller must check the selected view's manifest and snapshot.
    /// If several key roles match COUNT(*), the first ID wins; all such views
    /// have the same total BGP witness count. DISTINCT pins the key role.
    pub fn match_algebra(
        &self,
        query: &Query,
    ) -> Option<(&str, &CountViewDefinition, CountViewMatch)> {
        self.iter()
            .find_map(|(id, def)| def.match_algebra(query).map(|matched| (id, def, matched)))
    }
}
