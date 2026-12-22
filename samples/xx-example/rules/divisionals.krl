defaults
  profiles XX-national
  calendar EXAMPLE
  roll forward
  responsible attorney
  remind 60, 30 days before

rule xx.divisional "Divisional filing window"
  on application_filed from filing_date
  opens 0 days after
  closes on grant_or_refusal
  criticality important
  not extendable
  citation "XX Patent Act, section 25"
  verification "Fictional rule. Nothing to verify."

  version 1 effective 2010-01-01
    examples
      2024-03-15 given date grant_or_refusal 2025-06-02 -> opens 2024-03-15, closes 2025-06-02
      2024-02-29 -> opens 2024-02-29
