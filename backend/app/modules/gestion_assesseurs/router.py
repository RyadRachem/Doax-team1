from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import AwareDatetime

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.models import User
from app.modules.gestion_assesseurs import calendar, service
from app.modules.gestion_assesseurs.schemas import (
    AvailabilityIn,
    AvailabilityOut,
    CalendarEvent,
    CvOut,
    DeclineIn,
    EvaluationDraftIn,
    EvaluationOut,
    MyInterviewOut,
    MyInterviewPage,
    PeriodWithdrawIn,
    PeriodWithdrawOut,
    PreparationOut,
    SubmitIn,
    UnavailabilityIn,
    WithdrawIn,
)
from app.services.permissions import require_permission
from app.services.retry import retry_on_deadlock


def allowed(action: str):
    return Annotated[User, Depends(require_permission(action))]


router = APIRouter(
    prefix="/assessor", tags=["gestion_assesseurs"], dependencies=[Depends(get_current_user)]
)
Ref = Annotated[str, Path(min_length=1, max_length=40)]


@router.get("/interviews", response_model=MyInterviewPage)
def my_interviews(
    me: allowed("assessor.my_interviews"),
    db: DbSession,
    page: PageParams,
    when: Literal["upcoming", "past", "all"] = "upcoming",
    sort: Literal["starts_at", "-starts_at"] = "starts_at",
):
    return service.list_my_interviews(db, me, page, when, sort)


@router.get("/interviews/{interview_id}", response_model=PreparationOut)
def preparation(interview_id: Ref, me: allowed("assessor.my_interviews"), db: DbSession):
    """Interview, candidate summary, offer requirements and only my skills."""
    return service.preparation(db, me, interview_id)


@router.get("/interviews/{interview_id}/cv", response_model=CvOut)
def cv(interview_id: Ref, me: allowed("assessor.my_interviews"), db: DbSession):
    return service.cv(db, me, interview_id)


@router.get("/interviews/{interview_id}/evaluation", response_model=EvaluationOut)
def get_evaluation(interview_id: Ref, me: allowed("assessor.evaluate"), db: DbSession):
    return service.get_evaluation(db, me, interview_id)


@router.put("/interviews/{interview_id}/evaluation", response_model=EvaluationOut)
def save_draft(
    interview_id: Ref, body: EvaluationDraftIn, me: allowed("assessor.evaluate"), db: DbSession
):
    """Autosave of the draft (partial content allowed). Send version 0 for the first save."""
    return service.save_draft(db, me, interview_id, body)


@router.post("/interviews/{interview_id}/evaluation/submit", response_model=EvaluationOut)
def submit(interview_id: Ref, body: SubmitIn, me: allowed("assessor.evaluate"), db: DbSession):
    return service.submit(db, me, interview_id, body)


@router.post("/interviews/{interview_id}/withdraw", response_model=MyInterviewOut)
def withdraw(interview_id: Ref, body: WithdrawIn, me: allowed("assessor.withdraw"), db: DbSession):
    return service.withdraw(db, me, interview_id, body.reason)


@router.post("/withdrawals", response_model=PeriodWithdrawOut)
def withdraw_period(body: PeriodWithdrawIn, me: allowed("assessor.withdraw"), db: DbSession):
    """Unavailable for a period (e.g. a Tuesday afternoon): withdraws from the interviews in it."""
    return service.withdraw_period(db, me, body)


@router.get("/availabilities", response_model=list[AvailabilityOut])
def list_availability(
    me: allowed("assessor.availability"),
    db: DbSession,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
):
    return service.list_availability(db, me, date_from, date_to)


@router.post("/availabilities", response_model=AvailabilityOut, status_code=201)
def add_availability(body: AvailabilityIn, me: allowed("assessor.availability"), db: DbSession):
    return service.add_availability(db, me, body)


@router.put("/availabilities/{availability_id}", response_model=AvailabilityOut)
def update_availability(
    availability_id: Ref, body: AvailabilityIn, me: allowed("assessor.availability"), db: DbSession
):
    return service.update_availability(db, me, availability_id, body)


@router.delete("/availabilities/{availability_id}", status_code=204)
def delete_availability(availability_id: Ref, me: allowed("assessor.availability"), db: DbSession):
    service.delete_availability(db, me, availability_id)
    return Response(status_code=204)


# ---- calendar, answers to proposals, unavailabilities ----


@router.get("/calendar", response_model=list[CalendarEvent], response_model_exclude_none=True)
def my_calendar(
    me: allowed("assessor.calendar"),
    db: DbSession,
    from_: Annotated[AwareDatetime, Query(alias="from")],
    to: AwareDatetime,
):
    """My interviews (tentative while proposed) and unavailabilities, FullCalendar format, UTC."""
    return calendar.calendar(db, me, from_, to)


@router.post(
    "/interviews/{interview_id}/accept",
    response_model=CalendarEvent,
    response_model_exclude_none=True,
)
def accept(interview_id: Ref, me: allowed("assessor.respond"), db: DbSession):
    return calendar.accept(db, me, interview_id)


@router.post(
    "/interviews/{interview_id}/decline",
    response_model=CalendarEvent,
    response_model_exclude_none=True,
)
def decline(
    interview_id: Ref, me: allowed("assessor.respond"), db: DbSession, body: DeclineIn | None = None
):
    return calendar.decline(db, me, interview_id, body.reason if body else None)


@router.post(
    "/unavailabilities",
    response_model=CalendarEvent,
    response_model_exclude_none=True,
    status_code=201,
)
def add_unavailability(
    body: UnavailabilityIn, me: allowed("assessor.unavailability"), db: DbSession
):
    return retry_on_deadlock(db, lambda: calendar.add_unavailability(db, me, body))


@router.delete("/unavailabilities/{unavailability_id}", status_code=204)
def delete_unavailability(
    unavailability_id: Ref, me: allowed("assessor.unavailability"), db: DbSession
):
    calendar.delete_unavailability(db, me, unavailability_id)
    return Response(status_code=204)
