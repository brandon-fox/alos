//! Rust fast paths for ALOS, loaded from Python as the `alos_native` extension module.
//!
//! Each class here has a pure-Python twin in `alos/native/fallback.py` (or in the memory
//! modules). `alos/native/bridge.py` picks the Rust safety evaluator, journal writer and
//! BM25 indexer when the wheel is installed; the vault and graph callers import their
//! classes directly and fall back on their own.
//! Both sides must return the same results; `tests/` checks that differentially.
//!
//! | Module | Python class | Used by |
//! | --- | --- | --- |
//! | [`safety`] | `FastSafetyEvaluator` | `alos/core/evaluator.py` |
//! | [`journal`] | `FastAuditJournalWriter` | audit and decision JSONL logs |
//!
//! Doc comments on `#[pyclass]` and `#[pymethods]` items also become the Python
//! `__doc__` strings, so they are written for a Python caller.
//!
//! Spec: specs/004-rust-native-perf, specs/003-rust-core-architectural-refactor.
//! ADRs: 0012 (PyO3 and maturin), 0013 (Rust native core engine).

#![warn(missing_docs)]

pub mod journal;
pub mod safety;

use journal::FastAuditJournalWriter;
use pyo3::prelude::*;
use safety::FastSafetyEvaluator;

/// Registers every class with the `alos_native` Python module.
#[pymodule]
fn alos_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<FastSafetyEvaluator>()?;
    m.add_class::<FastAuditJournalWriter>()?;
    Ok(())
}
