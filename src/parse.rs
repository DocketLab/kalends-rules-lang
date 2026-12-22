//! The parser: from the tree of lines to declarations (spec §5 to §10.3). Each line is read on its
//! own; an error stops that line and its block, never the rest of the file.

use std::collections::BTreeMap;
use std::rc::Rc;

use crate::ast::*;
use crate::date::{Date, looks_like_date};
use crate::diag::{Diagnostic, Diags, Pos};
use crate::lex::{Node, Tok, TokKind};

type R<T> = Result<T, Diagnostic>;

// --- names (spec §4) -----------------------------------------------------------------------------

pub fn is_fact(s: &str) -> bool {
    let mut chars = s.chars();
    chars.next().is_some_and(|c| c.is_ascii_lowercase())
        && chars.all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_')
}

pub fn is_rule_id(s: &str) -> bool {
    !s.is_empty()
        && s.split('.').all(|seg| {
            !seg.is_empty() && seg.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_' || c == '-')
        })
}

pub fn is_name(s: &str) -> bool {
    let mut chars = s.chars();
    chars.next().is_some_and(|c| c.is_ascii_alphanumeric())
        && chars.all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '-' | '.'))
}

// --- a cursor over the tokens of a line ----------------------------------------------------------

struct Cur {
    file: Rc<str>,
    toks: Vec<(Tok, usize)>,
    i: usize,
    start: Pos,
}

impl Cur {
    fn new(node: &Node) -> Cur {
        let toks = node.toks.iter().map(|t| (t.clone(), node.pos.line)).collect();
        Cur { file: Rc::clone(&node.pos.file), toks, i: 0, start: node.pos.clone() }
    }

    fn pos(&self) -> Pos {
        match self.toks.get(self.i).or(self.toks.last()) {
            Some((tok, line)) => Pos::new(&self.file, *line, tok.col),
            None => self.start.clone(),
        }
    }

    fn found(&self) -> String {
        match self.toks.get(self.i) {
            Some((tok, _)) => tok.describe(),
            None => "the end of the line".into(),
        }
    }

    fn fail<T>(&self, message: impl Into<String>) -> R<T> {
        Err(Diagnostic::error(&self.pos(), message))
    }

    fn peek_word(&self) -> Option<&str> {
        match self.toks.get(self.i).map(|(t, _)| &t.kind) {
            Some(TokKind::Word(w)) => Some(w),
            _ => None,
        }
    }

    fn word(&mut self, what: &str) -> R<String> {
        match self.peek_word() {
            Some(w) => {
                let w = w.to_string();
                self.i += 1;
                Ok(w)
            }
            None => self.fail(format!("expected {what}, found {}", self.found())),
        }
    }

    fn eat(&mut self, keyword: &str) -> bool {
        if self.peek_word() == Some(keyword) {
            self.i += 1;
            true
        } else {
            false
        }
    }

    fn keyword(&mut self, keyword: &str) -> R<()> {
        if self.eat(keyword) { Ok(()) } else { self.fail(format!("expected `{keyword}`, found {}", self.found())) }
    }

