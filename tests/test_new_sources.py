import fetch_opportunities as f
import targeting

def test_yubhub_envelopes():
    assert f.yub_rows({"data":{"jobs":[{"title":"Reporter"}]}})==[{"title":"Reporter"}]
    assert f.yub_rows({"results":[]})==[]

def test_targeted_title():
    assert targeting.candidate_title("Policy Intern")
    assert targeting.candidate_title("Trainee researcher")
    assert not targeting.candidate_title("Senior Software Engineer")

def test_role_sponsorship_language():
    assert targeting.SP_YES.search("This role is eligible for Skilled Worker sponsorship.")
    assert targeting.SP_YES.search("We offer visa sponsorship.")
