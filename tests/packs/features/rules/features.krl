# Fictional rules for the fictional office XX. The expected dates were worked out by hand.
# This file is deliberately not in the canonical layout (a wrapped citation, a `→` arrow), so that
# the compiler is tested on both; `krc fmt` would change it.
defaults
  profiles XX-national, XX-pct-national
  calendar EXAMPLE
  roll forward
  responsible paralegal
  no reminders

rule xx.base "Base period"
  on application_filed from filing_date
  due 10 days after
  criticality routine
  extendable
  only if entity_size is small
  only if language is "fr"
  citation "XX Rules, rule 1,"
    "as published in the Official Journal"
  verification "Fictional rule. Nothing to verify."
  note "Two versions: the second lengthens the period and adds a condition."

  version 1 effective 2010-01-01
    examples
      2024-02-19 given entity_size is small, language is "fr" -> nominal 2024-02-29, due 2024-02-29
      2024-03-01 given entity_size is small, language is "fr"
        -> nominal 2024-03-11, due 2024-03-13
        note "The office is closed on 11 and 12 March"
      2024-03-01 given entity_size is large, language is "fr" -> skipped
  version 2 effective 2020-01-01
    due 20 days after
    when attributes.route in ['direct', 'pct']
    examples
      2024-02-09 given entity_size is small, language is "fr", route is direct -> nominal 2024-02-29, due 2024-02-29
      2024-04-11 given entity_size is small, language is "fr", route is pct → nominal 2024-05-01, due 2024-05-02
      2024-04-11 given entity_size is small, language is "fr", route is other -> skipped

rule xx.reply "Reply after the base period"
  on response_filed from completion_date
  due 2 months after, end of month
  starts when xx.base is completed
  criticality important
  not extendable
  citation "XX Rules, rule 7"
  verification "Fictional rule. Nothing to verify."

  version 1 effective 2010-01-01
    examples
      2024-01-31 -> nominal 2024-03-31, due 2024-04-01
      2023-12-29 -> nominal 2024-02-29, due 2024-02-29

rule xx.watch "Watch period after grant"
  on grant_published from grant_date
  opens 9 months after, overflow
  open until closed
  criticality routine
  not extendable
  citation "XX Patent Act, section 60"
  verification "Fictional rule. Nothing to verify."

  version 1 effective 2010-01-01
    examples
      2023-05-31 -> opens 2024-03-02
      2023-05-29 -> opens 2024-02-29
