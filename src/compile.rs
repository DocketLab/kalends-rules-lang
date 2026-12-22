//! From parsed files to the pack document: defaults and versions resolved (spec §7, §9), the
//! checks of spec §11, and the document in its fixed order (spec §10.2).

use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

use crate::ast::*;
use crate::diag::{Diagnostic, Diags, Pos, Severity};
use crate::lex;
use crate::parse;
use crate::value::{self, Item, Value, list, map, s};

/// The pack format this compiler writes (spec §10.1).
pub const FORMAT_VERSION: i64 = 1;

/// One `.krl` file: its path relative to the pack directory, with `/` separators, and its text.
pub struct Source {
    pub path: String,
    pub text: String,
}

#[derive(Default)]
pub struct Options {
    /// Coverage gaps are warnings instead of errors, for drafts (spec §11).
    pub allow_gaps: bool,
}

pub struct Output {
    /// The pack's name, from its `pack.krl`.
    pub name: String,
    pub yaml: String,
    /// Warnings; a compile with an error returns `Err` instead.
    pub warnings: Vec<Diagnostic>,
}

/// A rule version with every clause in force: the file's defaults, then the rule's clauses, then
/// the version's, each replacing the one before it as a whole (spec §9).
struct Resolved<'a> {
    file: Rc<str>,
    rule: &'a RuleDecl,
    version: &'a VersionDecl,
    clauses: BTreeMap<Kind, &'a Clause>,
}

/// A rule's period: whether it is a window, its offset and its alternatives.
type Period<'a> = (bool, &'a Offset, &'a [(String, Offset)]);

const REQUIRED: [Kind; 11] = [
    Kind::Profiles,
    Kind::On,
    Kind::Period,
    Kind::Roll,
    Kind::Calendar,
    Kind::Responsible,
    Kind::Remind,
    Kind::Criticality,
    Kind::Extendable,
    Kind::Citation,
    Kind::Verification,
];

impl Resolved<'_> {
    fn get(&self, kind: Kind) -> Option<&Body> {
        self.clauses.get(&kind).map(|c| &c.body)
    }

    fn period(&self) -> Option<Period<'_>> {
        match self.get(Kind::Period) {
            Some(Body::Period { window, offset, alternatives }) => Some((*window, offset, alternatives)),
            _ => None,
        }
    }

    fn is_window(&self) -> bool {
        self.period().is_some_and(|(w, _, _)| w)
    }

    fn parent(&self) -> Option<&str> {
        match self.get(Kind::Parent) {
            Some(Body::Parent(p)) => Some(p),
            _ => None,
        }
    }

    fn calendar(&self) -> Option<(&str, &Pos)> {
        match self.clauses.get(&Kind::Calendar) {
            Some(Clause { body: Body::Calendar(name), pos }) => Some((name, pos)),
            _ => None,
        }
    }

    fn label(&self) -> String {
        format!("rule {} version {}", self.rule.id, self.version.number)
    }
}

pub fn compile(sources: &[Source], options: &Options) -> Result<Output, Vec<Diagnostic>> {
    let mut diags = Diags::default();
    let mut sorted: Vec<&Source> = sources.iter().collect();
    sorted.sort_by(|a, b| a.path.as_bytes().cmp(b.path.as_bytes()));

    let mut files: Vec<(Rc<str>, FileDecl)> = Vec::new();
    for source in sorted {
        let name: Rc<str> = Rc::from(source.path.as_str());
        let nodes = lex::lex(&name, &source.text, &mut diags);
        let decl = parse::file(&nodes, source.path == "pack.krl", &mut diags);
        files.push((name, decl));
    }

    let pack = match files.iter().find_map(|(_, f)| f.pack.as_ref()) {
        Some(p) => Some(p),
        None => {
            if !sources.iter().any(|s| s.path == "pack.krl") {
                diags.error(
                    &Pos::file(&Rc::from("pack.krl")),
                    "the pack directory has no pack.krl; it describes the pack (spec §5)",
                );
            }
            None
        }
    };
    if let Some(p) = pack
        && p.format != FORMAT_VERSION
    {
        diags.error(
            &p.pos,
            format!("this compiler writes pack format {FORMAT_VERSION}; the pack asks for format {}", p.format),
        );
    }

    // Calendars, by name.
    let mut calendars: BTreeMap<&str, &CalendarDecl> = BTreeMap::new();
    for (_, f) in &files {
        for c in &f.calendars {
            if let Some(first) = calendars.insert(&c.name, c) {
                diags.error(&c.pos, format!("calendar {} is already declared, at {}", c.name, first.pos));
            }
        }
    }

    // Rules, by id, with their resolved versions.
    let mut rules: BTreeMap<&str, (&RuleDecl, Vec<Resolved>)> = BTreeMap::new();
    for (file, f) in &files {
        for rule in &f.rules {
            if let Some((first, _)) = rules.get(rule.id.as_str()) {
                diags.error(&rule.pos, format!("rule {} is already declared, at {}", rule.id, first.pos));
                continue;
            }
            let resolved = resolve(file, &f.defaults, rule, &mut diags);
            rules.insert(&rule.id, (rule, resolved));
        }
    }

    for (rule, versions) in rules.values() {
        check_rule(rule, versions, options, &mut diags);
    }

    if let Some(p) = pack
        && p.dependencies.is_empty()
    {
        check_closed_set(&rules, &calendars, &mut diags);
    }

    let mut warnings = Vec::new();
    let mut errors = Vec::new();
    for d in diags.list {
        match d.severity {
            Severity::Error => errors.push(d),
            Severity::Warning => warnings.push(d),
        }
    }
    match pack {
        Some(p) if errors.is_empty() => {
            Ok(Output { name: p.name.clone(), yaml: document(p, &calendars, &rules), warnings })
        }
        _ => {
            errors.extend(warnings);
            Err(errors)
        }
    }
}

