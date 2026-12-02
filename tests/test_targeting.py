"""Evidence-first eligibility regression tests."""
import datetime as dt
import targeting

NOW = dt.date(2026, 12, 1)

def role(title, text, **kw):
    return dict(title=title, text=text, org="Reuters", country="GB", category="internship", **kw)

def test_part_time_student_can_work_without_sponsorship():
    x = role("Data Journalism Intern", "Part-time: 16 hours per week. No visa sponsorship available.")
    assert targeting.assess(x, NOW)[0]
    assert x["target_status"] == "ready" and x["sponsorship_status"] == "No"

def test_no_sponsorship_inferred_from_relocation():
    x = role("Data Journalism Intern", "Part-time: 16 hours per week. Relocation assistance is available.")
    assert targeting.assess(x, NOW)[0]
    assert x["sponsorship_status"] == "Unclear" and x["badge"] != "Verified"

def test_summer_full_time_rejected():
    assert not targeting.assess(role("News Desk Intern", "Full-time internship starting June 2027. 40 hours per week."), NOW)[0]
    assert not targeting.assess(role("Data Journalism Intern", "Part-time, 15–25 hours per week."), NOW)[0]

def test_unclear_hours_never_ready():
    x = role("Data Journalism Intern", "Part-time internship in the data team.")
    assert targeting.assess(x, NOW)[0] and x["target_status"] == "review"

def test_post_msc_not_granted_work_rights():
    x = role("Data Journalism Intern", "Full-time internship starting October 2027. 40 hours per week.")
    assert targeting.assess(x, NOW)[0] and x["target_status"] == "review"

def test_irrelevant_high_profile_role_rejected():
    assert not targeting.assess(role("Quantitative Trader Intern", "20 hours per week. We offer visa sponsorship."), NOW)[0]
    assert not targeting.assess(role("Software Engineer Intern", "20 hours per week. We offer visa sponsorship."), NOW)[0]

def phd(title, text):
    return dict(title=title, text=text, org="University", country="GB", category="phd")

def test_funding_must_cover_international_fees():
    x = phd("PhD in Computational Journalism", "Fully funded studentship with a stipend. Start October 2027.")
    assert targeting.assess(x, NOW)[0] and x["funding_status"] == "Unclear"
    assert x["target_status"] == "review"
    x = phd("PhD in Computational Journalism", "International tuition fees are fully covered. Annual stipend. Start October 2027.")
    assert targeting.assess(x, NOW)[0] and x["funding_status"] == "Confirmed"
    assert x["target_status"] == "ready"
    assert not targeting.assess(phd("PhD in Computational Journalism", "Home students only. Fully funded stipend. Start October 2027."), NOW)[0]

def test_irrelevant_or_early_phds_rejected():
    assert not targeting.assess(phd("PhD in Clinical Neuroscience", "Fully funded stipend. Start October 2027."), NOW)[0]
    assert not targeting.assess(phd("PhD in Computational Journalism", "Fully funded stipend. Start March 2027."), NOW)[0]

def test_production_normalise(pipeline):
    pipeline.SET["personal_targeting"] = True
    src = {"name":"Reuters","key":"test-reuters","kind":"greenhouse","org":"Reuters","country":"GB"}
    x = pipeline.new_item(src,"Data Journalism Intern","https://example.org/intern",location="London, UK",text="Part-time: 16 hours per week. No visa sponsorship available.")
    assert pipeline.normalise(x,src,{})[0]
    assert x["target_status"] == "ready" and x["visa_pay"]["status"] == "n/a"
    assert not pipeline.normalise(pipeline.new_item(src,"Software Engineer","https://example.org/software",location="London, UK",text="20 hours per week"),src,{})[0]

def test_visa_limit_is_not_advertised_hours():
    x = role("Data Journalism Intern", "Student visa holders are permitted to work 20 hours per week. Confirm availability.")
    assert targeting.assess(x,NOW)[0] and x["target_status"] == "review"

def test_ats_fulltime_metadata_rejected():
    assert not targeting.assess(role("News Desk Intern","Support our newsroom.",job_types="FullTime"),NOW)[0]


def test_unspecified_uk_hours_is_review_not_rejection():
    x = role("Data Journalist", "Join the newsroom to analyse public data.")
    x["category"] = "job"
    assert targeting.assess(x, NOW)[0] and x["target_status"] == "review"


def test_explicit_sponsor_fulltime_job_is_future_career_lead():
    x = role("Data Journalist", "Full-time: 40 hours per week. We offer visa sponsorship.")
    x["category"] = "job"
    assert targeting.assess(x, NOW)[0]
    assert x["target_status"] == "career" and x["sponsorship_status"] == "Confirmed"

def test_license_never_means_role_sponsorship():
    x = role("Reporter", "Full-time: 35 hours per week.", on_register=True)
    x["category"] = "job"
    assert targeting.assess(x, NOW)[0] and x["target_status"] == "career"
    assert x["sponsorship_status"] == "Licensed employer" and x["badge"] != "Verified"

def test_negative_overrides_register_and_api_flag():
    x = role("Reporter", "Full-time: 35 hours per week. No visa sponsorship available.", on_register=True, visa_feed=True)
    x["category"] = "job"
    assert not targeting.assess(x, NOW)[0]

def test_overseas_sponsor_job_future_lead_not_student_work():
    x = role("Data Journalist", "Full-time: 40 hours per week. We offer visa sponsorship.")
    x.update(category="job", country="DE")
    assert targeting.assess(x, NOW)[0] and x["target_status"] == "career"

def test_all_jobs_feed_not_sponsorship(pipeline, monkeypatch):
    import json
    class R:
        def json(self):
            return {"data":[{"title":"Reporter","url":"https://example.com/job","company_name":"Example","description":"News reporting","location":"London"}]}
    monkeypatch.setattr(pipeline,"polite_get",lambda *a,**kw:R())
    _, items = pipeline.fetch_arbeitnow({"name":"UK","key":"uk","country":"gb","sponsored_only":False,"pages":1})
    assert items[0]["visa_feed"] is False
