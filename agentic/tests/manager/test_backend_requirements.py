"""With the real backend, its own submission checks (reason, exact start date) become required questions."""
from app.manager.interview import RequestAssistant
from app.schemas.conversation import Gap
from app.schemas.recruitment import RecruitmentDraft


class _Backend:
    def __init__(self, issues):
        self.issues = issues

    def submission_issues(self, draft):
        return list(self.issues)


def _assistant(issues):
    return RequestAssistant(store=None, backend=_Backend(issues), llm=None)


def test_backend_checks_become_required_gaps():
    a = _assistant(["reason", "start_date", "title"])
    issues = a._submission_issues(RecruitmentDraft())
    assert issues == ["reason", "start_date"]  # "title" is already one of the assistant's own gaps
    gaps = a._with_backend_gaps([Gap(key="reason", required=False, description="why"),
                                 Gap(key="timing", required=False, description="when")], issues)
    by_key = {g.key: g for g in gaps}
    assert by_key["reason"].required is True
    assert by_key["start_date"].required is True
    assert "timing" not in by_key  # the exact start date question replaces it


def test_backends_without_checks_add_nothing():
    a = RequestAssistant(store=None, backend=object(), llm=None)
    assert a._submission_issues(RecruitmentDraft()) == []


def test_unrated_skills_are_sent_as_nice_to_have_and_dialog_fills_only_gaps():
    from app.manager.interview import complete_draft
    from app.schemas.conversation import SubmitCompletions
    from app.schemas.recruitment import SkillRequirement

    draft = RecruitmentDraft(job_title="Dev", location="Alger, Oran",
                             skills=[SkillRequirement(name="Python"), SkillRequirement(name="Git")])
    out = complete_draft(draft, SubmitCompletions(job_title="Autre", location="Alger", must_have_skill="python",
                                                  start_date="2027-03-01"))
    assert out.job_title == "Dev"  # a known value is never replaced
    assert out.location == "Alger"  # corrected to a single place
    assert out.start_date == "2027-03-01"
    assert [(s.name, s.category.value) for s in out.skills] == [("Python", "must_have"), ("Git", "nice_to_have")]
    assert draft.skills[0].category is None  # the conversation's draft is not modified in place