fn resolve<'a>(file: &Rc<str>, defaults: &'a [Clause], rule: &'a RuleDecl, diags: &mut Diags) -> Vec<Resolved<'a>> {
    let mut out = Vec::new();
    let mut previous: Option<&VersionDecl> = None;
    for (i, version) in rule.versions.iter().enumerate() {
        let expected = i as i64 + 1;
        if version.number != expected {
            diags.error(
                &version.pos,
                format!("versions are numbered 1, 2, 3 in order without gaps: expected version {expected} here"),
            );
        }
        if let Some(p) = previous
            && version.effective <= p.effective
        {
            diags.error(
                &version.pos,
                format!(
                    "version {} takes effect on {}, not after version {} ({}); effective dates must increase",
                    version.number, version.effective, p.number, p.effective
                ),
            );
        }
        previous = Some(version);

        let mut clauses = BTreeMap::new();
        for c in defaults.iter().chain(&rule.clauses).chain(&version.clauses) {
            clauses.insert(c.kind(), c);
        }
        let r = Resolved { file: Rc::clone(file), rule, version, clauses };
        let missing: Vec<Kind> = REQUIRED.iter().copied().filter(|k| !r.clauses.contains_key(k)).collect();
        for kind in &missing {
            diags.error(&version.pos, format!("{} has no `{}` clause: {}", r.label(), kind.keyword(), kind.hint()));
        }
        match (r.is_window(), r.clauses.get(&Kind::WindowEnd)) {
            (true, None) if r.period().is_some() => diags.error(
                &version.pos,
                format!("{} is a window (`opens`) and must say how it closes: {}", r.label(), Kind::WindowEnd.hint()),
            ),
            (false, Some(c)) => diags.error(
                &c.pos,
                format!(
                    "{} has a due date; `closes on` and `open until closed` belong to a window (`opens …`)",
                    r.label()
                ),
            ),
            _ => {}
        }
        out.push(r);
    }
    out
}

