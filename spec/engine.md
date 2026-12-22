# The Kalends rules engine

> Normative. This file is the ground truth for what the engine computes, what it accepts and what its commands do. A change of behaviour changes this file first ([`AGENTS.md`](../AGENTS.md)).
>
> Status: **engine 0.2.0**. The code and the rules moved from Kalends at 0.1.0, on 2026-12-20 (Kalends D253, [D-9](decisions.md)); 0.2.0 adds D-13 to D-18. Section 3 was Kalends §7.2, section 4 was Kalends §7.7.6 to §7.7.10 and section 2 was Kalends §15.3; [§7](#7-where-each-section-came-from) lists every origin.

## 1. Purpose

The engine turns a deadline rule, an anchor date, the facts of a case and an office calendar into a date, and reads rule packs. It is a Python library, `kalends_engine`, in [`engine/`](../engine/), published under the MIT licence like the rest of this repository, with two commands: `kalends-pack-check`, which says whether a pack file holds ([§4.5](#45-checking-a-pack-file)), and `kalends-pack-checksum`, which gives the checksum a pack should carry ([§4.4](#44-the-checksum)).

It has three kinds of user:

- **Kalends**, the docketing system, which computes every deadline with it, at an exact version it pins. Kalends stores rules, deadlines and their history, and decides who may do what; the engine only computes. In this file, Kalends is called the **host**, and a reference such as "Kalends §7.6" names a section of the Kalends specification that stays there.
- **`krc check`**, which hands a compiled pack to `kalends-pack-check` ([language §12.3](language.md#123-krc-check)). The compiler computes no deadline itself ([language §2](language.md#2-principles)): this engine is the judge.
- **Anyone who holds a pack**: its author, a practitioner reviewing a change, a firm deciding whether to import it. Because the engine is open, they can check that a pack's rules give the dates its fixtures state on the same code that Kalends runs.

The engine encodes no jurisdiction figure. Every period, presumption and holiday comes from a pack, and a pack's figures are INDICATIVE until a practitioner has verified them.

## 2. Principles

This is the most safety-critical component of the system, and it is built on these properties.

1. **Pure functions.** Given a rule, an anchor date, the facts and a calendar, the engine returns a result with no I/O and no hidden state. Same inputs, same outputs, always, which is what makes exhaustive testing possible. The library opens no file, reads no database, settings or network, and imports no framework; only the two commands of [§1](#1-purpose) open the files they are given.
2. **A restricted expression language** for rule conditions ([§3.6](#36-the-when-expression)): a small tree supporting comparison, boolean logic, date arithmetic in days and named references to the facts. No `eval`, no execution of Python, no arbitrary call. A pack from a third party is untrusted input and must be structurally incapable of executing code.
3. **The calendar is explicit.** Rolling off a non-working day takes an office calendar as an argument and never reaches for a global.
4. **Date arithmetic is never left to defaults.** Every month or year offset states its end-of-month convention, because adding one month to 31 January has no single correct answer and the rule must say which one it means.
5. **A deadline is a calendar date**, not an instant. The engine computes calendar dates only; storing them, with the instant at which they were computed, is the host's (Kalends REQ-AR-008).
6. **Replayable.** A past computation is reproduced exactly from the rule version, the anchor, the facts and the calendar that were used, which the host records (Kalends REQ-AR-009), and from the engine version, which the host pins ([§6](#6-versions-and-compatibility)).
7. **Refuse, never guess.** A missing field, a value outside a closed set, a missing fact or an unknown key is an error that names where it is. Nothing a person must decide has a default.
8. **One engine.** This is the only implementation of the date arithmetic of Kalends rules. The compiler does not compute dates, and no second implementation is written to check this one: fixtures written by people check it.

## 3. Rules

A rule identifies itself, names the profiles it applies to, carries a version and an effective date, and states its trigger. Its computation names an anchor, an offset, and an explicit end-of-month convention. Its adjustments say how non-working days are handled against a named office calendar. It records who is responsible, how critical it is, what reminder offsets apply, whether it is extendable, and — crucially — a citation to the legal source and a note on what remains to be verified.

Several features are required rather than optional. Month and year arithmetic needs an explicit end-of-month convention per rule, because "the last day of the anniversary month" for EP renewals differs from "the same day next month". The convention is one of a closed set of three. **Clamp** keeps the anchor's day and, where the target month is too short, takes that month's last day (31 January plus one month is 28 February, or 29 in a leap year). **Overflow** keeps the anchor's day and carries the excess into the following month (31 January plus one month is 3 March, or 2 March in a leap year). **End of month** ignores the anchor's day and takes the last day of the target month (15 January plus twelve months is 31 January; 31 January plus one month is 28 February). The three agree only when the anchor is the last day of its month and the target month is as long. They differ on dates that can be fatal, which is why no default exists and a rule that omits the convention is rejected, not guessed. A further convention enters the set only through this protocol, never by a pack or an implementer adding a value. Non-working-day rolling must work per office calendar, including office closures and force-majeure extensions. Postal and service presumptions must be expressible, for China and anywhere else a deadline runs from a presumed receipt date. Conditional rules must support "whichever is later", "only if X was not done", and branching on entity size or language. Rules must be chainable, so a deadline can spawn further deadlines. And the engine must support windows rather than only points: divisional filing is a window that closes on an event rather than a fixed date, so open-ended and event-terminated deadlines are first-class.

### 3.1 Structure and computation

The engine holds a rule as an immutable value and computes one date from it; it reads no database and no file. A rule has an **id**, the **profiles** it applies to (at least one), a **version** (a positive whole number), an **effective date**, its **trigger** and the **anchor** it computes from (both named, non-empty), an **offset**, a **rolling** direction and the **name of the office calendar** it rolls against, a **responsible** role, a **criticality**, **reminder offsets**, whether it is **extendable**, a **citation** to the legal source and a **verification note**. A host's stored rule record, with its ownership and last-verified date (Kalends §7.6), and the pack format of [§4](#4-packs) build on this value and are separate models.

**A rule missing, or holding an empty, id, profile, version, effective date, trigger, anchor, calendar name, citation or verification note is refused when it is built**, not when it is first used, so no half-described rule reaches a deadline. The same goes for a rolling direction, criticality or responsible role outside its closed set, and a negative or repeated reminder offset. A rule never carries a default for any of these: the citation and the verification note in particular are written by a person, because a rule that cannot say where it comes from and what is still unchecked must not compute a date anyone relies on.

**An offset is a whole number of days, months or years, and may be negative** (a period counted back from the anchor). A month or year offset carries its end-of-month convention ([§3](#3-rules), Kalends D55) and is refused without one; a day offset carries none and is refused with one, since a convention it cannot use would read as a decision nobody made.

**The computation is the offset applied to the anchor, then rolled**: the anchor plus the offset is the *nominal* date, and the due date is the nominal date moved off a non-working day of the named calendar in the rule's direction. Both are returned, with the rule's id and version, so a deadline can show the date the law counts and the date the firm works to. Computing against a calendar other than the one the rule names is refused, and a rule is never evaluated before its effective date: a case keeps the version in force at its trigger date (Kalends §7.6), so an anchor earlier than the effective date is an error to surface, not a date to compute. A period that leads outside the dates that can be written is refused too. The postal presumption is [§3.2](#32-presumed-receipt), conditions are [§3.3](#33-conditions-and-alternatives), windows are [§3.4](#34-windows) and chaining is [§3.5](#35-chaining).

### 3.2 Presumed receipt

Where a period runs from a presumed receipt rather than from the date on the notice (the Chinese office action pattern), the presumption is a parameter of the rule, not arithmetic inside the engine. A rule may carry a **presumption**: a number of days (at least one) and how they are **counted**, **calendar** days or **working** days of the office calendar the rule names. There is no default for the counting, because the two give different dates on a deadline that may be fatal, and the same refusal applies as for the end-of-month convention. A rule without a presumption runs from its anchor as before, and a presumption of zero days is not a presumption: it is refused. A count of working days is made however long it is; a calendar whose weekend is all seven weekdays has none to count and is refused.

**The presumed receipt date is the anchor plus the presumption**, and the rule's offset then runs from the presumed date, not from the anchor. Counting working days starts the day after the anchor and counts only the days the calendar treats as working, so closures and force-majeure extensions defer the presumed date as they defer a rolled one. The presumed date itself is not rolled: it is a date the law presumes, and the rolling of the rule applies once, to the final due date. The computation returns the presumed date beside the nominal and due dates, so a deadline can show the three, and a rule without a presumption returns none.

The presumption is a statement of law like any other figure in a rule: it comes from a pack that a practitioner has verified, and the jurisdiction reference stays INDICATIVE until then.

### 3.3 Conditions and alternatives

A rule can be conditional in three ways, each a field of the rule and none an expression; a fourth, the optional `when` expression of [§3.6](#36-the-when-expression), joins them when the conditions below do not say enough.

**Branching.** A rule may *require* facts: pairs of an attribute and a value, such as an entity size or a language, all of which must hold for the rule to apply. A branch is then several rules of one trigger that require different values, each its own rule with its own id, citation and verification note. The engine does not decide whether the branches of a trigger are exhaustive or exclusive; that is checked when a pack is validated. **A required attribute that the facts do not state is an error, never a non-match**: a firm that has not recorded the entity size must be told so, not silently given the wrong branch of a possibly fatal date. Every required attribute must be stated before any value is compared, so a mismatch cannot hide a missing fact, and attributes are taken in the order of their names, so the order they are written in changes neither the result nor its reason.

**Only if not done.** A rule may name an act that, once done, removes the need for the deadline. The rule then does not apply, and the evaluation says so with the reason, so the worklist can show that a deadline was not raised because the act was recorded. The facts carry the acts recorded as done; an act absent from them is not done.

**Whichever is later.** A rule may carry further *alternatives*, each an anchor name and an offset of its own. The nominal date is the latest of the dates the primary anchor and every alternative give, and the evaluation returns the name of the anchor that governed (the primary on a tie). **An alternative whose anchor date the facts do not give is an error**, because dropping it would return an earlier date than the law allows. The presumption of [§3.2](#32-presumed-receipt) applies to the primary anchor only; an alternative runs from its date as given. Rolling applies once, to the latest nominal date.

**Evaluating a rule** takes the primary anchor date, the calendar and the facts, and returns either the computation or a *skipped* result carrying the rule's id, version and reason. Requirements are tested before the act, and neither is tested against a rule that fails the calendar or effective-date checks of [§3.1](#31-structure-and-computation): those are refused first.

### 3.4 Windows

Some periods are not a point. A divisional application may be filed from the moment the parent is pending until the parent is granted or refused: the period opens on a date and closes on an event nobody can date in advance. A rule may therefore be a *window* instead of a point, and the engine treats the two as different results rather than a point with a missing date.

**A window rule names no due date.** It computes only the date the window *opens*: the anchor, with the presumption of [§3.2](#32-presumed-receipt) and the alternatives of [§3.3](#33-conditions-and-alternatives) where the rule carries them, plus the offset. The opening date is **not rolled**: a window does not require anything to be done on a given day, so moving its start off a non-working day would shorten it for no reason. A window rule still names its calendar and rolling direction, since the rule is one value and the calendar is checked like any other.

A window is **open-ended** (it has no closing event: it closes only when a person closes it) or **event-terminated** (it names the event that closes it). For an event-terminated window the facts may give the date of the event; the result then carries the closing date, and without it the window is still open. **An event dated before the window opens is an error**, because a window that closed before it opened is a data error to surface, not an empty window to return. The closing event is distinct from the rule's anchors.

**Point arithmetic on a window is refused.** Asking a window rule for a point computation is an error that names the rule, and a point rule asked for a window is the same. A window has no due date, so nothing can be rolled, extended or reminded by counting back from one; a deadline built from a window is a separate matter for Kalends §7.3, which today requires a due date. Conditions apply to a window as to a point: evaluation returns the window, or a skipped result with its reason.

### 3.5 Chaining

A deadline can spawn further deadlines: a response filed starts the clock for the next step. A rule is chained by naming the **id of its parent rule**. Its anchor is then the date on which a deadline of the parent was *completed*, and nothing else starts it.

**Spawning is one step, and only on completion.** When a deadline of a parent rule is completed, the engine evaluates every chained rule that names that parent, anchored at the completion date, with the facts and calendars of the moment. A deadline that ends any other way (extended, superseded, waived, missed) spawns nothing, because the act that would start the next clock did not happen; the engine is only ever asked about a completion. The spawned deadlines spawn their own successors when, and only when, they are completed in turn, so a chain is never expanded ahead of the facts. Each result is a computation, a window or a skipped result, exactly as in [§3.3](#33-conditions-and-alternatives) and [§3.4](#34-windows). Turning a result into a `Deadline` record and listening for a completion are the database side's, in Kalends §7.3.3.

**A set of rules must be checked as a set.** A chain is refused when a rule names a parent that is not in the set, or when following parents leads back to the rule itself: a cycle would spawn without end. A rule cannot be its own parent, and a set that gives one rule id two different parents is refused, since one would hide the other. The check names the offending rule, and reports a cycle before a missing parent. The parent is named by id, not by version, so a new version of a parent keeps its successors; which version of each rule is in force is Kalends §7.6's concern, and the caller hands the engine the rules in force.

### 3.6 The when expression

A rule may carry one optional field, `when`, a single expression in the restricted language of [§2](#2-principles). It exists for the condition that the three fields of [§3.3](#33-conditions-and-alternatives) cannot state, such as a rule that applies only when a fact is one of several values, or when one date lies a given number of days after another. It adds to those fields and replaces none: a rule that can be written with `requires` or `unless_done` is still written with them, because a practitioner reads a field more easily than a formula.

**The language is small on purpose.** An expression is text of at most 500 characters and nesting of at most 10 levels, built from:

- *literals*: a string in single or double quotes (no escapes), a whole number, `true` and `false`;
- *named references*, the only way to read the facts: `anchor` (the date the rule is evaluated from), `attributes.<name>` (a string), `dates.<name>` (a date) and `done.<act>` (true if the act is recorded as done, false if it is not, so it is never missing);
- *date arithmetic in days*: a date plus or minus a whole number of days is a date, and a date minus a date is a whole number of days; whole numbers add and subtract. Months and years are not offered, because they need an end-of-month convention that a formula cannot carry visibly;
- *comparison*: `==` and `!=` between two values of one kind, and `<`, `<=`, `>`, `>=` between two dates or two whole numbers; and `in [...]`, a string or number against a list of literals of its kind;
- *boolean logic*: `not`, `and`, `or` and parentheses, with `not` binding tighter than `and`, and `and` tighter than `or`.

Names are lower-case letters, digits and underscores. There is no call, no assignment, no attribute access beyond the four references, no loop and no way to name anything but a fact. The expression is read by a hand-written parser into a small tree and walked by the engine; it is never given to the host language to run, so a pack from a third party cannot execute code through it.

**An expression is checked when the rule is built, not when it is first used.** Its kinds are worked out statically: an expression that does not parse, mixes kinds (a date compared with a string, a string added to a date), exceeds the limits above, or does not end in a boolean makes the rule refused, and for a pack entry the error names the rule and the position in the text. A bad formula must be found at import, never on the day a deadline depends on it.

**Evaluating the rule tests `when` last**, after `requires` and `unless_done` ([§3.3](#33-conditions-and-alternatives)). If it is false the rule does not apply and the result is a *skipped* one that carries the expression itself as the reason, so the worklist can show why. **A fact the expression names and the facts do not state is an error, never false**, for the reason given for a required attribute: a firm that has not recorded a date must be told so, not silently given a missing deadline. For that reason the whole expression is read before it is judged: `and` and `or` do not stop at the first operand, so a missing fact cannot be hidden by the operand that came before it, and the same facts give the same answer however the formula is ordered. **Date arithmetic that leaves the range of dates is a different failure** and is reported as an expression error, not as a missing fact: the fact exists, the formula cannot be judged on it, and a caller must not send the firm looking for a fact it has already stated.

**`when` is a field of the pack rule like the others** ([§4.1](#41-the-pack-document-and-its-validation)): it is part of what the checksum covers ([§4.4](#44-the-checksum)), it is exercised by the pack's fixtures through the facts they state, and an importer that cannot read it refuses the pack. A rule without `when` behaves exactly as before.

## 4. Packs

A rule pack is a versioned, self-describing bundle of rules, office calendars, fixtures and a changelog, with a manifest (Kalends §7.7.1). Three constraints govern its format. It is **human-readable and diffable**, YAML with a comment field rather than an opaque blob, because a practitioner must be able to read a rule and check it against the statute without running the software. It **contains no executable code**: conditions use the restricted language of [§3.6](#36-the-when-expression), since importing a pack from a third party is precisely the untrusted-input scenario. And its **format version is separate from the pack version**, so the format can evolve without invalidating old packs and a reader can refuse a pack it cannot understand rather than misinterpret it. Packs may be partial, and may declare dependencies on other packs.

**Fixtures are the contract** (Kalends §7.7.4). Each rule ships with cases, an anchor date in and the expected result out, including the awkward ones: leap years, month-end anchors, non-working-day rolls and presumptions. They are what make a pack trustworthy to a stranger, and what lets the engine be refactored without silently changing a date.

**This section defines pack format 1**, the only one there is. It is the interface between the engine and everything that writes packs, `krc` included ([language §10](language.md#10-the-compiled-pack)).

### 4.1 The pack document and its validation

[§4](#4-packs) says what a pack is; this section fixes the shape the engine accepts. The engine reads no file ([§3.1](#31-structure-and-computation)): it is handed a pack already decoded into plain mappings, lists, strings, whole numbers, booleans and dates, which is what YAML and JSON both decode to. Reading the YAML text ([§4.2](#42-reading-the-pack-text)), checking the checksum ([§4.4](#44-the-checksum)) and the expression language ([§3.6](#36-the-when-expression)) belong to the loader; the rules here are fields, not expressions ([§3.3](#33-conditions-and-alternatives)).

**The document has five sections, all required**: `manifest`, `rules`, `calendars`, `fixtures` and `changelog`. A section may be empty, but it is present: an absent one reads as an oversight, an empty one as a statement. The manifest holds the pack `name`, its `version`, the `jurisdictions` covered (at least one), the `format_version` (a positive whole number), the `author`, the `licence`, the `published` date, the `checksum` and the `dependencies` (a list, possibly empty, of a pack name and a version). **Any key the format does not define is refused, at every level**, and so is a missing required one: an importer that ignored a key it did not understand would misinterpret the pack, which is the failure the separate format version exists to prevent.

**A pack whose format version is newer than the engine supports is refused before anything else is read**, with an error that gives both versions; the engine supports format 1. A format version that is not a positive whole number is refused the same way.

**Each rule, calendar and fixture is an entry of its own and is built into the engine's value** ([§3](#3-rules)), so every closed set and every refusal of [§3.1](#31-structure-and-computation) to [§3.5](#35-chaining) applies to it, and an error names the section, the position of the entry and, for a rule, its id. A rule entry carries the rule's fields under the same names, an optional `comment` that the engine ignores and that exists for the practitioner reading the file, and nothing that is not a field. A calendar entry gives its `name`, its `weekend` weekdays (0 is Monday), its `holidays` and its `closures`, each stated even if empty. A fixture entry names a `rule` and its `version`, an `anchor` date, optional `facts`, and the `expected` result: a nominal and a due date, an opening date and optionally a closing one for a window, or a skipped result. Running fixtures is [§4.3](#43-running-fixtures-and-the-coverage-rule); here a fixture is only read and checked for form.

**The pack is then checked as a set.** A rule id with a version already in the pack is refused, and so is a calendar name already in the pack, since one of the two sets of holidays would silently replace the other. A fixture must name a rule and version in the pack. Every version of one rule id must name the same parent, so a chain check keyed by id cannot be masked by a second version ([§3.5](#35-chaining)). A pack with no dependencies must hold every calendar its rules name and every parent they follow, and the chain check of §7.2.5 is run on it; **a pack that declares dependencies defers those two checks to import**, when the rules and calendars of the packs it depends on are known, because a partial pack is legitimate.

### 4.2 Reading the pack text

A pack is YAML text ([§4](#4-packs)). The engine turns text into the decoded document of [§4.1](#41-the-pack-document-and-its-validation) and hands it to the same validation; it opens no file, so the caller reads the file and supplies the text. The decoder is the **safe** one: it builds only mappings, lists, strings, numbers, booleans, dates (a value with a time is a date and time, which every date field refuses) and null, and can construct no object and run no code, which is the no-executable-code constraint of [§4](#4-packs) applied to the one place untrusted text first meets the system.

Two things the YAML language allows are refused because a practitioner could not read them off the page. **A key repeated within one mapping is refused**, since the usual behaviour, keeping the last, would let a second `offset` silently replace the first. **Anchors and aliases are refused**, a bare anchor as much as an alias to it, and so are merge keys (`<<`), which splice one mapping into another: they let one value stand for another elsewhere in the file, which defeats reading a rule against the statute and lets a small file expand into a very large one. Text that is not valid YAML (a mapping key that is itself a list or mapping included), that holds more than one document, or whose top level is not a mapping is refused with the position the parser reports. Every refusal is a pack error, so a caller handles one kind of failure; the contents are then validated exactly as a decoded document is.

Comments are part of YAML and are discarded by the decoder; the rule's `comment` field ([§4.1](#41-the-pack-document-and-its-validation)) is the comment that survives into the engine's reading of a pack.

### 4.3 Running fixtures and the coverage rule

A fixture (Kalends §7.7.4) is a contract only if something can check it, and a rule is trustworthy to a stranger only if its fixtures cover the cases where date arithmetic goes wrong. This section gives the engine both: a pure runner over the fixtures a pack carries, and the coverage rule that decides whether a rule may be exported. Running them against a live instance belongs to the host (Kalends REQ-DE-034); checking a pack file from the command line with the engine is [§4.5](#45-checking-a-pack-file).

**Running.** Each fixture is evaluated against the rule and version it names, on the calendar that rule names, with the fixture's anchor and facts, exactly as the engine evaluates any rule ([§3.3](#33-conditions-and-alternatives)). The result for each fixture says whether it passed and, if not, what was expected and what came out. **A failure is a result, never an exception**: a fixture whose rule is evaluated before its effective date, lacks a fact, or names a calendar nobody supplied fails with that message, so one bad fixture does not hide the others. A fixture passes only when the kind of result matches (a point, a window or a skipped result) and every date the fixture states matches; a date the fixture does not state is not compared. The calendars are those of the pack, plus any the caller supplies for a pack that declares dependencies ([§4.1](#41-the-pack-document-and-its-validation)); the caller's calendar does not replace one of the pack's of the same name.

**Coverage.** A rule version is exportable only if its fixtures cover each of the following that applies to it, and the check names every gap, by rule, version and case. A skipped fixture computes no date and covers none of them:

- **A leap day**: some computed (not skipped) fixture of the rule has 29 February as its anchor, its nominal date, its due date or its opening date. Applies to every rule.
- **A month-end anchor**: some computed fixture's anchor is the last day of its month. Applies to a rule with a month or year offset.
- **A non-working-day roll**: some fixture whose due date differs from its nominal date. Applies to a rule that rolls (its direction is not *none*) and is not a window.
- **A presumption**: some fixture that is neither skipped nor failing, so that the presumed date was in fact computed. Applies to a rule with a presumption.

A rule version with no fixture at all has every applicable gap. Coverage is judged on what a fixture states, not on what the rule would compute, because a fixture that leaves a date out says nothing about it. A fixture that fails does not count toward coverage.

### 4.4 The checksum

The manifest's `checksum` ([§4.1](#41-the-pack-document-and-its-validation)) is what lets an importer tell that the pack it holds is the pack its author published, before it reads any rule as true (Kalends §7.7.2). It detects accident and tampering with content, not a forged author: it is not a signature, and a pack that is rewritten together with its checksum passes. Provenance remains the author's name and the firm's own verification (Kalends §7.7.3).

**The checksum covers what the pack says, not how the file is laid out.** It is computed over the decoded document with the manifest's `checksum` key removed, written in one canonical form: JSON with the keys of every mapping sorted, no insignificant white space, UTF-8, a date as its ISO 8601 text, and the other values as they are. The order of a list is part of the content, so reordering rules or fixtures changes it; the order of keys, the quoting, the indentation and the YAML comments do not, because they say nothing the engine reads. A rule's `comment` field is content and is covered. A value of a kind the decoded document never holds (a number with a fraction, a date with a time of day, an object) cannot be written canonically and is refused as a pack error. A date and a string spelled alike give the same text; that is harmless, since the pack's own validation refuses a string where a date is required.

**Its form is `sha256:` followed by the 64 lower-case hexadecimal digits** of the SHA-256 of that canonical text. A checksum of another form, another algorithm or upper-case digits is refused as malformed, so that a placeholder is never mistaken for a seal.

**A pack is read verified or not verified, and the importer reads it verified.** Reading verified decodes the text as [§4.2](#42-reading-the-pack-text) does (a text whose top level is not a mapping is refused there, before any checksum is looked for), recomputes the checksum and refuses the pack unless it equals the manifest's; the error gives both, the one stated and the one computed. Checking comes before the pack is built into rules, so a pack that has been altered is refused for that and not for whatever the alteration broke. Reading not verified exists for the author, who needs the pack read to learn the checksum to write into it: a function and a small command, `kalends-pack-checksum`, give it for a pack text. ⚠️ The importer that will stage a pack (Kalends REQ-DE-029) must use the verified reading; a pack whose checksum is the placeholder of an unsealed draft is refused by it.

**Not in the engine:** the importer itself, which is the host's, a signature by the author, and the checksum of a rule on its own.

### 4.5 Checking a pack file

A pack is meant to be checked by whoever holds the file: its author before publishing it, including an author who writes rules in another language and compiles them into a pack (`krc`, [language §12.3](language.md#123-krc-check)), a practitioner reviewing a change to a rule, and a firm deciding whether to import it. None of them should need an installed Kalends to learn whether the file holds. **A command, `kalends-pack-check`, reads one pack file and says whether it holds.** It reads the pack verified ([§4.4](#44-the-checksum)), which builds every entry ([§4.1](#41-the-pack-document-and-its-validation)), checks the chains ([§3.5](#35-chaining)), runs every fixture and judges coverage ([§4.3](#43-running-fixtures-and-the-coverage-rule)). It reports every failing fixture, with its rule, version and anchor and what was expected and what came out, and every coverage gap, with its rule, version and case, not only the first. It ends with one line that counts the rule versions, the fixtures and the gaps. **It exits with status 0 only when the pack reads verified, every fixture passes and no gap remains**; it exits with 1 when the pack is refused, a fixture fails or a gap remains, and with 2 when it is misused. A pack refused while being read is reported with the loader's error, and nothing further is judged.

**It runs the engine and nothing else.** It opens only the files it is given, and reads no database, no settings and no network. It needs only the engine's library and the safe YAML decoder, so it runs wherever the engine is installed, without any application or configuration.

**A pack that declares dependencies** is checked with the files of the packs it depends on, given with `--with`: those it declares and, where they declare their own, those too. Each is read verified, and their calendars are supplied to the fixtures as [§4.3](#43-running-fixtures-and-the-coverage-rule) allows, without replacing one of the pack's own. **A calendar that a rule of the pack names, that the pack does not hold and that two of the files give differently** (weekend, holidays or closed days) is refused, so the order of `--with` never decides a date. The chain check runs on the pack's rules together with theirs once every dependency the pack declares has been given at its declared version. While one of them, or one declared further down, is not given, a check that cannot be made is left to import, as [§4.1](#41-the-pack-document-and-its-validation) says, and the report says that it was not run: that is every chain check if the missing one is declared by the pack itself, and a missing parent if it is declared further down. A cycle found is always refused. A file given with `--with` that neither the pack nor a dependency of it declares is refused, since it could stand in for a calendar the author never meant.

This is a check of a file on the engine version installed. Running a pack's fixtures against a running Kalends instance (Kalends REQ-DE-034) is a different check and is Kalends'.
## 5. Services to the host

Besides computing and reading packs, the engine gives its host the pieces it needs to keep rules one at a time. Each is pure, and the rules of when and by whom it is used stay the host's.

### 5.1 One entry at a time

A host may keep a rule version, an office calendar or a known-good case entered on its own rather than in a pack (Kalends §7.6.7). **`load_entry`** reads the YAML text of one entry with the safe decoder of [§4.2](#42-reading-the-pack-text), with every refusal it makes, requires a mapping whose keys are text, and returns it with its dates written as ISO text, ready to store. A value with a time is refused where a date is wanted when the entry is built. **`parse_rule`**, **`parse_calendar`** and **`parse_case`** build a stored entry into the engine's value, with every refusal a pack entry receives ([§4.1](#41-the-pack-document-and-its-validation)). No manifest, checksum or fixture is read.

### 5.2 Known-good cases

A **case** is a statement about the law on a day, not about a version (Kalends §7.6.5). It names a rule key, an anchor date, the facts and what is expected: the shape of a fixture ([§4.1](#41-the-pack-document-and-its-validation)) without the version, so that it can judge a version that does not exist yet. **`judge_case`** evaluates a case under a given rule version and calendar and returns why the result differs from what the case expects, or nothing if it matches, by the comparison of [§4.3](#43-running-fixtures-and-the-coverage-rule): the kind of result and every date the case states. A refusal of the engine, a missing fact or an absent calendar is a reason, never an exception. Which cases apply to a version, who approves them and what their failure blocks are the host's.

### 5.3 Lengthening a period

A host may let a firm depart from a rule for one matter (Kalends §7.6.4). **`Rule.with_amount`** gives the rule with the amount of its offset replaced, and nothing else: the unit, the end-of-month convention, the anchor, the presumption, the rolling and the calendar stay the rule's, so the departure cannot change which date arithmetic applies. **It cannot shorten the period**: the replacement must be a whole number of the sign of the rule's amount and of a greater magnitude, and an amount that is equal, shorter or of the other sign is refused.

### 5.4 Facts as data

The facts a computation used are given back as plain data (attributes, acts done and other named dates) and read back from it, so a host can store them with the deadline they produced and replay the computation ([§2](#2-principles)). Reading back refuses anything that writing does not give: a name, an attribute value or an act that is not text is an error, never converted to text.

## 6. Versions and compatibility

The engine's version is the `version` of [`engine/pyproject.toml`](../engine/pyproject.toml). It changes in a pull request of its own, and a release is a tag, `engine-v<version>`, on `main`.

- **A host pins an exact commit**, never a branch or a version range, so it is never upgraded by a pull. Kalends pins one in its lock file (Kalends D253).
- **A change that can change a result is a decision.** Any change after which a pack accepted before gives another date, another kind of result, a skip where there was none or a refusal where there was none, is recorded in [`decisions.md`](decisions.md), written into this file first, and released as a new minor version while the version is below 1. A host moves its pin to such a version only through its own review: Kalends runs its own tests of the engine against the new commit and, when one of its requirements changes, changes its specification first.
- **Pack format 1 is not changed.** A new format is a new number, read beside the old one; the engine keeps reading format 1 packs as it did.
- Refactoring that changes no result needs no decision; the test suite and the fixtures of the packs in this repository must still pass.

## 7. Where each section came from

The text of sections 2 to 4 moved from the Kalends specification, where the decisions that shaped it are recorded. Those decisions stay valid and are not repeated here; a change to what they decided is now a decision of this repository.

| Here | Kalends section | Kalends decisions |
|---|---|---|
| [§2](#2-principles) | §15.3 Rules engine implementation | D43 (layout) |
| [§3](#3-rules) | §7.2 Rule definition | D55 |
| [§3.1](#31-structure-and-computation) | §7.2.1 Structure and computation | D56 |
| [§3.2](#32-presumed-receipt) | §7.2.2 Presumed receipt | D57 |
| [§3.3](#33-conditions-and-alternatives) | §7.2.3 Conditions and alternatives | D58 |
| [§3.4](#34-windows) | §7.2.4 Windows | D59 |
| [§3.5](#35-chaining) | §7.2.5 Chaining | D60 |
| [§3.6](#36-the-when-expression) | §7.2.6 The when expression | D91 |
| [§4](#4-packs) | §7.7.1 Rule pack format, §7.7.4 Fixtures as the contract (in summary; both stay in Kalends) | D1 |
| [§4.1](#41-the-pack-document-and-its-validation) | §7.7.6 The pack document and its validation | D61 |
| [§4.2](#42-reading-the-pack-text) | §7.7.7 Reading the pack text | D62 |
| [§4.3](#43-running-fixtures-and-the-coverage-rule) | §7.7.8 Running fixtures and the coverage rule | D63 |
| [§4.4](#44-the-checksum) | §7.7.9 The checksum | D90 |
| [§4.5](#45-checking-a-pack-file) | §7.7.10 Checking a pack file | D249 |
| [§5](#5-services-to-the-host) | §7.6.4, §7.6.5, §7.6.7 (the engine's part only) | D70, D71, D121 |

The Kalends requirements these sections satisfy (REQ-AR-003 to 009 and REQ-DE-001 to 008, 025 to 028, 033, 044 to 058, 077, 080, 081, 098 to 103, 122 and 131) keep their numbers in Kalends, where they are tested against the pinned engine. The tests in [`engine/tests/`](../engine/tests/) cite both the section of this file and, where there is one, the Kalends requirement.
