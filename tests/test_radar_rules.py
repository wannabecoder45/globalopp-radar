from datetime import date

import pytest

from radar_rules import DATA_JOURNALISM, FELLOWSHIP, FUNDED, INTERNATIONAL, OSINT, PHD, SPONSORED, qualify


TODAY = date(2026, 12, 4)


def evaluate(title, text, location="London", deadline=""):
    return qualify({"title": title, "text": text, "location": location}, {}, TODAY, deadline)


@pytest.mark.parametrize("title,text,location,category,status", [
    ("Financial Data Reporter", "Skilled Worker visa sponsorship is available for this role.", "London", DATA_JOURNALISM, SPONSORED),
    ("Visual Investigations Producer", "The employer will provide H-1B visa sponsorship.", "New York", OSINT, SPONSORED),
    ("OSINT Investigator", "Work permit sponsorship is available.", "Amsterdam", OSINT, SPONSORED),
    ("Doctoral Researcher in Media and Communication", "Fixed-term employment for four years. Monthly salary.",
     "Lund, Sweden", PHD, FUNDED),
    ("PhD in Political Communication", "Open to: UK and international applicants. The award covers tuition fees and a living stipend. "
     "International students will not be charged the difference between the home and international rate.", "Swansea, UK", PHD, FUNDED),
    ("Cross-Border Reporting Grant", "Grants fund reporting projects. Journalists from around the world are eligible.",
     "Global", FELLOWSHIP, INTERNATIONAL),
])
def test_each_pillar_requires_and_reports_actual_evidence(title, text, location, category, status):
    row, reason = evaluate(title, text, location)
    assert not reason and row["pillar"] == category and row["funding_or_visa"] == status
    assert row["fit_terms"] and row["clauses"] and 0 <= row["fit"] <= 100


@pytest.mark.parametrize("title,text,location,deadline", [
    ("Data Journalist", "Our employer is on the sponsor register.", "London", ""),
    ("Data Journalist", "Visa sponsorship may be possible on a case-by-case basis.", "London", ""),
    ("Data Journalist", "We offer visa sponsorship. Applicants must have the right to work without sponsorship.", "London", ""),
    ("Data Journalist", "No visa sponsorship is available.", "London", ""),
    ("OSINT Analyst", "Visa sponsorship is available. U.S. citizens only.", "Washington, DC", ""),
    ("OSINT Analyst", "We offer work visa sponsorship. You must be an EU citizen.", "Brussels", ""),
    ("Data Reporter", "Visa sponsorship is available. This role is unpaid.", "London", ""),
    ("Volunteer Data Reporter", "We offer visa sponsorship.", "London", ""),
    ("SEO Marketing Manager", "You will research disinformation. We offer visa sponsorship.", "London", ""),
    ("Social Media Manager", "We offer visa sponsorship. You will design data journalism visuals.", "London", ""),
    ("Software Engineer, Billing", "We offer H-1B sponsorship and a high salary.", "New York", ""),
    ("Data Reporter", "Visa sponsorship is available.", "Toronto, Canada", ""),
    ("Data Reporter", "Visa sponsorship is available. Applications are now closed.", "London", ""),
    ("Data Reporter", "Visa sponsorship is available.", "London", "2026-12-03"),
    ("PhD in Robotics", "This fully funded position includes tuition and a stipend. International applicants are eligible.", "London", ""),
    ("PhD in Journalism and Digital Media", "International applicants are eligible. Funding covers home fees and a stipend.", "London", ""),
    ("PhD in Digital Media", "International applicants are eligible. Funded research project.", "London", ""),
    ("Data Journalism Fellowship", "Open to all nationalities. Travel costs are covered.", "Global", ""),
    ("Data Journalism Fellowship", "Fellows receive a stipend of £2,000. UK residents only.", "London", ""),
])
def test_rejected_even_when_other_signals_are_positive(title, text, location, deadline):
    row, reason = evaluate(title, text, location, deadline)
    assert row is None and reason


def test_empty_and_expired_sources_never_publish_unverified_legacy_rows(pipeline, monkeypatch):
    (pipeline.DATA / "opportunities.json").write_text('{"items": [{"id": "old", "title": "Old PR Job", "badge": "Verified"}]}')
    monkeypatch.setattr(pipeline, "build_sources", lambda: [])
    pipeline.run()
    assert '"items":[]' in (pipeline.DATA / "opportunities.json").read_text()


def test_deadline_formats_used_by_dutch_and_nordic_boards(pipeline):
    assert pipeline.deadline_in("Last application date\n\n28.Feb.2027") == "2027-02-28"
    assert pipeline.deadline_in("Applications should be received no later than 14 December 2026") == "2026-12-14"
