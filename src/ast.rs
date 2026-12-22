//! What the parser reads from the sources, before defaults and versions are resolved.

use crate::date::Date;
use crate::diag::Pos;

#[derive(Debug, Clone)]
pub struct PackDecl {
    pub pos: Pos,
    pub name: String,
    pub version: String,
    pub format: i64,
    pub jurisdictions: Vec<String>,
    pub author: String,
    pub licence: String,
    pub published: Date,
    pub dependencies: Vec<(String, String)>,
    pub changelog: Vec<(String, String)>,
}

#[derive(Debug, Clone)]
pub struct Holiday {
    pub pos: Pos,
    pub date: Date,
    pub label: Option<String>,
}

#[derive(Debug, Clone)]
pub struct CalendarDecl {
    pub pos: Pos,
    pub name: String,
    pub weekend: Vec<u8>,
    pub holidays: Vec<Holiday>,
    pub closures: Vec<(Date, Date, String)>,
    pub note: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Offset {
    pub amount: i64,
    pub unit: &'static str,
    pub convention: Option<&'static str>,
}

/// The kind of a clause: a block holds each kind once, and a version replaces a kind as a whole
/// (spec §8.1, §9).
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Kind {
    Profiles,
    On,
    Presumption,
    Period,
    WindowEnd,
    Roll,
    Calendar,
    Responsible,
    Remind,
    Criticality,
    Extendable,
    Requires,
    UnlessDone,
    When,
    Parent,
    Citation,
    Verification,
    Note,
}

impl Kind {
    /// The clause as a practitioner writes it, for messages.
    pub fn keyword(self) -> &'static str {
        match self {
            Kind::Profiles => "profiles",
            Kind::On => "on … from …",
            Kind::Presumption => "receipt presumed",
            Kind::Period => "due (or opens)",
            Kind::WindowEnd => "closes on (or open until closed)",
            Kind::Roll => "roll",
            Kind::Calendar => "calendar",
            Kind::Responsible => "responsible",
            Kind::Remind => "remind",
            Kind::Criticality => "criticality",
            Kind::Extendable => "extendable (or not extendable)",
            Kind::Requires => "only if",
            Kind::UnlessDone => "unless done",
            Kind::When => "when",
            Kind::Parent => "starts when … is completed",
            Kind::Citation => "citation",
            Kind::Verification => "verification",
            Kind::Note => "note",
        }
    }

    /// What to write when the clause is missing.
    pub fn hint(self) -> &'static str {
        match self {
            Kind::Profiles => "write `profiles <name>, …`, here or in the file's `defaults`",
            Kind::On => "write `on <trigger> from <anchor>`",
            Kind::Period => "write `due <n> <days|months|years> after` (or `opens …` for a window)",
            Kind::WindowEnd => "write `closes on <event>` or `open until closed`",
            Kind::Roll => "write `roll forward`, `roll backward` or `no roll`, here or in the file's `defaults`",
            Kind::Calendar => "write `calendar <name>`, here or in the file's `defaults`",
            Kind::Responsible => {
                "write `responsible attorney`, `responsible paralegal` or `responsible team member`, here or in the \
                 file's `defaults`"
            }
            Kind::Remind => "write `remind <n>, … days before` or `no reminders`, here or in the file's `defaults`",
            Kind::Criticality => "write `criticality fatal`, `criticality important` or `criticality routine`",
            Kind::Extendable => "write `extendable` or `not extendable`",
            Kind::Citation => "write `citation \"<the legal source>\"`",
            Kind::Verification => "write `verification \"<what remains to be checked>\"`",
            _ => "",
        }
    }

    /// The clauses a `defaults` block may give (spec §7, D-4).
    pub fn may_be_default(self) -> bool {
        matches!(self, Kind::Profiles | Kind::Calendar | Kind::Roll | Kind::Responsible | Kind::Remind)
    }
}

#[derive(Debug, Clone)]
pub enum Body {
    Profiles(Vec<String>),
    On {
        trigger: String,
        anchor: String,
    },
    Presumption {
        days: i64,
        counting: &'static str,
    },
    Period {
        window: bool,
        offset: Offset,
        alternatives: Vec<(String, Offset)>,
    },
    WindowEnd(Option<String>),
    Roll(&'static str),
    Calendar(String),
    Responsible(&'static str),
    Remind(Vec<i64>),
    Criticality(&'static str),
    Extendable(bool),
    Requires(Vec<(String, String, Pos)>),
    UnlessDone(String),
    When(String),
    Parent(String),
    Citation(String),
    Verification(String),
    Note(String),
    /// A clause of this kind that could not be read; its error is already reported, and it
    /// counts as stated so that it is not also reported as missing.
    Invalid(Kind),
}

#[derive(Debug, Clone)]
pub struct Clause {
    pub pos: Pos,
    pub body: Body,
}

impl Clause {
    pub fn kind(&self) -> Kind {
        match self.body {
            Body::Profiles(_) => Kind::Profiles,
            Body::On { .. } => Kind::On,
            Body::Presumption { .. } => Kind::Presumption,
            Body::Period { .. } => Kind::Period,
            Body::WindowEnd(_) => Kind::WindowEnd,
            Body::Roll(_) => Kind::Roll,
            Body::Calendar(_) => Kind::Calendar,
            Body::Responsible(_) => Kind::Responsible,
            Body::Remind(_) => Kind::Remind,
            Body::Criticality(_) => Kind::Criticality,
            Body::Extendable(_) => Kind::Extendable,
            Body::Requires(_) => Kind::Requires,
            Body::UnlessDone(_) => Kind::UnlessDone,
            Body::When(_) => Kind::When,
            Body::Parent(_) => Kind::Parent,
            Body::Citation(_) => Kind::Citation,
            Body::Verification(_) => Kind::Verification,
            Body::Note(_) => Kind::Note,
            Body::Invalid(kind) => kind,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Expected {
    Point { nominal: Date, due: Date },
    Window { opens: Date, closes: Option<Date> },
    Skipped,
}

#[derive(Debug, Clone)]
pub struct Example {
    pub pos: Pos,
    pub anchor: Date,
    pub attributes: Vec<(String, String)>,
    pub acts: Vec<String>,
    pub dates: Vec<(String, Date)>,
    pub expected: Expected,
    pub note: Option<String>,
}

#[derive(Debug, Clone)]
pub struct VersionDecl {
    pub pos: Pos,
    pub number: i64,
    pub effective: Date,
    pub clauses: Vec<Clause>,
    pub examples: Vec<Example>,
}

#[derive(Debug, Clone)]
pub struct RuleDecl {
    pub pos: Pos,
    pub id: String,
    pub title: Option<String>,
    pub clauses: Vec<Clause>,
    pub versions: Vec<VersionDecl>,
}

/// What one file declares. `defaults` applies to the rules of its own file only (spec §7).
#[derive(Debug, Clone, Default)]
pub struct FileDecl {
    pub pack: Option<PackDecl>,
    pub defaults: Vec<Clause>,
    pub calendars: Vec<CalendarDecl>,
    pub rules: Vec<RuleDecl>,
}
