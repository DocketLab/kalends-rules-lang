//! Diagnostics: every error and warning names a file, line and column (spec §11).

use std::fmt;
use std::rc::Rc;

/// A place in a source file. Line and column count from 1; line 0 means the file as a whole.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pos {
    pub file: Rc<str>,
    pub line: usize,
    pub col: usize,
}

impl Pos {
    pub fn new(file: &Rc<str>, line: usize, col: usize) -> Pos {
        Pos { file: Rc::clone(file), line, col }
    }

    /// The file as a whole, for an error no single line caused.
    pub fn file(file: &Rc<str>) -> Pos {
        Pos::new(file, 0, 0)
    }
}

impl fmt::Display for Pos {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.line == 0 { write!(f, "{}", self.file) } else { write!(f, "{}:{}:{}", self.file, self.line, self.col) }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Severity {
    Error,
    Warning,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Diagnostic {
    pub pos: Pos,
    pub severity: Severity,
    pub message: String,
}

impl Diagnostic {
    pub fn error(pos: &Pos, message: impl Into<String>) -> Diagnostic {
        Diagnostic { pos: pos.clone(), severity: Severity::Error, message: message.into() }
    }
}

impl fmt::Display for Diagnostic {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let label = match self.severity {
            Severity::Error => "error",
            Severity::Warning => "warning",
        };
        write!(f, "{}: {}: {}", self.pos, label, self.message)
    }
}

/// Collects every diagnostic of a compile, so that all of them are reported, not only the first.
#[derive(Debug, Default)]
pub struct Diags {
    pub list: Vec<Diagnostic>,
}

impl Diags {
    pub fn error(&mut self, pos: &Pos, message: impl Into<String>) {
        self.list.push(Diagnostic::error(pos, message));
    }

    pub fn warning(&mut self, pos: &Pos, message: impl Into<String>) {
        self.list.push(Diagnostic { pos: pos.clone(), severity: Severity::Warning, message: message.into() });
    }

    pub fn push(&mut self, diagnostic: Diagnostic) {
        self.list.push(diagnostic);
    }

    pub fn has_errors(&self) -> bool {
        self.list.iter().any(|d| d.severity == Severity::Error)
    }
}