fn check_rule(rule: &RuleDecl, versions: &[Resolved], options: &Options, diags: &mut Diags) {
    let mut parents = BTreeSet::new();
    for r in versions {
        let label = r.label();
        // Anchors must be distinct, and a window's event must not be one of them (Kalends §7.2.3, §7.2.4).
        let mut anchors: Vec<&str> = Vec::new();
        if let Some(Body::On { anchor, .. }) = r.get(Kind::On) {
            anchors.push(anchor);
        }
        if let Some((_, _, alternatives)) = r.period() {
            anchors.extend(alternatives.iter().map(|(a, _)| a.as_str()));
        }
        let distinct: BTreeSet<&str> = anchors.iter().copied().collect();
        if distinct.len() != anchors.len() {
            diags.error(
                &r.version.pos,
                format!("{label}: the anchor and the alternatives must count from different dates"),
            );
        }
        if let Some(Clause { body: Body::WindowEnd(Some(event)), pos }) = r.clauses.get(&Kind::WindowEnd)
            && anchors.contains(&event.as_str())
        {
            diags.error(pos, format!("{label}: the event that closes the window cannot be one of its anchors"));
        }
        if let Some(Clause { body: Body::Remind(days), pos }) = r.clauses.get(&Kind::Remind) {
            let set: BTreeSet<_> = days.iter().collect();
            if set.len() != days.len() {
                diags.error(pos, format!("{label}: a reminder day is listed twice"));
            }
        }
        if let Some(Body::Requires(pairs)) = r.get(Kind::Requires) {
            let mut seen = BTreeSet::new();
            for (attribute, _, pos) in pairs {
                if !seen.insert(attribute) {
                    diags.error(pos, format!("{label}: the attribute `{attribute}` is required twice"));
                }
            }
        }
        if let Some(Clause { body: Body::Parent(parent), pos }) = r.clauses.get(&Kind::Parent)
            && *parent == rule.id
        {
            diags.error(pos, format!("rule {} cannot start when it is itself completed", rule.id));
        }
        parents.insert(r.parent());

        for e in &r.version.examples {
            let fits = match e.expected {
                Expected::Skipped => true,
                Expected::Point { .. } => !r.is_window(),
                Expected::Window { .. } => r.is_window(),
            };
            if !fits && r.period().is_some() {
                let wanted = if r.is_window() { "`opens <date>`" } else { "`nominal <date>, due <date>`" };
                diags.error(&e.pos, format!("{label} is a {}: its examples state {wanted} or `skipped`", kind_name(r)));
            }
        }
        coverage(r, options, diags);
    }
    if parents.len() > 1 {
        diags.error(&rule.pos, format!("every version of rule {} must start after the same rule, or none", rule.id));
    }
}

fn kind_name(r: &Resolved) -> &'static str {
    if r.is_window() { "window" } else { "period with a due date" }
}

/// The coverage rule, judged on what the examples state (spec §11, Kalends §7.7.8).
fn coverage(r: &Resolved, options: &Options, diags: &mut Diags) {
    let Some((window, offset, _)) = r.period() else { return };
    let examples = &r.version.examples;
    let stated = |e: &Example| -> Vec<crate::date::Date> {
        let mut out = vec![e.anchor];
        match e.expected {
            Expected::Point { nominal, due } => out.extend([nominal, due]),
            Expected::Window { opens, .. } => out.push(opens),
            Expected::Skipped => {}
        }
        out
    };
    // A skipped example computes no date, so it covers no case of the arithmetic.
    let computed = || examples.iter().filter(|e| e.expected != Expected::Skipped);
    let rolls = !matches!(r.get(Kind::Roll), Some(Body::Roll("none")));
    let cases = [
        (
            true,
            computed().any(|e| stated(e).iter().any(|d| d.is_leap_day())),
            "that is not skipped and states 29 February as its anchor, nominal, due or opening date",
        ),
        (
            offset.unit != "days",
            computed().any(|e| e.anchor.is_last_of_month()),
            "that is not skipped and whose anchor is the last day of its month",
        ),
        (
            rolls && !window,
            examples.iter().any(|e| matches!(e.expected, Expected::Point { nominal, due } if nominal != due)),
            "whose due date differs from its nominal date (a roll off a non-working day)",
        ),
        (
            r.clauses.contains_key(&Kind::Presumption),
            computed().next().is_some(),
            "that is not skipped, so that the presumed receipt is computed",
        ),
    ];
    for (applies, covered, what) in cases {
        if applies && !covered {
            let message = format!("{} has no example {what}", r.label());
            if options.allow_gaps {
                diags.warning(&r.version.pos, message);
            } else {
                diags.error(&r.version.pos, format!("{message}; add one (or compile a draft with --allow-gaps)"));
            }
        }
    }
}

/// For a pack with no dependency: every calendar and parent is in the pack, and parents form no
/// cycle (spec §11, Kalends §7.2.5).
fn check_closed_set(
    rules: &BTreeMap<&str, (&RuleDecl, Vec<Resolved>)>,
    calendars: &BTreeMap<&str, &CalendarDecl>,
    diags: &mut Diags,
) {
    let mut parent_of: BTreeMap<&str, &str> = BTreeMap::new();
    for (id, (_, versions)) in rules {
        for r in versions {
            if let Some((name, pos)) = r.calendar()
                && !calendars.contains_key(name)
            {
                diags.error(
                    pos,
                    format!("{}: calendar {name} is not in the pack, and the pack depends on no other pack", r.label()),
                );
            }
            if let Some(parent) = r.parent() {
                if !rules.contains_key(parent) {
                    let pos = &r.clauses[&Kind::Parent].pos;
                    diags.error(pos, format!("{}: rule {parent} is not in the pack", r.label()));
                }
                parent_of.insert(id, parent);
            }
        }
    }
    for (id, (rule, _)) in rules {
        let mut path = vec![*id];
        let mut current = *id;
        while let Some(next) = parent_of.get(current) {
            if *next == *id {
                // Report a cycle once, at its smallest member.
                if path.iter().all(|p| p >= id) {
                    path.push(id);
                    diags.error(
                        &rule.pos,
                        format!("these rules start after each other in a circle: {}", path.join(" → ")),
                    );
                }
                break;
            }
            if path.contains(next) {
                break;
            }
            path.push(next);
            current = next;
        }
    }
}

