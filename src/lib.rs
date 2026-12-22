//! The Kalends rules language and its compiler, `krc` (spec: `spec/language.md`).

pub mod ast;
pub mod compile;
pub mod date;
pub mod diag;
pub mod fmt;
pub mod lex;
pub mod parse;
pub mod value;

pub use compile::{Options, Output, Source, compile};
