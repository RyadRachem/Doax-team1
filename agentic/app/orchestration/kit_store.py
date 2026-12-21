"""Interview kits, kept per interview, and what each operational assessor may see of them.

An assessor only sees kits of interviews they sit in, and only the questions for the criteria they evaluate there
(spec AS2: "questions ... limited to my skills").
"""

from pydantic import BaseModel, Field

from app.core.permissions import Role, UserContext
from app.database.connection import connect
from app.manager.draft import normalize
from app.orchestration.kits import InterviewKit, KitQuestion
from app.tools.backend_client import BackendClient


class AssessorKit(BaseModel):
    interview_id: str
    candidate_label: str
    slot: str | None = None
    my_criteria: list[str]
    summary: str
    focus_points: list[str] = Field(default_factory=list)
    questions: list[KitQuestion]
    generated_by: str


class KitStore:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def save(self, recruitment_id: str, kits: list[InterviewKit]) -> int:
        saved = 0
        with connect(self.db_path) as db:
            for kit in kits:
                if not kit.interview_id:
                    continue  # no interview yet (candidate to contact): nothing to deliver
                db.execute("INSERT OR REPLACE INTO interview_kits (interview_id, recruitment_id, application_id, "
                           "payload) VALUES (?, ?, ?, ?)", (kit.interview_id, recruitment_id, kit.application_id,
                                                            kit.model_dump_json()))
                saved += 1
        return saved

    def for_assessor(self, user: UserContext, backend: BackendClient) -> list[AssessorKit]:
        if user.role != Role.assessor:
            return []
        mine = {}
        for interview in backend.get_interviews(user):
            for seat in interview.assessors:
                if seat.assessor_id == user.user_id and interview.status in ("proposed", "scheduled"):
                    mine[interview.interview_id] = seat.criteria
        if not mine:
            return []
        placeholders = ",".join("?" for _ in mine)
        with connect(self.db_path) as db:
            rows = db.execute(f"SELECT payload FROM interview_kits WHERE interview_id IN ({placeholders})",
                              tuple(mine)).fetchall()
        out = []
        for row in rows:
            kit = InterviewKit.model_validate_json(row["payload"])
            criteria = mine[kit.interview_id]
            wanted = {normalize(c) for c in criteria}
            out.append(AssessorKit(
                interview_id=kit.interview_id, candidate_label=kit.candidate_label, slot=kit.slot,
                my_criteria=criteria, summary=kit.summary, focus_points=kit.focus_points,
                questions=[q for q in kit.questions if normalize(q.criterion) in wanted],
                generated_by=kit.generated_by))
        return sorted(out, key=lambda k: k.interview_id)