// --- the document (spec §10.2) ---------------------------------------------------------------------

fn offset_value(o: &Offset) -> Value {
    let mut entries = vec![("amount", Value::Int(o.amount)), ("unit", s(o.unit))];
    if let Some(c) = o.convention {
        entries.push(("convention", s(c)));
    }
    map(entries)
}

fn rule_value(r: &Resolved) -> Value {
    let text = |kind| match r.get(kind) {
        Some(Body::Citation(t) | Body::Verification(t)) => t.clone(),
        _ => String::new(),
    };
    let (trigger, anchor) = match r.get(Kind::On) {
        Some(Body::On { trigger, anchor }) => (trigger.clone(), anchor.clone()),
        _ => Default::default(),
    };
    let (_, offset, alternatives) = r.period().expect("checked before the document is built");
    let word = |kind| match r.get(kind) {
        Some(Body::Roll(w) | Body::Responsible(w) | Body::Criticality(w)) => s(*w),
        _ => s(""),
    };
    let profiles = match r.get(Kind::Profiles) {
        Some(Body::Profiles(p)) => list(p.iter().map(s)),
        _ => list([]),
    };
    let reminders = match r.get(Kind::Remind) {
        Some(Body::Remind(days)) => list(days.iter().map(|d| Value::Int(*d))),
        _ => list([]),
    };
    let extendable = matches!(r.get(Kind::Extendable), Some(Body::Extendable(true)));
    let mut entries = vec![
        ("id", s(&r.rule.id)),
        ("profiles", profiles),
        ("version", Value::Int(r.version.number)),
        ("effective", Value::Date(r.version.effective)),
        ("trigger", s(trigger)),
        ("anchor", s(anchor)),
        ("offset", offset_value(offset)),
        ("rolling", word(Kind::Roll)),
        ("calendar", s(r.calendar().map(|(n, _)| n).unwrap_or_default())),
        ("responsible", word(Kind::Responsible)),
        ("criticality", word(Kind::Criticality)),
        ("reminder_offsets", reminders),
        ("extendable", Value::Bool(extendable)),
        ("citation", s(text(Kind::Citation))),
        ("verification_note", s(text(Kind::Verification))),
    ];
    if let Some(Body::Presumption { days, counting }) = r.get(Kind::Presumption) {
        entries.push(("presumption", map(vec![("days", Value::Int(*days)), ("counting", s(*counting))])));
    }
    if let Some(Body::Requires(pairs)) = r.get(Kind::Requires) {
        entries.push(("requires", Value::Map(pairs.iter().map(|(a, v, _)| (a.clone(), s(v))).collect())));
    }
    if let Some(Body::UnlessDone(act)) = r.get(Kind::UnlessDone) {
        entries.push(("unless_done", s(act)));
    }
    if !alternatives.is_empty() {
        let alts = alternatives.iter().map(|(a, o)| map(vec![("anchor", s(a)), ("offset", offset_value(o))]));
        entries.push(("alternatives", list(alts)));
    }
    if let Some(Body::WindowEnd(event)) = r.get(Kind::WindowEnd) {
        entries.push(("window", map(event.iter().map(|e| ("event", s(e))).collect())));
    }
    if let Some(parent) = r.parent() {
        entries.push(("parent", s(parent)));
    }
    if let Some(Body::When(expression)) = r.get(Kind::When) {
        entries.push(("when", s(expression)));
    }
    let note = match r.get(Kind::Note) {
        Some(Body::Note(n)) => Some(n.as_str()),
        _ => None,
    };
    let comment: Vec<&str> = r.rule.title.as_deref().into_iter().chain(note).collect();
    if !comment.is_empty() {
        entries.push(("comment", s(comment.join("\n\n"))));
    }
    map(entries)
}

