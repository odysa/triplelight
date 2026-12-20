//! Sequence operators retain private link witnesses until projection.
//! Both execute against a single active snapshot and return no rows
//! to the evaluator until every speculative allocation has succeeded.
mod closed;
mod diagnostics;
mod open;

use super::physical::Scope;
