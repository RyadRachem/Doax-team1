"""Points to check in the comparison (cahier, innovation piste: the DRH compares divergent opinions
of the manager and the assessors). Flags only, never a total or a verdict (D19, D43)."""

from collections import Counter

from sqlalchemy import select

from app.core.database import new_session
from app.core.security import utcnow
from app.models import Application, ManagerOpinion, Role
from app.modules.gestion_decision.schemas import AssessorScore
from app.modules.gestion_decision.service import divergences
from tests.pipeline import to_stage_7
from tests.test_decision import _complete, evaluate


def _s(*values):
    return [AssessorScore(assessor_name=f"A{i}", score=v) for i, v in enumerate(values)]


def test_no_flag_when_everyone_agrees():
    out = divergences(
        Counter(favorable=2), {"skl_sql": _s(4, 5)}, {"skl_sql": "SQL"}, "favorable", ["SQL"]
    )
    assert out == []


def test_each_kind_of_flag():
    out = divergences(
        Counter(favorable=1, unfavorable=2),
        {"skl_sql": _s(5, 2, 3)},
        {"skl_sql": "SQL"},
        "favorable",
        ["sql", "Communication"],
    )
    kinds = [d.kind for d in out]
    assert kinds == [
        "assessors_disagree",
        "manager_vs_assessors",
        "score_spread",
        "criterion_not_scored",
    ]
    assert out[2].skill_id == "skl_sql" and "from 2 to 5" in out[2].detail
    assert "Communication" in out[3].detail  # grid labels match case-insensitively


def test_reserved_and_ties_are_not_contradictions():
    # a manager "reserved" opinion, or a tie among assessors, has no majority to contradict
    assert divergences(Counter(favorable=2), {}, {}, "reserved", []) == []
    out = divergences(Counter(favorable=1, unfavorable=1), {}, {}, "unfavorable", [])
    assert [d.kind for d in out] == ["assessors_disagree"]
    # a spread of 1 point is ordinary
    assert divergences(Counter(), {"k": _s(3, 4)}, {"k": "SQL"}, None, []) == []


def test_comparison_endpoint_returns_divergences(client, pipe, make_user):
    apps = to_stage_7(client, pipe, 2)
    a1, a2, a3 = (make_user(Role.ASSESSOR) for _ in range(3))
    evaluate(apps[0], a1, {"Maîtrise SQL": 5, "Communication": 4}, rec="favorable")
    evaluate(apps[0], a2, {"Maîtrise SQL": 2, "Communication": 4}, rec="unfavorable")
    evaluate(apps[0], a3, {"Maîtrise SQL": 3, "Communication": 3}, rec="unfavorable")
    db = new_session()
    try:
        app = db.scalar(select(Application).where(Application.public_id == apps[0]))
        db.add(
            ManagerOpinion(
                application_id=app.id,
                manager_id=pipe.manager.id,
                requested_by=pipe.recruiter.id,
                question="Votre avis ?",
                status="given",
                opinion="favorable",
                given_at=utcnow(),
            )
        )
        db.commit()
    finally:
        db.close()
    assert _complete(client, pipe).status_code == 200

    r = client.get(f"/requests/{pipe.rid}/comparison", headers=pipe.h["hr"])
    assert r.status_code == 200, r.text
    (row,) = r.json()["candidates"]
    assert row["manager_opinion"] == "favorable"
    kinds = {d["kind"] for d in row["divergences"]}
    assert kinds == {"assessors_disagree", "manager_vs_assessors", "score_spread"}
    assert "total" not in row and "rank" not in row  # no verdict is computed