fn calendar_value(c: &CalendarDecl) -> Value {
    let mut weekend = c.weekend.clone();
    weekend.sort_unstable();
    let mut holidays = c.holidays.clone();
    holidays.sort_by_key(|h| h.date);
    let holidays =
        holidays.iter().map(|h| Item { value: Value::Date(h.date), before: None, after: h.label.clone() }).collect();
    let mut closures = c.closures.clone();
    closures.sort();
    let closures = closures.iter().map(|(first, last, reason)| {
        map(vec![("first", Value::Date(*first)), ("last", Value::Date(*last)), ("reason", s(reason))])
    });
    let mut entries = vec![
        ("name", s(&c.name)),
        ("weekend", list(weekend.iter().map(|d| Value::Int(i64::from(*d))))),
        ("holidays", Value::List(holidays)),
        ("closures", list(closures)),
    ];
    if let Some(note) = &c.note {
        entries.push(("comment", s(note)));
    }
    map(entries)
}

fn fixture_value(r: &Resolved, e: &Example) -> Value {
    let mut entries =
        vec![("rule", s(&r.rule.id)), ("version", Value::Int(r.version.number)), ("anchor", Value::Date(e.anchor))];
    let mut facts = Vec::new();
    if !e.attributes.is_empty() {
        facts.push(("attributes", Value::Map(e.attributes.iter().map(|(k, v)| (k.clone(), s(v))).collect())));
    }
    if !e.acts.is_empty() {
        facts.push(("acts_done", list(e.acts.iter().map(s))));
    }
    if !e.dates.is_empty() {
        facts.push(("dates", Value::Map(e.dates.iter().map(|(k, d)| (k.clone(), Value::Date(*d))).collect())));
    }
    if !facts.is_empty() {
        entries.push(("facts", map(facts)));
    }
    let expected = match e.expected {
        Expected::Point { nominal, due } => map(vec![("nominal", Value::Date(nominal)), ("due", Value::Date(due))]),
        Expected::Window { opens, closes } => {
            let mut w = vec![("opens", Value::Date(opens))];
            if let Some(c) = closes {
                w.push(("closes", Value::Date(c)));
            }
            map(w)
        }
        Expected::Skipped => map(vec![("skipped", Value::Bool(true))]),
    };
    entries.push(("expected", expected));
    if let Some(note) = &e.note {
        entries.push(("comment", s(note)));
    }
    map(entries)
}

fn document(
    pack: &PackDecl,
    calendars: &BTreeMap<&str, &CalendarDecl>,
    rules: &BTreeMap<&str, (&RuleDecl, Vec<Resolved>)>,
) -> String {
    let dependencies = pack.dependencies.iter().map(|(p, v)| map(vec![("pack", s(p)), ("version", s(v))]));
    let manifest = map(vec![
        ("name", s(&pack.name)),
        ("version", s(&pack.version)),
        ("jurisdictions", list(pack.jurisdictions.iter().map(s))),
        ("format_version", Value::Int(pack.format)),
        ("author", s(&pack.author)),
        ("licence", s(&pack.licence)),
        ("published", Value::Date(pack.published)),
        ("checksum", s("")),
        ("dependencies", list(dependencies)),
    ]);
    // BTreeMap iteration gives rules by id; versions are in order within a rule (spec §10.2).
    let mut rule_items = Vec::new();
    let mut fixture_items = Vec::new();
    for (rule, versions) in rules.values() {
        for r in versions {
            let at = format!("{}:{}, version {}", r.file, rule.pos.line, r.version.number);
            rule_items.push(Item { value: rule_value(r), before: Some(at), after: None });
            for e in &r.version.examples {
                let at = format!("{}:{}", r.file, e.pos.line);
                fixture_items.push(Item { value: fixture_value(r, e), before: Some(at), after: None });
            }
        }
    }
    let calendar_items = calendars
        .values()
        .map(|c| Item { value: calendar_value(c), before: Some(format!("{}:{}", c.pos.file, c.pos.line)), after: None })
        .collect();
    let changelog = pack.changelog.iter().map(|(v, note)| map(vec![("version", s(v)), ("note", s(note))]));
    let mut doc = map(vec![
        ("manifest", manifest),
        ("rules", Value::List(rule_items)),
        ("calendars", Value::List(calendar_items)),
        ("fixtures", Value::List(fixture_items)),
        ("changelog", list(changelog)),
    ]);
    let sum = value::checksum(&doc);
    if let Value::Map(sections) = &mut doc
        && let Some((_, Value::Map(m))) = sections.iter_mut().find(|(k, _)| k == "manifest")
        && let Some((_, v)) = m.iter_mut().find(|(k, _)| k == "checksum")
    {
        *v = s(sum);
    }
    let header = [
        format!("Generated by krc {} from the sources of pack {}.", env!("CARGO_PKG_VERSION"), pack.name),
        "Do not edit this file: change the .krl sources and compile again.".to_string(),
    ];
    value::to_yaml(&doc, &header)
}
