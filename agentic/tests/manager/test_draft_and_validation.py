from datetime import date

from app.manager.draft import DraftUpdate, drop_invented_skills, merge_update
from app.manager.validation import build_review, find_gaps
from app.schemas.recruitment import RecruitmentDraft, SkillCategory, Urgency
from tests.conftest import skill

M, L = SkillCategory.must_have, SkillCategory.learnable


def complete_draft(**overrides) -> RecruitmentDraft:
    data = dict(job_title="Développeur backend", headcount=2, location="Alger",
                responsibilities=["API du portail client"], skills=[skill("Python", M), skill("Docker", L)])
    data.update(overrides)
    return RecruitmentDraft(**data)


def test_merge_adds_updates_and_removes():
    draft = complete_draft()
    update = DraftUpdate(location="Oran", add_responsibilities=["Corriger les bugs"],
                         skills=[skill("Docker", M), skill("SQL")], remove_skills=["Python"])
    merged = merge_update(draft, update)
    assert merged.location == "Oran"
    assert merged.responsibilities == ["API du portail client", "Corriger les bugs"]
    assert {s.name: s.category for s in merged.skills} == {"Docker": M, "SQL": None}
    assert draft.location == "Alger"  # original untouched


def test_merge_ignores_duplicate_responsibility_with_different_case():
    merged = merge_update(complete_draft(), DraftUpdate(add_responsibilities=["api du PORTAIL client"]))
    assert len(merged.responsibilities) == 1


def test_model_noise_is_read_as_empty():
    update = DraftUpdate.model_validate({"headcount": "None", "urgency": "urgent", "location": "null",
                                         "job_title": "Comptable", "remove_skills": ["None"]})
    assert update.headcount is None and update.urgency is None and update.location is None
    assert update.job_title == "Comptable" and update.remove_skills == []


def test_vague_word_is_never_kept_as_a_skill():
    merged = merge_update(RecruitmentDraft(), DraftUpdate(skills=[skill("Python"), skill("polyvalent")],
                                                          vague_points=["polyvalent"]))
    assert [s.name for s in merged.skills] == ["Python"]


def test_invented_skill_is_dropped():
    draft = complete_draft(skills=[skill("Python", M), skill("Kubernetes", M)])
    cleaned, dropped = drop_invented_skills(draft, "On travaille surtout en python")
    assert [s.name for s in cleaned.skills] == ["Python"]
    assert dropped == ["Kubernetes"]


def test_gaps_on_empty_draft_start_with_job_and_missions():
    keys = [g.key for g in find_gaps(RecruitmentDraft())]
    assert keys[:3] == ["job_title", "responsibilities", "skills"]


def test_vague_point_is_asked_first():
    gaps = find_gaps(complete_draft(), vague_points=["polyvalent"])
    assert gaps[0].key == "clarify:polyvalent"


def test_complete_draft_has_no_required_gap():
    assert not [g for g in find_gaps(complete_draft()) if g.required]


def test_skills_without_must_have_block_sending():
    review = build_review(complete_draft(skills=[skill("Python", L)]))
    assert not review.complete
    assert any("indispensable" in m for m in review.missing)


def test_over_restrictive_request_is_flagged_and_challenged():
    draft = complete_draft(experience="5 ans minimum",
                           skills=[skill(n, M) for n in ["Python", "Docker", "AWS", "Kafka"]])
    assert "challenge_requirements" in [g.key for g in find_gaps(draft)]
    assert any("5 ans" in w for w in build_review(draft).warnings)


def test_urgent_but_far_start_date_is_flagged():
    draft = complete_draft(urgency=Urgency.high, start_date="2027-09-01")
    review = build_review(draft, today=date(2026, 12, 21))
    assert any("urgente" in w for w in review.warnings)


def test_summary_uses_only_draft_content():
    review = build_review(complete_draft())
    assert "Développeur backend" in review.summary and "Python" in review.summary
