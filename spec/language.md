# The Kalends rules language

> Normative. This file is the ground truth for what the language accepts and what the compiler produces. A change of behaviour changes this file first ([`AGENTS.md`](../AGENTS.md)).
>
> Status: **draft 1**, implemented by krc 0.1.0 (`krc compile`, `krc fmt`, `krc check`).

## 1. Purpose

Kalends computes patent deadlines from **rule packs**: YAML files whose shape is fixed by the engine specification ([engine §4.1](engine.md#41-the-pack-document-and-its-validation), format version 1). The engine lives in this repository ([`engine/`](../engine/)), and Kalends computes with it. That format is explicit on purpose: every rule states every field, there are no defaults, and YAML's own shortcuts (anchors, aliases, merge keys) are refused. This is right for the file a firm receives and checks, and it is laborious for the practitioner who writes three hundred rules.

The Kalends rules language is what the practitioner writes instead. A **compiler**, `krc`, turns a directory of rule sources into one rule pack. The pack is the only thing Kalends ever reads.

```
  pack directory (.krl files)  ──krc compile──▶  pack YAML (format 1, checksummed)  ──▶  the engine (engine/)
  written by practitioners                       the contract                             used by Kalends and krc check
```

## 2. Principles

These come before any feature and decide every case this file does not foresee.

1. **The pack format is the contract.** The language adds nothing the pack cannot hold and the engine does not trust it: everything the compiler writes is validated again when the engine reads the pack. A rule the pack format cannot express cannot be written in the language.
2. **It reads like the law.** Practitioners write and review the sources. A clause is a short English phrase that can be checked against the statute without knowing the pack format ("due 4 months after, clamp"; "whichever is later"; "unless done response_filed").
3. **Legal choices are never defaulted.** The end-of-month convention, the counting of a presumption, the criticality, whether a period is extendable, the citation and the verification note are written on each rule. The only values a file may share are administrative ones ([§7](#7-defaults)). A rule that leaves out a legal choice is refused, never completed.
4. **The compiler computes no deadline.** It contains no deadline arithmetic, so there is never a second implementation that could disagree with the engine. Its only date operations are checking that a date exists and listing the days of a holiday range ([§6](#6-calendars)). Expected dates in examples are written by people; they are never generated from any engine's output, since a fixture copied from the engine tests the engine against itself.
5. **The real engine is the judge.** `krc check` hands the compiled pack to the engine's pack check ([§12.3](#123-krc-check)), the same engine Kalends computes with. What the compiler checks itself ([§11](#11-what-the-compiler-checks)) exists to give an early, plain error at the line that caused it, not to replace that judgement.
6. **No code, no macros.** The language has no loops, no functions, no includes of anything but other rule sources, and no way to compute a value. Sharing is limited to `defaults` blocks and to calendars and rules named by their name.
7. **The output is deterministic.** The same sources give the same pack, byte for byte, whatever the order of files on disk or the machine that compiles them.

## 3. Files and the pack directory

A pack is a **directory**. It holds exactly one `pack.krl`, which describes the pack ([§5](#5-the-pack-file)), and any number of other `.krl` files, in any sub-directories, which hold `defaults`, `calendar` and `rule` blocks. The compiler reads every `.krl` file under the directory, in byte order of their paths relative to it. A file with another extension is ignored, and a `.krl` file that cannot be read is an error.

A suggested layout, which the compiler does not require:

```
packs/xx-example/
  pack.krl
  calendars/example-office.krl
  rules/office-actions.krl
  rules/divisionals.krl
```

The position of a block in a file, or of a file in the directory, never changes the compiled pack ([§10](#10-the-compiled-pack)). Moving a rule from one file to another changes only the source references in the pack's YAML comments.

## 4. Lexical rules

- **Text** is UTF-8 with line feeds. A carriage return, a tab, a byte-order mark, any control character and the Unicode line and paragraph separators (U+2028, U+2029) are refused anywhere in a file: each is invisible or ambiguous on the page, and YAML reads some of them as line breaks.
- **Indentation** is made of spaces, in steps of two, and gives the structure: a block's clauses are indented one step deeper than the line that opens it. An indentation that is not a multiple of two, or that goes more than one step deeper than the line before, is refused.
- **Comments** start with `#` outside a string and run to the end of the line. They are for the people reading the source and are not compiled. Text meant to reach the pack goes in a `note` ([§8.12](#812-title-and-note)).
- **Keywords** are lower case and fixed. An unknown keyword is refused with the list of keywords allowed at that point; it is never ignored.
- **Fact names** (triggers, anchors, dates, acts, attributes, events) are lower-case letters, digits and underscores, starting with a letter: `notification_date`, `response_filed`. These are the names the `when` expression of Kalends can read, so the same name works in both.
- **Rule ids** are one or more segments of lower-case letters, digits, `_` and `-`, joined by `.`: `xx.oa.response`.
- **Other names** (profiles, calendars, jurisdictions, packs, licences, versions) are letters, digits, `_`, `-` and `.`, starting with a letter or a digit: `XX-national`, `EXAMPLE`, `CC-BY-4.0`, `0.3.0`.
- **Strings** are written in double quotes on one line. Inside, `\"` is a double quote and `\\` a backslash; any other backslash is refused. A clause that takes a string may continue on the following lines, each more indented and holding one more string: the strings are joined with a single space, so a long citation can be wrapped without changing it.
- **Dates** are written `YYYY-MM-DD` and must exist: `2023-02-29` is refused.
- **Whole numbers** are written in decimal digits, without a sign. Direction is always a word (`after`, `before`), never a minus sign.

## 5. The pack file

`pack.krl` holds one `pack` block and nothing else:

```
pack xx-example
  version 0.1.0
  format 1
  jurisdictions XX
  author "DocketLab"
  licence CC-BY-4.0
  published 2026-12-19
  depends on xx-calendars 1.0.0
  changelog
    0.1.0 "First draft. INDICATIVE, not verified by a practitioner."
```

| Clause | Pack field | Required |
|---|---|---|
| `pack <name>` | `manifest.name` | yes |
| `version <name>` | `manifest.version` (text) | yes |
| `format <n>` | `manifest.format_version` | yes; the compiler supports format **1** and refuses any other ([§10.1](#101-format-version)) |
| `jurisdictions <name>, …` | `manifest.jurisdictions` | yes, at least one |
| `author "<text>"` | `manifest.author` | yes |
| `licence <name>` | `manifest.licence` | yes |
| `published <date>` | `manifest.published` | yes |
| `depends on <pack> <version>` (repeatable) | `manifest.dependencies` | no; none means an empty list |
| `changelog` followed by `<version> "<text>"` lines | `changelog` | yes, at least one entry |

The checksum is never written by hand: the compiler computes it ([§10.4](#104-the-checksum)).

## 6. Calendars

A calendar is the office calendar a rule rolls against. It is a block of its own and is named by the rules that use it.

```
calendar EXAMPLE
  weekend saturday, sunday
  holidays
    2024-01-01 "New Year's Day"
    2024-05-01 "Labour Day"
    2024-12-24 to 2024-12-26 "Winter holidays"
  closures
    2024-03-11 to 2024-03-12 "Office closed: power failure"
  note "Fictional office, for examples only."
```

| Clause | Pack field | Required |
|---|---|---|
| `calendar <name>` | `name` | yes |
| `weekend <day>, …` or `no weekend` | `weekend` (0 is Monday) | yes; days are `monday` to `sunday` |
| `holidays` followed by date lines, or `no holidays` | `holidays` | yes |
| `closures` followed by range lines, or `no closures` | `closures` | yes |
| `note "<text>"` | `comment` | no |

An empty list is a statement and is written as one (`no holidays`); leaving the clause out is refused, as the pack refuses an absent section.

A **holiday line** is a date, or a range `<date> to <date>`, followed by an optional label. A range stands for every day from the first to the last, both included, and is compiled into one entry per day; this is the only date arithmetic the compiler performs. A range is at most 366 days long: a longer one is almost certainly a typing error in a year. Labels are not part of the pack format: they are written as YAML comments beside the dates and do not change the checksum. A date listed twice is refused.

A **closure line** is `<date> to <date>` and a reason, which is required: a closure moves deadlines, and the firm must be able to see why. The last day must not be before the first.

Holidays and closures change every year. A new calendar version is a new pack version; the language has no versions of calendars, because the pack format has none.

## 7. Defaults

A file may open with one `defaults` block, before any rule. It gives values that every rule **of that file** takes unless the rule, or one of its versions, states the clause itself. Defaults never reach another file, so a rule can always be read in full within the file that holds it.

```
defaults
  profiles XX-national, XX-pct-national
  calendar EXAMPLE
  roll forward
  responsible attorney
  remind 30, 14, 7 days before
```

Only these five clauses may appear in `defaults`: `profiles`, `calendar`, `roll`, `responsible` and `remind`. They describe where a rule applies and how the firm is warned; they do not change what the law counts.

**Every other clause is refused in `defaults`**, with an error that says why. That covers the period and its end-of-month convention, the presumption and its counting, the alternatives, criticality, extendability, conditions, the citation and the verification note: these are legal choices and are written on each rule ([§2](#2-principles), principle 3).

## 8. Rules

A rule block names the rule, states its clauses, and lists its versions. Each version gives its effective date and its examples, and may replace clauses ([§9](#9-versions)).

The rules below concern a **fictional office**, *XX*, invented for this document. Every figure in them is made up. Real rules come from a verified pack, never from this file.

```
defaults
  profiles XX-national
  calendar EXAMPLE
  roll forward
  responsible attorney
  remind 30, 14, 7 days before

rule xx.oa.response "Response to an office action"
  on office_action_mailed from notification_date
  receipt presumed 15 calendar days later
  due 4 months after, clamp
  criticality fatal
  extendable
  unless done response_filed
  citation "XX Patent Regulations, rule 12(1)"
  verification "Fictional rule. Nothing to verify."

  version 1 effective 2010-01-01
    examples
      2024-01-16 -> nominal 2024-05-31, due 2024-05-31
      2024-01-31 -> nominal 2024-06-15, due 2024-06-17
        note "Month-end anchor; the nominal date is a Saturday"
      2024-02-29 -> nominal 2024-07-15, due 2024-07-15
      2024-03-01 given done response_filed -> skipped
```

### 8.1 Clauses

| Clause | Pack field | Required | May be a default |
|---|---|---|---|
| `rule <id> ["<title>"]` | `id`; title into `comment` | yes | — |
| `profiles <name>, …` | `profiles` | yes, at least one | yes |
| `on <trigger> from <anchor>` | `trigger`, `anchor` | yes | no |
| `receipt presumed <n> calendar\|working days later` | `presumption` | no | no |
| `due …` or `opens …` (the period) | `offset`, and `window` for `opens` | exactly one of them | no |
| `or …` lines and `whichever is later` | `alternatives` | no | no |
| `closes on <event>` or `open until closed` | `window.event` | with `opens` only, exactly one | no |
| `roll forward\|backward` or `no roll` | `rolling` | yes | yes |
| `calendar <name>` | `calendar` | yes | yes |
| `responsible attorney\|paralegal\|team member` | `responsible` | yes | yes |
| `remind <n>, … days before` or `no reminders` | `reminder_offsets` | yes | yes |
| `criticality fatal\|important\|routine` | `criticality` | yes | no |
| `extendable` or `not extendable` | `extendable` | yes | no |
| `only if <attribute> is <value>` | `requires` | no | no |
| `unless done <act>` | `unless_done` | no | no |
| `when <expression>` | `when` | no | no |
| `starts when <rule id> is completed` | `parent` | no | no |
| `citation "<text>"` | `citation` | yes | no |
| `verification "<text>"` | `verification_note` | yes | no |
| `note "<text>"` | `comment` | no | no |
| `version <n> effective <date>` | `version`, `effective` | at least one | — |

A clause stated twice in one block is refused: a second `due` must not silently replace the first. A clause that a version replaces is the exception ([§9](#9-versions)).

### 8.2 Trigger and anchor

`on office_action_mailed from notification_date` says which event starts the clock (the trigger) and which date the period counts from (the anchor).

### 8.3 The period

```
due <n> day|days after|before
due <n> month|months|year|years after|before, clamp|overflow|end of month
```

`after` counts forward from the anchor, or from the presumed receipt ([§8.4](#84-presumed-receipt)); `before` counts back and compiles to a negative amount. `due 0 days after` is the anchor itself.

**A month or year period states its end-of-month convention on the same line**, and a day period states none. The three conventions are those of the engine ([engine §3](engine.md#3-rules)):

- `clamp` keeps the anchor's day; when the target month is too short, it takes that month's last day (31 January + 1 month is 28 or 29 February).
- `overflow` keeps the anchor's day and carries the excess into the next month (31 January + 1 month is 3 or 2 March).
- `end of month` takes the last day of the target month, whatever the anchor's day.

A month period without a convention is refused with an error that lists the three and explains that they can give different dates. There is no default and none can be declared, in `defaults` or anywhere else.

### 8.4 Presumed receipt

`receipt presumed 15 calendar days later` or `receipt presumed 10 working days later`: the period then runs from the presumed date of receipt instead of the anchor. The number is at least 1, and the counting word (`calendar` or `working`) is required.

### 8.5 Whichever is later

```
rule xx.demand "Demand for examination"
  on report_transmitted from priority_date
  due 22 months after, clamp
    or 3 months after report_date, clamp
    whichever is later
  ...
```

Each `or` line is an alternative: a period counted from another named date. The lines sit under the `due` (or `opens`) line, and **the group must end with the line `whichever is later`**: the rule then reads as the law states it, and an `or` without that line is refused rather than guessed at. Alternatives must name dates that differ from each other and from the anchor. A presumption applies to the main anchor only, as in Kalends.

### 8.6 Windows

```
rule xx.divisional "Divisional filing window"
  on application_filed from filing_date
  opens 0 days after
  closes on grant_or_refusal
  criticality important
  not extendable
  ...
```

`opens` instead of `due` makes the rule a window, which opens on a date and has no due date. `closes on <event>` names the event that closes it; `open until closed` says that only a person closes it. Exactly one of the two is required. The event must differ from the rule's anchors.

The engine still requires a rolling direction and a calendar for a window, though it never rolls the opening date. A window rule takes them from the file's defaults like any other rule.

### 8.7 Rolling, calendar and responsibility

- `roll forward`, `roll backward`, `no roll`: how a due date on a non-working day moves.
- `calendar EXAMPLE`: the office calendar that is rolled against. It must be in the pack or in a pack named under `depends on`.
- `responsible attorney`, `responsible paralegal`, `responsible team member`: these compile to `responsible_attorney`, `responsible_paralegal` and `team_member`.

### 8.8 Reminders

`remind 30, 14, 7 days before` gives the reminder offsets in days before the due date: whole numbers, zero or more, none repeated. `no reminders` is an explicit empty list.

### 8.9 Criticality and extension

`criticality fatal`, `criticality important` or `criticality routine`; `extendable` or `not extendable`. Both are required on every rule.

### 8.10 Conditions

- `only if entity_size is small`: the rule applies only when the attribute has that value. The value is a fact name or a quoted string. Several `only if` lines, or one joined with `and` (`only if entity_size is small and language is "fr"`), require all of them. An attribute named twice is refused.
- `unless done response_filed`: the rule does not apply once the act is recorded as done.
- `when <expression>`: the rest of the line is the engine's `when` expression ([engine §3.6](engine.md#36-the-when-expression)), copied unchanged. The compiler checks only its length, at most 500 characters; the expression itself is judged by the engine during `krc check`. As in Kalends, `when` is for what `only if` and `unless done` cannot state, and a condition they can state is written with them.

### 8.11 Chaining

`starts when xx.oa.response is completed` makes the rule a successor: its anchor is the date on which a deadline of that rule was completed. The rule named must be in the pack or in a pack it depends on. Every version of a rule names the same parent, a rule cannot be its own parent, and a cycle is refused (Kalends §7.2.5).

### 8.12 Title and note

The quoted title after `rule <id>` and the text of a `note` clause are compiled into the rule's `comment`, the field that a practitioner reads in the pack. The comment is the title, then a blank line, then the note. With neither, no `comment` is written. The comment is part of the checksum.

## 9. Versions

A rule lists its versions, each opened by `version <n> effective <date>`. A rule has at least one version. Versions are numbered 1, 2, 3 in order, without gaps, and their effective dates strictly increase. Kalends requires this of the versions it stores, so the compiler refuses a pack that breaks it rather than letting the import refuse it.

**A version inherits the rule's clauses and may replace any of them.** A clause stated in a version block replaces the rule-level clause of the same kind **as a whole**: a `due` line in a version replaces the rule's `due` line together with its `or` lines and its `whichever is later`, and one `only if` line in a version replaces all of the rule's `only if` lines. Nothing is merged inside a clause. A period stated in a version therefore states its convention again, because the convention is part of the `due` line.

```
rule xx.oa.response "Response to an office action"
  on office_action_mailed from notification_date
  receipt presumed 15 calendar days later
  due 4 months after, clamp
  ...
  version 1 effective 2010-01-01
    examples
      ...
  version 2 effective 2024-07-01
    due 3 months after, clamp
    citation "XX Patent Regulations, rule 12(1), as amended in 2024"
    examples
      ...
```

Every version compiles to a complete, separate rule entry in the pack, with every field written out.

## 10. The compiled pack

### 10.1 Format version

The compiler supports pack format **1** and refuses a `pack.krl` that names another. When the engine defines a new format ([engine §6](engine.md#6-versions-and-compatibility)), support for it is added here first (spec, then code), and the compiler keeps writing format 1 for every pack that asks for it.

### 10.2 Writing the YAML

The compiled pack is a YAML document that the engine's loader accepts ([engine §4.1, §4.2](engine.md#41-the-pack-document-and-its-validation)), written always in the same way:

- The sections come in the order `manifest`, `rules`, `calendars`, `fixtures`, `changelog`. Every section is present, an empty one as `[]`. The keys of each entry come in a fixed order, the order in which the engine specification introduces them:
  - manifest: `name`, `version`, `jurisdictions`, `format_version`, `author`, `licence`, `published`, `checksum`, `dependencies` (each `pack`, `version`);
  - rule: `id`, `profiles`, `version`, `effective`, `trigger`, `anchor`, `offset` (`amount`, `unit`, `convention`), `rolling`, `calendar`, `responsible`, `criticality`, `reminder_offsets`, `extendable`, `citation`, `verification_note`, then those present of `presumption` (`days`, `counting`), `requires`, `unless_done`, `alternatives` (each `anchor`, `offset`), `window` (`event`), `parent`, `when`, and last `comment`;
  - calendar: `name`, `weekend`, `holidays`, `closures` (each `first`, `last`, `reason`), `comment`;
  - fixture: `rule`, `version`, `anchor`, `facts` (`attributes`, `acts_done`, `dates`, each only when not empty, and `facts` only when one is), `expected`, `comment`;
  - changelog entry: `version`, `note`.
- **Rules** are sorted by id, then version. **Calendars** are sorted by name. **Fixtures** are sorted by rule id, then version, then in the order the examples are written. The **changelog** keeps its written order. The position of a block in the sources never decides the order.
- Every text value is written in double quotes, escaped as JSON escapes it. Dates are written bare, so that YAML reads them as dates. Whole numbers and booleans are bare. There are no anchors, aliases, merge keys, tags or flow mappings.
- YAML comments, which the loader discards and the checksum does not cover, give a header saying that the file is generated and must not be edited, the `krc` version, and before each rule, calendar and fixture the source file and line it came from. Holiday labels are written the same way.

### 10.3 Examples become fixtures

An example line under a version compiles to a fixture of that rule and version:

```
<anchor date> [given <fact>, …] -> <expected>
  [note "<text>"]
```

- **Facts**: `<attribute> is <value>` (attributes), `done <act>` (acts done), `date <name> <date>` (other dates). They compile to the fixture's `facts`.
- **Expected**: `nominal <date>, due <date>` for a period; `opens <date>` or `opens <date>, closes <date>` for a window; `skipped` for a rule that does not apply.
- `->` and `→` are the same arrow. A long example may continue on the next line, indented one step deeper. A `note` on the next line becomes the fixture's `comment`.

An example states what kind of result its rule gives: a period's example states `nominal` and `due`, a window's states `opens`, and either may be `skipped`. An example of the wrong kind is refused, since it could never pass. Within one example, an attribute, an act or a date is named once.

The expected dates are the author's statement of the law, checked by hand against the statute. The compiler never fills one in.

### 10.4 The checksum

The compiler writes `manifest.checksum` as [engine §4.4](engine.md#44-the-checksum) defines it: `sha256:` followed by the 64 lower-case hexadecimal digits of the SHA-256 of the pack document **without** the manifest's `checksum` key, written as canonical JSON. In that JSON, the keys of every mapping are sorted by code point, there is no white space between tokens, the text is UTF-8 and non-ASCII characters are written as themselves, and dates are written as their ISO 8601 text. This is what Python's `json.dumps(…, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` produces. The test suite holds packs whose checksums were computed by the engine (`kalends-pack-checksum`), and the compiler must reproduce them exactly.

## 11. What the compiler checks

The compiler refuses a pack, and writes nothing, on any error. It refuses:

- anything [§4](#4-lexical-rules) to [§10](#10-the-compiled-pack) refuse;
- what the engine refuses when a rule is built and that can be seen without computing a date: a required field missing, a value outside a closed set, a period and convention that do not match, a repeated reminder offset, anchors that are not distinct, a window whose event is one of its anchors, a rule that is its own parent;
- what the pack refuses as a set: a rule id and version stated twice, an example for a version that does not exist, versions of one rule naming different parents;
- for a pack with no `depends on`: a calendar or parent rule that the pack does not hold, and a cycle of parents. A pack with dependencies leaves these checks to `krc check` and to the import, as the engine does;
- **coverage** ([engine §4.3](engine.md#43-running-fixtures-and-the-coverage-rule)), judged on what the examples state. A `skipped` example computes no date and counts toward none of what follows. Each version of a rule needs an example that states 29 February as its anchor, nominal, due or opening date; a rule with a month or year period needs an example whose anchor is the last day of its month; a rule that rolls and is not a window needs an example whose due date differs from its nominal date; a rule with a presumption needs an example that is not skipped. A gap is an error unless `--allow-gaps` is given, which makes it a warning, for drafts. Whether an example actually *passes* is for `krc check`.

**Error messages are written for the practitioner.** Each one gives the file, line and column, says what is wrong in plain words, and says what to write instead (for example: "a period in months needs an end-of-month convention: add `, clamp`, `, overflow` or `, end of month`, which can give different dates"). The compiler reports every error it finds, not only the first.

## 12. The command line

### 12.1 `krc compile`

`krc compile <pack directory> -o <file>` writes the compiled pack. It replaces `<file>` only once the whole pack has compiled, so a refused compile leaves the previous file as it was. `krc compile --check <pack directory> -o <file>` compiles in memory and exits with status 1 if `<file>` differs from the result in any byte. This is how a repository of rules checks in CI that the committed pack matches its sources.

### 12.2 `krc fmt`

`krc fmt <path>…` rewrites `.krl` files in one canonical layout. A path may be a file or a directory, in which every `.krl` file under it is formatted. **Formatting never changes what the compiler reads**: the compiled pack is the same before and after, apart from the source line numbers in its YAML comments. The layout is:

- each line indented by two spaces per level, without trailing spaces;
- one space between words, none before a comma and one after it, and the arrow of an example written `->`;
- a comment on its own line indented like the line that follows it, and a comment at the end of a line separated from it by two spaces; the text of a comment is kept as written;
- at most one blank line in a row, exactly one before each top-level block (and before the comment lines that lead it), none at the start or the end of the file, and a single line feed at the end;
- the text of a `citation`, `verification` or `note` re-wrapped to lines of at most 100 characters where it can be, split only at spaces, so that the joined text is unchanged ([§4](#4-lexical-rules)); a text whose lines carry comments is left as written;
- a `when` expression kept exactly as written.

`krc fmt` leaves untouched, and reports, a file that breaks the lexical rules of [§4](#4-lexical-rules), since it cannot be sure what such a file means. `krc fmt --check` changes no file and exits with status 1 when a file is not in the canonical layout, naming it.

### 12.3 `krc check`

`krc check <pack directory> --runner <command>` compiles the pack to a temporary file named after the pack and runs `<command> <file>`. It shows what the runner prints, exits with the runner's status, and removes the temporary file. The runner may also be given in the environment variable `KRC_RUNNER`; `--runner` wins over it. The command is split into words at spaces and run directly, without a shell, with the pack file as its last argument. Arguments the runner needs, such as the packs a pack depends on, are written into the command. **Without a runner, `krc check` fails** and says that no runner is configured. A pack the compiler refuses is reported as `krc compile` reports it, and the runner is not run. `krc check` never reports success on its own judgement alone.

The runner is the engine's pack check, `kalends-pack-check` ([engine §4.5](engine.md#45-checking-a-pack-file)), from this repository's [`engine/`](../engine/) ([D-11](decisions.md)):

```
krc check packs/xx-example --runner "uv run --project <this repository>/engine kalends-pack-check"
krc check packs/xx-example --runner "kalends-pack-check --with dist/xx-calendars.yaml"
```

The second form needs the engine installed where the command runs, for example in a virtual environment that is active. `krc` runs no Python itself and has no default runner: which engine judges the pack is always written in the command.

It reads the pack verified, builds every rule, checks the chains, runs every fixture and judges coverage on the results. The interface between the two tools is the pack file and the exit status, nothing else.

### 12.4 Exit status

`0` means success, `1` that the sources or the pack were refused, and `2` that the command was misused (an unknown option, a missing argument).

## 13. Not in this draft

- A reverse direction, from a pack YAML to `.krl` sources, so that packs from other firms can be read in the language.
- An `explain` command that prints a rule in full English sentences.
- Defaults shared across files, and declaring an end-of-month convention once for a file. Both are refused for now on purpose ([D-4](decisions.md)).
- Keywords in languages other than English.
