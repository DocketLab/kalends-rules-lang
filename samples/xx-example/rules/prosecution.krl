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

rule xx.demand "Demand for examination"
  on report_transmitted from priority_date
  due 22 months after, clamp
    or 3 months after report_date, clamp
    whichever is later
  criticality fatal
  not extendable
  citation "XX Patent Act, section 40"
  verification "Fictional rule. Nothing to verify."

  version 1 effective 2010-01-01
    examples
      2023-01-31 given date report_date 2024-09-10 -> nominal 2024-12-10, due 2024-12-10
        note "The report date governs"
      2023-01-31 given date report_date 2024-06-01 -> nominal 2024-11-30, due 2024-12-02
        note "The priority date governs; 31 + 22 months clamps to 30 November, a Saturday"
      2022-04-29 given date report_date 2023-06-01 -> nominal 2024-02-29, due 2024-02-29