    fn one_of(&mut self, options: &[(&str, &'static str)], what: &str) -> R<&'static str> {
        if let Some(w) = self.peek_word()
            && let Some((_, value)) = options.iter().find(|(word, _)| *word == w)
        {
            self.i += 1;
            return Ok(value);
        }
        let list: Vec<String> = options.iter().map(|(w, _)| format!("`{w}`")).collect();
        self.fail(format!("expected {what}: {}; found {}", list.join(", "), self.found()))
    }

    fn eat_comma(&mut self) -> bool {
        if matches!(self.toks.get(self.i).map(|(t, _)| &t.kind), Some(TokKind::Comma)) {
            self.i += 1;
            true
        } else {
            false
        }
    }

    fn at_arrow(&self) -> bool {
        matches!(self.toks.get(self.i).map(|(t, _)| &t.kind), Some(TokKind::Arrow))
    }

    fn string(&mut self, what: &str) -> R<String> {
        match self.toks.get(self.i).map(|(t, _)| &t.kind) {
            Some(TokKind::Str(s)) => {
                if s.trim().is_empty() {
                    return self.fail(format!("{what} must not be empty"));
                }
                let s = s.clone();
                self.i += 1;
                Ok(s)
            }
            _ => self.fail(format!("expected {what} in double quotes, found {}", self.found())),
        }
    }

    fn at_string(&self) -> bool {
        matches!(self.toks.get(self.i).map(|(t, _)| &t.kind), Some(TokKind::Str(_)))
    }

    fn number(&mut self, what: &str) -> R<i64> {
        let pos = self.pos();
        let w = self.word(what)?;
        if !w.chars().all(|c| c.is_ascii_digit()) {
            let hint = if w.starts_with('-') { " (write `before` instead of a minus sign)" } else { "" };
            return Err(Diagnostic::error(&pos, format!("expected {what}, a whole number, found `{w}`{hint}")));
        }
        w.parse().map_err(|_| Diagnostic::error(&pos, format!("`{w}` is too large a number")))
    }

    fn date(&mut self, what: &str) -> R<Date> {
        let pos = self.pos();
        let w = self.word(what)?;
        match Date::parse(&w) {
            Some(d) => Ok(d),
            None if looks_like_date(&w) => Err(Diagnostic::error(&pos, format!("{w} is not a day of the calendar"))),
            None => Err(Diagnostic::error(&pos, format!("expected {what} written YYYY-MM-DD, found `{w}`"))),
        }
    }

    fn checked(&mut self, what: &str, rule: &str, ok: fn(&str) -> bool) -> R<String> {
        let pos = self.pos();
        let w = self.word(what)?;
        if ok(&w) { Ok(w) } else { Err(Diagnostic::error(&pos, format!("`{w}` is not a valid {what}: {rule}"))) }
    }

    fn fact(&mut self, what: &str) -> R<String> {
        self.checked(what, "use lower-case letters, digits and `_`, starting with a letter", is_fact)
    }

    fn rule_id(&mut self) -> R<String> {
        self.checked("rule id", "use segments of lower-case letters, digits, `_` and `-`, joined by `.`", is_rule_id)
    }

    fn name(&mut self, what: &str) -> R<String> {
        self.checked(what, "use letters, digits, `_`, `-` and `.`, starting with a letter or a digit", is_name)
    }

    /// A value an attribute is compared with: a fact name or a quoted text (spec §8.10).
    fn value(&mut self) -> R<String> {
        if self.at_string() { self.string("a value") } else { self.fact("value") }
    }

    fn list<T>(&mut self, mut item: impl FnMut(&mut Cur) -> R<T>) -> R<Vec<T>> {
        let mut out = vec![item(self)?];
        while self.eat_comma() {
            out.push(item(self)?);
        }
        Ok(out)
    }

    fn end(&self) -> R<()> {
        if self.i < self.toks.len() {
            return self.fail(format!("unexpected {} after the end of the clause", self.found()));
        }
        Ok(())
    }
}

fn no_children(node: &Node) -> R<()> {
    match node.children.first() {
        Some(child) => Err(Diagnostic::error(&child.pos, "nothing may be indented under this line")),
        None => Ok(()),
    }
}

/// A text clause: one string, then optionally more strings on deeper lines, joined by a space
/// (spec §4).
fn text(node: &Node, cur: &mut Cur, what: &str) -> R<String> {
    let mut out = cur.string(what)?;
    cur.end()?;
    for child in &node.children {
        no_children(child)?;
        let mut c = Cur::new(child);
        if !c.at_string() {
            return c.fail("under a text, only more quoted text may follow, to continue it");
        }
        out.push(' ');
        out.push_str(&c.string("more text")?);
        c.end()?;
    }
    Ok(out)
}

// --- rule clauses (spec §8) ----------------------------------------------------------------------

const UNITS: &[(&str, &str)] = &[
    ("day", "days"),
    ("days", "days"),
    ("month", "months"),
    ("months", "months"),
    ("year", "years"),
    ("years", "years"),
];

const CONVENTION_MISSING: &str = "a period in months or years needs an end-of-month convention: add `, clamp`, \
    `, overflow` or `, end of month`. They can give different dates (31 January + 1 month is the end of February \
    with `clamp` or `end of month`, early March with `overflow`), so none is assumed";

/// `<n> <unit> after|before [<anchor>] [, <convention>]` (spec §8.3, §8.5).
fn read_offset(cur: &mut Cur, with_anchor: bool) -> R<(Offset, Option<String>)> {
    let n = cur.number("the length of the period")?;
    let unit = cur.one_of(UNITS, "a unit")?;
    let sign = cur.one_of(&[("after", "+"), ("before", "-")], "a direction")?;
    let anchor = if with_anchor { Some(cur.fact("date the alternative counts from")?) } else { None };
    let convention = if cur.eat_comma() {
        let pos = cur.pos();
        let c = if cur.eat("end") {
            cur.keyword("of")?;
            cur.keyword("month")?;
            "end_of_month"
        } else {
            cur.one_of(
                &[("clamp", "clamp"), ("overflow", "overflow"), ("end of month", "")],
                "an end-of-month convention",
            )?
        };
        if unit == "days" {
            return Err(Diagnostic::error(
                &pos,
                "a period in days takes no end-of-month convention: remove it, since it would read as a choice \
                 nobody made",
            ));
        }
        Some(c)
    } else {
        None
    };
    cur.end()?;
    if unit != "days" && convention.is_none() {
        return cur.fail(CONVENTION_MISSING);
    }
    let amount = if sign == "-" { -n } else { n };
    Ok((Offset { amount, unit, convention }, anchor))
}

fn period(node: &Node, cur: &mut Cur, window: bool) -> R<Body> {
    let (offset, _) = read_offset(cur, false)?;
    let mut alternatives = Vec::new();
    let mut later = false;
    for child in &node.children {
        no_children(child)?;
        let mut c = Cur::new(child);
        if later {
            return c.fail("`whichever is later` ends the list of alternatives; nothing may follow it");
        }
        if c.eat("or") {
            let (o, anchor) = read_offset(&mut c, true)?;
            alternatives.push((anchor.unwrap_or_default(), o));
        } else if c.eat("whichever") {
            c.keyword("is")?;
            c.keyword("later")?;
            c.end()?;
            if alternatives.is_empty() {
                return c.fail("`whichever is later` needs at least one `or …` line before it");
            }
            later = true;
        } else {
            return c.fail(format!(
                "under a period, only `or <n> <unit> after <date>` lines and `whichever is later` may follow; found {}",
                c.found()
            ));
        }
    }
    if !alternatives.is_empty() && !later {
        return Err(Diagnostic::error(
            &node.pos,
            "alternatives must end with the line `whichever is later`, so that the rule reads as the law states it",
        ));
    }
    Ok(Body::Period { window, offset, alternatives })
}

const RULE_CLAUSES: &str = "`profiles`, `on`, `receipt presumed`, `due`, `opens`, `closes on`, `open until closed`, \
    `roll`, `no roll`, `calendar`, `responsible`, `remind`, `no reminders`, `criticality`, `extendable`, \
    `not extendable`, `only if`, `unless done`, `when`, `starts when`, `citation`, `verification`, `note`";

fn clause(node: &Node) -> R<Clause> {
    let mut cur = Cur::new(node);
    let pos = node.pos.clone();
    let first = cur.word("a clause")?;
    let takes_children = matches!(first.as_str(), "due" | "opens" | "citation" | "verification" | "note");
    if !takes_children {
        no_children(node)?;
    }
    let body = match first.as_str() {
        "profiles" => Body::Profiles(cur.list(|c| c.name("profile"))?),
        "on" => {
            let trigger = cur.fact("trigger")?;
            cur.keyword("from")?;
            Body::On { trigger, anchor: cur.fact("anchor")? }
        }
        "receipt" => {
            cur.keyword("presumed")?;
            let at = cur.pos();
            let days = cur.number("the number of days")?;
            if days < 1 {
                return Err(Diagnostic::error(&at, "a presumption is at least one day; without one, leave it out"));
            }
            let counting = cur.one_of(&[("calendar", "calendar"), ("working", "working")], "how the days count")?;
            cur.one_of(&[("day", ""), ("days", "")], "`days`")?;
            cur.keyword("later")?;
            Body::Presumption { days, counting }
        }
        "due" => period(node, &mut cur, false)?,
        "opens" => period(node, &mut cur, true)?,
        "closes" => {
            cur.keyword("on")?;
            Body::WindowEnd(Some(cur.fact("event")?))
        }
        "open" => {
            cur.keyword("until")?;
            cur.keyword("closed")?;
            Body::WindowEnd(None)
        }
        "roll" => Body::Roll(cur.one_of(&[("forward", "forward"), ("backward", "backward")], "a direction")?),
        "no" => match cur.one_of(&[("roll", "roll"), ("reminders", "reminders")], "what there is none of")? {
            "roll" => Body::Roll("none"),
            _ => Body::Remind(Vec::new()),
        },
        "calendar" => Body::Calendar(cur.name("calendar name")?),
        "responsible" => Body::Responsible(if cur.eat("team") {
            cur.keyword("member")?;
            "team_member"
        } else {
            cur.one_of(
                &[("attorney", "responsible_attorney"), ("paralegal", "responsible_paralegal"), ("team member", "")],
                "who is responsible",
            )?
        }),
        "remind" => {
            let days = cur.list(|c| c.number("a number of days"))?;
            cur.one_of(&[("day", ""), ("days", "")], "`days`")?;
            cur.keyword("before")?;
            Body::Remind(days)
        }
        "criticality" => Body::Criticality(
            cur.one_of(&[("fatal", "fatal"), ("important", "important"), ("routine", "routine")], "a criticality")?,
        ),
        "extendable" => Body::Extendable(true),
        "not" => {
            cur.keyword("extendable")?;
            Body::Extendable(false)
        }
        "only" => {
            cur.keyword("if")?;
            let mut pairs = Vec::new();
            loop {
                let at = cur.pos();
                let attribute = cur.fact("attribute")?;
                cur.keyword("is")?;
                pairs.push((attribute, cur.value()?, at));
                if !cur.eat("and") {
                    break;
                }
            }
            Body::Requires(pairs)
        }
        "unless" => {
            cur.keyword("done")?;
            Body::UnlessDone(cur.fact("act")?)
        }
        "when" => {
            let (expression, col) = node.tail.clone().unwrap_or_default();
            if expression.is_empty() {
                return Err(Diagnostic::error(&pos, "`when` needs an expression after it"));
            }
            let length = expression.chars().count();
            if length > 500 {
                return Err(Diagnostic::error(
                    &Pos::new(&pos.file, pos.line, col),
                    format!("a `when` expression is at most 500 characters; this one has {length}"),
                ));
            }
            return Ok(Clause { pos, body: Body::When(expression) });
        }
        "starts" => {
            cur.keyword("when")?;
            let parent = cur.rule_id()?;
            cur.keyword("is")?;
            cur.keyword("completed")?;
            Body::Parent(parent)
        }
        "citation" => Body::Citation(text(node, &mut cur, "the citation")?),
        "verification" => Body::Verification(text(node, &mut cur, "the verification note")?),
        "note" => Body::Note(text(node, &mut cur, "the note")?),
        other => {
            return Err(Diagnostic::error(&pos, format!("unknown clause `{other}`; a rule takes {RULE_CLAUSES}")));
        }
    };
    cur.end()?;
    Ok(Clause { pos, body })
}

/// Adds a clause to a block, refusing a kind stated twice; `only if` lines add up (spec §8.1, §8.10).
fn add_clause(clauses: &mut Vec<Clause>, clause: Clause, diags: &mut Diags) {
    if let Some(existing) = clauses.iter_mut().find(|c| c.kind() == clause.kind()) {
        if let (Body::Requires(mine), Body::Requires(more)) = (&mut existing.body, clause.body.clone()) {
            mine.extend(more);
            return;
        }
        diags.error(
            &clause.pos,
            format!(
                "`{}` is already stated in this block, at line {}; state it once",
                clause.kind().keyword(),
                existing.pos.line
            ),
        );
        return;
    }
    clauses.push(clause);
}

/// The kind a clause's first word announces, to stand in for a clause that could not be read.
fn kind_of(word: &str) -> Option<Kind> {
    Some(match word {
        "profiles" => Kind::Profiles,
        "on" => Kind::On,
        "receipt" => Kind::Presumption,
        "due" | "opens" => Kind::Period,
        "closes" | "open" => Kind::WindowEnd,
        "roll" => Kind::Roll,
        "calendar" => Kind::Calendar,
        "responsible" => Kind::Responsible,
        "remind" => Kind::Remind,
        "criticality" => Kind::Criticality,
        "extendable" | "not" => Kind::Extendable,
        "only" => Kind::Requires,
        "unless" => Kind::UnlessDone,
        "when" => Kind::When,
        "starts" => Kind::Parent,
        "citation" => Kind::Citation,
        "verification" => Kind::Verification,
        "note" => Kind::Note,
        _ => return None,
    })
}

/// Reads a clause into a block; one that cannot be read is reported once and stands as stated.
fn add_or_report(clauses: &mut Vec<Clause>, node: &Node, diags: &mut Diags) {
    match clause(node) {
        Ok(c) => add_clause(clauses, c, diags),
        Err(d) => {
            diags.push(d);
            if let Some(kind) = node.first_word().and_then(kind_of)
                && !clauses.iter().any(|c| c.kind() == kind)
            {
                clauses.push(Clause { pos: node.pos.clone(), body: Body::Invalid(kind) });
            }
        }
    }
}

// --- examples (spec §10.3) -----------------------------------------------------------------------

fn example(node: &Node) -> R<Example> {
    let mut cur = Cur::new(node);
    let mut note = None;
    for child in &node.children {
        if child.first_word() == Some("note") {
            let mut c = Cur::new(child);
            c.keyword("note")?;
            if note.is_some() {
                return c.fail("an example takes one `note`");
            }
            note = Some(text(child, &mut c, "the note")?);
        } else {
            no_children(child)?;
            cur.toks.extend(child.toks.iter().map(|t| (t.clone(), child.pos.line)));
        }
    }
    let anchor = cur.date("the anchor date")?;
    let (mut attributes, mut acts, mut dates) = (Vec::new(), Vec::new(), Vec::new());
    if cur.eat("given") {
        loop {
            if cur.eat("done") {
                acts.push(cur.fact("act")?);
            } else if cur.eat("date") {
                let name = cur.fact("date name")?;
                dates.push((name, cur.date("the date")?));
            } else {
                let attribute = cur.fact("attribute, or `done <act>`, or `date <name> <date>`")?;
                cur.keyword("is")?;
                attributes.push((attribute, cur.value()?));
            }
            if !cur.eat_comma() {
                break;
            }
        }
    }
    if !cur.at_arrow() {
        return cur.fail(format!("expected `->` before the expected result, found {}", cur.found()));
    }
    cur.i += 1;
    let expected = match cur.word("the expected result: `nominal …, due …`, `opens …` or `skipped`")?.as_str() {
        "skipped" => Expected::Skipped,
        "nominal" => {
            let nominal = cur.date("the nominal date")?;
            if !cur.eat_comma() {
                return cur.fail("expected `, due <date>` after the nominal date");
            }
            cur.keyword("due")?;
            Expected::Point { nominal, due: cur.date("the due date")? }
        }
        "opens" => {
            let opens = cur.date("the opening date")?;
            let closes = if cur.eat_comma() {
                cur.keyword("closes")?;
                Some(cur.date("the closing date")?)
            } else {
                None
            };
            Expected::Window { opens, closes }
        }
        other => {
            cur.i -= 1;
            return cur
                .fail(format!("expected `nominal <date>, due <date>`, `opens <date>` or `skipped`, found `{other}`"));
        }
    };
    cur.end()?;
    for (what, names) in [
        ("attribute", attributes.iter().map(|(n, _)| n).collect::<Vec<_>>()),
        ("act", acts.iter().collect()),
        ("date", dates.iter().map(|(n, _)| n).collect()),
    ] {
        let mut seen = BTreeMap::new();
        for n in names {
            if seen.insert(n, ()).is_some() {
                return Err(Diagnostic::error(&node.pos, format!("this example names the {what} `{n}` twice")));
            }
        }
    }
    Ok(Example { pos: node.pos.clone(), anchor, attributes, acts, dates, expected, note })
}

// --- blocks ---------------------------------------------------------------------------------------

fn version(node: &Node, diags: &mut Diags) -> R<VersionDecl> {
    let mut cur = Cur::new(node);
    cur.keyword("version")?;
    let at = cur.pos();
    let number = cur.number("the version number")?;
    if number < 1 {
        return Err(Diagnostic::error(&at, "versions are numbered from 1"));
    }
    cur.keyword("effective")?;
    let effective = cur.date("the effective date")?;
    cur.end()?;
    let mut clauses = Vec::new();
    let mut examples: Option<Vec<Example>> = None;
    for child in &node.children {
        if child.first_word() == Some("examples") {
            if examples.is_some() {
                diags.error(&child.pos, "a version has one `examples` block");
                continue;
            }
            if child.toks.len() > 1 {
                diags.push(Diagnostic::error(&child.pos, "`examples` stands alone; list the examples under it"));
                continue;
            }
            let mut list = Vec::new();
            for line in &child.children {
                match example(line) {
                    Ok(e) => list.push(e),
                    Err(d) => diags.push(d),
                }
            }
            examples = Some(list);
        } else if child.first_word() == Some("version") {
            diags.error(&child.pos, "a version cannot hold another version; indent it at the level of the first");
        } else {
            add_or_report(&mut clauses, child, diags);
        }
    }
    Ok(VersionDecl { pos: node.pos.clone(), number, effective, clauses, examples: examples.unwrap_or_default() })
}

fn rule(node: &Node, diags: &mut Diags) -> R<RuleDecl> {
    let mut cur = Cur::new(node);
    cur.keyword("rule")?;
    let id = cur.rule_id()?;
    let title = if cur.at_string() { Some(cur.string("the title")?) } else { None };
    cur.end()?;
    let mut clauses = Vec::new();
    let mut versions = Vec::new();
    for child in &node.children {
        if child.first_word() == Some("version") {
            match version(child, diags) {
                Ok(v) => versions.push(v),
                Err(d) => diags.push(d),
            }
        } else if child.first_word() == Some("examples") {
            diags.error(&child.pos, "examples belong to a version: indent them under `version <n> effective <date>`");
        } else {
            if !versions.is_empty() {
                diags.error(
                    &child.pos,
                    "a rule's own clauses come before its versions; to change a clause in a version, indent it \
                     under that version",
                );
                continue;
            }
            add_or_report(&mut clauses, child, diags);
        }
    }
    if versions.is_empty() {
        diags.error(&node.pos, format!("rule {id} has no version: add `version 1 effective <date>` under it"));
    }
    Ok(RuleDecl { pos: node.pos.clone(), id, title, clauses, versions })
}

fn defaults(node: &Node, diags: &mut Diags) -> Vec<Clause> {
    if node.toks.len() > 1 {
        diags.error(&node.pos, "`defaults` stands alone; list the clauses under it");
    }
    let mut clauses = Vec::new();
    for child in &node.children {
        match clause(child) {
            Ok(c) if !c.kind().may_be_default() => diags.error(
                &c.pos,
                format!(
                    "`{}` cannot be a default: it is a legal choice and is written on each rule. Only `profiles`, \
                     `calendar`, `roll`, `responsible` and `remind` may be shared",
                    c.kind().keyword()
                ),
            ),
            Ok(c) => add_clause(&mut clauses, c, diags),
            Err(d) => diags.push(d),
        }
    }
    clauses
}

const WEEKDAYS: &[(&str, &str)] = &[
    ("monday", "0"),
    ("tuesday", "1"),
    ("wednesday", "2"),
    ("thursday", "3"),
    ("friday", "4"),
    ("saturday", "5"),
    ("sunday", "6"),
];

fn calendar(node: &Node, diags: &mut Diags) -> R<CalendarDecl> {
    let mut cur = Cur::new(node);
    cur.keyword("calendar")?;
    let name = cur.name("calendar name")?;
    cur.end()?;
    let mut weekend = None;
    let mut holidays: Option<Vec<Holiday>> = None;
    let mut closures = None;
    let mut note = None;
    for child in &node.children {
        let mut c = Cur::new(child);
        let result: R<()> = (|| {
            let first = c.word("a calendar clause")?;
            let already = |set: bool| -> R<()> {
                if set { Err(Diagnostic::error(&child.pos, format!("`{first}` is already stated"))) } else { Ok(()) }
            };
            match first.as_str() {
                "weekend" => {
                    already(weekend.is_some())?;
                    no_children(child)?;
                    let days: Vec<u8> =
                        c.list(|c| c.one_of(WEEKDAYS, "a day of the week").map(|d| d.parse().unwrap_or_default()))?;
                    let mut sorted = days.clone();
                    sorted.sort_unstable();
                    sorted.dedup();
                    if sorted.len() != days.len() {
                        return Err(Diagnostic::error(&child.pos, "a day of the week is listed twice"));
                    }
                    weekend = Some(days);
                }
                "no" => {
                    no_children(child)?;
                    match c.one_of(
                        &[("weekend", "weekend"), ("holidays", "holidays"), ("closures", "closures")],
                        "what there is none of",
                    )? {
                        "weekend" => {
                            already(weekend.is_some())?;
                            weekend = Some(Vec::new());
                        }
                        "holidays" => {
                            already(holidays.is_some())?;
                            holidays = Some(Vec::new());
                        }
                        _ => {
                            already(closures.is_some())?;
                            closures = Some(Vec::new());
                        }
                    }
                }
                "holidays" => {
                    already(holidays.is_some())?;
                    let mut list = Vec::new();
                    for line in &child.children {
                        match holiday_line(line) {
                            Ok(mut h) => list.append(&mut h),
                            Err(d) => diags.push(d),
                        }
                    }
                    if list.is_empty() && child.children.is_empty() {
                        return Err(Diagnostic::error(
                            &child.pos,
                            "list the holidays under `holidays`, or write `no holidays`",
                        ));
                    }
                    holidays = Some(list);
                }
                "closures" => {
                    already(closures.is_some())?;
                    let mut list = Vec::new();
                    for line in &child.children {
                        match closure_line(line) {
                            Ok(k) => list.push(k),
                            Err(d) => diags.push(d),
                        }
                    }
                    if child.children.is_empty() {
                        return Err(Diagnostic::error(
                            &child.pos,
                            "list the closures under `closures`, or write `no closures`",
                        ));
                    }
                    closures = Some(list);
                }
                "note" => {
                    already(note.is_some())?;
                    note = Some(text(child, &mut c, "the note")?);
                }
                other => {
                    return Err(Diagnostic::error(
                        &child.pos,
                        format!(
                            "unknown calendar clause `{other}`; a calendar takes `weekend`, `holidays`, `closures` \
                             (or `no weekend`, `no holidays`, `no closures`) and `note`"
                        ),
                    ));
                }
            }
            c.end()
        })();
        if let Err(d) = result {
            diags.push(d);
        }
    }
    let missing = |what: &str, value: bool| {
        (!value).then(|| format!("calendar {name} does not state its {what}: write `{what} …` or `no {what}`"))
    };
    for message in [
        missing("weekend", weekend.is_some()),
        missing("holidays", holidays.is_some()),
        missing("closures", closures.is_some()),
    ]
    .into_iter()
    .flatten()
    {
        diags.error(&node.pos, message);
    }
    let holidays = holidays.unwrap_or_default();
    let mut seen: BTreeMap<Date, usize> = BTreeMap::new();
    for h in &holidays {
        if let Some(line) = seen.insert(h.date, h.pos.line) {
            diags.error(&h.pos, format!("{} is already a holiday, at line {line}", h.date));
        }
    }
    Ok(CalendarDecl {
        pos: node.pos.clone(),
        name,
        weekend: weekend.unwrap_or_default(),
        holidays,
        closures: closures.unwrap_or_default(),
        note,
    })
}

fn holiday_line(node: &Node) -> R<Vec<Holiday>> {
    no_children(node)?;
    let mut cur = Cur::new(node);
    let first = cur.date("a holiday date")?;
    let last = if cur.eat("to") { cur.date("the last day of the range")? } else { first };
    let label = if cur.at_string() { Some(cur.string("the label")?) } else { None };
    cur.end()?;
    if last < first {
        return Err(Diagnostic::error(&node.pos, format!("the range ends ({last}) before it starts ({first})")));
    }
    let mut out = Vec::new();
    let mut day = Some(first);
    while let Some(d) = day.filter(|d| *d <= last) {
        if out.len() == 366 {
            return Err(Diagnostic::error(&node.pos, "a holiday range is at most 366 days; check the years"));
        }
        out.push(Holiday { pos: node.pos.clone(), date: d, label: label.clone() });
        day = d.next();
    }
    Ok(out)
}

fn closure_line(node: &Node) -> R<(Date, Date, String)> {
    no_children(node)?;
    let mut cur = Cur::new(node);
    let first = cur.date("the first day of the closure")?;
    cur.keyword("to")?;
    let last = cur.date("the last day of the closure")?;
    let reason = cur.string("the reason for the closure")?;
    cur.end()?;
    if last < first {
        return Err(Diagnostic::error(&node.pos, format!("the closure ends ({last}) before it starts ({first})")));
    }
    Ok((first, last, reason))
}

fn pack(node: &Node, diags: &mut Diags) -> R<PackDecl> {
    let mut cur = Cur::new(node);
    cur.keyword("pack")?;
    let name = cur.name("pack name")?;
    cur.end()?;
    let mut version = None;
    let mut format = None;
    let mut jurisdictions = None;
    let mut author = None;
    let mut licence = None;
    let mut published = None;
    let mut dependencies = Vec::new();
    let mut changelog: Option<Vec<(String, String)>> = None;
    for child in &node.children {
        let mut c = Cur::new(child);
        let result: R<()> = (|| {
            let first = c.word("a pack clause")?;
            if first != "changelog" {
                no_children(child)?;
            }
            fn once<T>(slot: &mut Option<T>, value: T, node: &Node, what: &str) -> R<()> {
                if slot.is_some() {
                    return Err(Diagnostic::error(&node.pos, format!("`{what}` is already stated")));
                }
                *slot = Some(value);
                Ok(())
            }
            match first.as_str() {
                "version" => once(&mut version, c.name("pack version")?, child, "version")?,
                "format" => once(&mut format, c.number("the format version")?, child, "format")?,
                "jurisdictions" => {
                    once(&mut jurisdictions, c.list(|c| c.name("jurisdiction"))?, child, "jurisdictions")?
                }
                "author" => once(&mut author, c.string("the author")?, child, "author")?,
                "licence" => once(&mut licence, c.name("licence")?, child, "licence")?,
                "published" => once(&mut published, c.date("the publication date")?, child, "published")?,
                "depends" => {
                    c.keyword("on")?;
                    let pack = c.name("pack name")?;
                    dependencies.push((pack, c.name("pack version")?));
                }
                "changelog" => {
                    let mut list = Vec::new();
                    for line in &child.children {
                        no_children(line)?;
                        let mut l = Cur::new(line);
                        let v = l.name("pack version")?;
                        list.push((v, l.string("what changed")?));
                        l.end()?;
                    }
                    once(&mut changelog, list, child, "changelog")?;
                }
                other => {
                    return Err(Diagnostic::error(
                        &child.pos,
                        format!(
                            "unknown pack clause `{other}`; a pack takes `version`, `format`, `jurisdictions`, \
                             `author`, `licence`, `published`, `depends on` and `changelog`"
                        ),
                    ));
                }
            }
            c.end()
        })();
        if let Err(d) = result {
            diags.push(d);
        }
    }
    let mut missing = Vec::new();
    for (what, present) in [
        ("version", version.is_some()),
        ("format", format.is_some()),
        ("jurisdictions", jurisdictions.is_some()),
        ("author", author.is_some()),
        ("licence", licence.is_some()),
        ("published", published.is_some()),
    ] {
        if !present {
            missing.push(format!("`{what}`"));
        }
    }
    if changelog.as_ref().is_none_or(Vec::is_empty) {
        missing.push("a `changelog` with at least one entry".into());
    }
    if !missing.is_empty() {
        return Err(Diagnostic::error(&node.pos, format!("pack {name} does not state {}", missing.join(", "))));
    }
    Ok(PackDecl {
        pos: node.pos.clone(),
        name,
        version: version.unwrap_or_default(),
        format: format.unwrap_or_default(),
        jurisdictions: jurisdictions.unwrap_or_default(),
        author: author.unwrap_or_default(),
        licence: licence.unwrap_or_default(),
        published: published.unwrap_or_else(|| Date::parse("2000-01-01").expect("a valid date")),
        dependencies,
        changelog: changelog.unwrap_or_default(),
    })
}

/// Reads one file. `pack.krl` at the top of the directory holds the `pack` block and nothing
/// else; every other file holds `defaults`, `calendar` and `rule` blocks (spec §3, §5).
pub fn file(nodes: &[Node], is_pack_file: bool, diags: &mut Diags) -> FileDecl {
    let mut out = FileDecl::default();
    let mut defaults_seen = false;
    for node in nodes {
        let first = node.first_word().unwrap_or_default();
        match (first, is_pack_file) {
            ("pack", true) => {
                if out.pack.is_some() {
                    diags.error(&node.pos, "pack.krl holds one `pack` block");
                    continue;
                }
                match pack(node, diags) {
                    Ok(p) => out.pack = Some(p),
                    Err(d) => diags.push(d),
                }
            }
            (_, true) => diags.error(
                &node.pos,
                "pack.krl holds the `pack` block and nothing else; put calendars and rules in other .krl files",
            ),
            ("pack", false) => {
                diags.error(&node.pos, "a `pack` block belongs in the pack.krl at the top of the pack directory")
            }
            ("defaults", false) => {
                if defaults_seen || !out.rules.is_empty() {
                    diags.error(&node.pos, "a file opens with at most one `defaults` block, before any rule");
                    continue;
                }
                defaults_seen = true;
                out.defaults = defaults(node, diags);
            }
            ("calendar", false) => match calendar(node, diags) {
                Ok(c) => out.calendars.push(c),
                Err(d) => diags.push(d),
            },
            ("rule", false) => match rule(node, diags) {
                Ok(r) => out.rules.push(r),
                Err(d) => diags.push(d),
            },
            _ => diags.error(
                &node.pos,
                format!(
                    "unknown block {}; a file holds `defaults`, `calendar` and `rule` blocks",
                    node.toks.first().map(Tok::describe).unwrap_or_default()
                ),
            ),
        }
    }
    out
}
