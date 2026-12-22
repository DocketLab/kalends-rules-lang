//! Calendar dates. The compiler computes no deadline (spec §2, principle 4): this module only
//! checks that a date exists, lists the days of a holiday range, and answers the two questions
//! the coverage rule asks of a stated date (spec §11).

use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Date {
    year: u16,
    month: u8,
    day: u8,
}

fn is_leap_year(year: u16) -> bool {
    (year % 4 == 0 && year % 100 != 0) || year % 400 == 0
}

fn days_in_month(year: u16, month: u8) -> u8 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        _ if is_leap_year(year) => 29,
        _ => 28,
    }
}

/// Whether a word has the shape of a date, `YYYY-MM-DD`, whether or not the date exists.
pub fn looks_like_date(text: &str) -> bool {
    let b = text.as_bytes();
    b.len() == 10
        && b[4] == b'-'
        && b[7] == b'-'
        && b.iter().enumerate().all(|(i, c)| i == 4 || i == 7 || c.is_ascii_digit())
}

impl Date {
    /// Reads `YYYY-MM-DD`; `None` if the text has another shape or names a day that does not exist.
    /// Years run from 1 to 9999, the range Kalends reads.
    pub fn parse(text: &str) -> Option<Date> {
        if !looks_like_date(text) {
            return None;
        }
        let year: u16 = text[0..4].parse().ok()?;
        let month: u8 = text[5..7].parse().ok()?;
        let day: u8 = text[8..10].parse().ok()?;
        if year == 0 || !(1..=12).contains(&month) || day == 0 || day > days_in_month(year, month) {
            return None;
        }
        Some(Date { year, month, day })
    }

    pub fn is_leap_day(self) -> bool {
        self.month == 2 && self.day == 29
    }

    pub fn is_last_of_month(self) -> bool {
        self.day == days_in_month(self.year, self.month)
    }

    /// The next day, or `None` after 9999-12-31.
    pub fn next(self) -> Option<Date> {
        if self.day < days_in_month(self.year, self.month) {
            Some(Date { day: self.day + 1, ..self })
        } else if self.month < 12 {
            Some(Date { month: self.month + 1, day: 1, ..self })
        } else if self.year < 9999 {
            Some(Date { year: self.year + 1, month: 1, day: 1 })
        } else {
            None
        }
    }
}

impl fmt::Display for Date {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:04}-{:02}-{:02}", self.year, self.month, self.day)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn d(text: &str) -> Date {
        Date::parse(text).unwrap()
    }

    #[test]
    fn parses_only_existing_days() {
        // spec §4: dates must exist
        assert_eq!(d("2024-02-29").to_string(), "2024-02-29");
        assert!(Date::parse("2023-02-29").is_none());
        assert!(Date::parse("1900-02-29").is_none());
        assert!(Date::parse("2000-02-29").is_some());
        assert!(Date::parse("2024-04-31").is_none());
        assert!(Date::parse("2024-13-01").is_none());
        assert!(Date::parse("0000-01-01").is_none());
        assert!(Date::parse("2024-1-01").is_none());
        assert!(Date::parse("2024-01-01x").is_none());
    }

    #[test]
    fn answers_the_coverage_questions() {
        // spec §11, coverage
        assert!(d("2024-02-29").is_leap_day());
        assert!(!d("2024-02-28").is_leap_day());
        assert!(d("2023-02-28").is_last_of_month());
        assert!(!d("2024-02-28").is_last_of_month());
        assert!(d("2024-04-30").is_last_of_month());
    }

    #[test]
    fn steps_over_month_and_year_ends() {
        // spec §6: ranges are listed day by day
        assert_eq!(d("2024-02-28").next(), Some(d("2024-02-29")));
        assert_eq!(d("2024-02-29").next(), Some(d("2024-03-01")));
        assert_eq!(d("2024-12-31").next(), Some(d("2025-01-01")));
        assert_eq!(d("9999-12-31").next(), None);
    }
}
