"""The request assistant: a conversation that turns a manager's need into a complete hiring request.

Each manager message goes through the same steps:
  1. the LLM extracts what the message says          (DraftUpdate)
  2. plain code merges it and drops invented skills   (draft.py)
  3. plain code lists what HR still needs             (validation.find_gaps)
  4. if something is missing: the LLM asks about several gaps at once (QUESTIONS_PER_TURN, required first)
     otherwise: a short "ready" message; the request itself is shown in the "Send to HR" dialog, where the
     manager confirms it or goes back to the conversation
"""

import json
import logging
import re
import threading
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.core.exceptions import InvalidStateError, LLMUnavailableError
from app.core.llm import clean_reply, get_chat_model
from app.core.permissions import UserContext
from app.manager.draft import DraftUpdate, drop_invented_skills, merge_update, normalize
from app.manager.prompts import ASK_SYSTEM, EXTRACT_SYSTEM, LANGUAGE_NAMES
from app.manager.research import build_hr_briefing
from app.manager.validation import build_review, find_gaps
from app.memory.conversations import ConversationStore
from app.schemas.conversation import (
    AssistantTurn,
    ConversationState,
    ConversationStatus,
    DraftReview,
    Gap,
    Message,
    SavedDraftOut,
    SubmitCompletions,
    SubmitOut,
)
from app.schemas.recruitment import RecruitmentDraft, SkillCategory, SkillRequirement, SubmittedRequest
from app.tools.backend_client import BackendClient

logger = logging.getLogger(__name__)

HISTORY_FOR_LLM = 10  # recent messages given to the model; the draft carries everything older
QUESTIONS_PER_TURN = 5  # questions asked together in one reply (fewer only when fewer points are missing)

# Backend submission checks (HttpBackendClient.submission_issues) not already covered by find_gaps.
_COVERED_ISSUES = {"title", "responsibilities", "location", "headcount", "skill_category", "must_have_skill"}
_ISSUE_TEXT = {
    "reason": "le motif du recrutement", "start_date": "une date de démarrage exacte",
    "position_allocation": "un seul lieu de travail", "skill_name": "le nom d'une compétence",
    "duplicate_skill": "une compétence en double", "too_many_skills": "moins de compétences",
}
_ISSUE_GAPS = {
    "reason": Gap(key="reason", required=True,
                  description="why the position is needed (departure, new position, more workload, new project)"),
    "start_date": Gap(key="start_date", required=True,
                      description="the exact start date of the new hire, and how urgent the hiring is"),
}

GREETING = {
    "fr": "Bonjour ! Quel poste souhaitez-vous recruter ? Décrivez votre besoin avec vos mots, "
          "je vous aiderai à compléter la demande avant de l'envoyer à la DRH.",
    "en": "Hello! Which position do you want to hire for? Describe your need in your own words, "
          "and I'll help you complete the request before it goes to HR.",
}
READY = {
    "fr": "J'ai tout ce qu'il faut pour la DRH. Cliquez sur « J'ai terminé — revoir ma demande » pour relire la demande avant "
          "l'envoi, ou continuez à la préciser ici.",
    "en": "I have everything HR needs. Click \"Send to HR\" to review the request before it is sent, "
          "or keep refining it here.",
}
NOT_READY = {
    "fr": "Cliquez sur « J'ai terminé — revoir ma demande » pour relire la demande : vous pourrez y compléter les derniers "
          "détails avant de l'envoyer, ou continuer à la préciser ici.",
    "en": "Click \"Send to HR\" to review the request: you can fill in the last details there before "
          "sending it, or keep refining it here.",
}
DRAFT_SAVED = {
    "fr": "Brouillon enregistré : vous le retrouvez dans « Mes demandes ». Il n'est pas encore envoyé à la DRH.",
    "en": "Draft saved: you will find it in \"My requests\". It has not been sent to HR yet.",
}
SENT = {
    "fr": "Votre demande a été envoyée à la DRH (référence {ref}). Vous serez notifié de sa décision.",
    "en": "Your request was sent to HR (reference {ref}). You will be notified of their decision.",
}


def complete_draft(draft: RecruitmentDraft, completions: SubmitCompletions | None) -> RecruitmentDraft:
    """Apply what the manager typed in the "Send to HR" dialog, then send unrated skills as "nice to have".

    Only empty fields are filled (location may be corrected: the backend wants a single place). Nothing is
    invented: every value comes from the conversation or from the dialog.
    """
    d = draft.model_copy(deep=True)
    c = completions or SubmitCompletions()
    text = lambda v: (v or "").strip() or None  # noqa: E731
    if text(c.job_title) and not d.job_title:
        d.job_title = text(c.job_title)
    if c.reason and not d.reason:
        d.reason = c.reason
    if text(c.start_date):
        d.start_date = text(c.start_date)
    if text(c.location):
        d.location = text(c.location)
    if c.headcount and not d.headcount:
        d.headcount = c.headcount
    if text(c.responsibilities) and not d.responsibilities:
        d.responsibilities = [line.strip() for line in c.responsibilities.splitlines() if line.strip()]
    must = text(c.must_have_skill)
    if must:
        known = next((s for s in d.skills if normalize(s.name) == normalize(must)), None)
        if known:
            known.category = SkillCategory.must_have
        else:
            d.skills.append(SkillRequirement(name=must, category=SkillCategory.must_have))
    for skill in d.skills:
        if skill.category is None:
            skill.category = SkillCategory.nice_to_have
    return d


TO_CONFIRM = "À préciser avec la DRH"
_MANY_PLACES = re.compile(r"[,;/+]|\b(?:and|et|or|ou)\b", re.I)
_MONTHS = {"janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
           "aout": 8, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "décembre": 12}


def _exact_day(text: str | None, today: date) -> tuple[str, bool]:
    """(ISO day, exact?). « février 2027 » gives its first day; nothing usable gives today + 30 days."""
    value = (text or "").strip()
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value, True
    except ValueError:
        pass
    found = re.search(r"(" + "|".join(_MONTHS) + r")\s+(\d{4})", value.lower())
    if found:
        return date(int(found[2]), _MONTHS[found[1]], 1).isoformat(), False
    return (today + timedelta(days=30)).isoformat(), False


def ready_for_hr(draft: RecruitmentDraft, unrated: set[str], today: date | None = None) -> RecruitmentDraft:
    """The manager clicked « Envoyer à la DRH »: the request leaves now, even incomplete.

    The backend refuses a request without missions, place, headcount, exact start date or an indispensable
    skill. Each gap gets a provisional value and is listed for HR in the additional information, so HR knows
    what to clarify (and can return the request). Nothing is presented as something the manager said.
    """
    d = draft.model_copy(deep=True)
    today = today or date.today()
    todo = []
    if not (d.job_title or "").strip():
        d.job_title, _ = "Poste à préciser", todo.append("l'intitulé du poste")
    if not [line for line in d.responsibilities if line.strip()]:
        d.responsibilities = [TO_CONFIRM + "."]
        todo.append("les missions")
    if not d.headcount:
        d.headcount, _ = 1, todo.append("le nombre de postes (1 par défaut)")
    place = (d.location or "").strip()
    if not place:
        d.location, _ = TO_CONFIRM, todo.append("le lieu de travail")
    elif _MANY_PLACES.search(place):
        d.location = _MANY_PLACES.split(place)[0].strip() or TO_CONFIRM
        todo.append(f"la répartition entre les lieux indiqués « {place} »")
    day, exact = _exact_day(d.start_date, today)
    if not exact:
        said = (d.start_date or "").strip()
        todo.append(f"la date de démarrage (indiquée : « {said} », retenue provisoirement : {day})" if said
                    else f"la date de démarrage (provisoire : {day})")
        d.start_date = day
    if d.reason is None:
        todo.append("le motif du recrutement")
    if not any(s.category == SkillCategory.must_have for s in d.skills):
        # Skills the manager listed without a priority are what the job needs; else the first one listed.
        promoted = [s for s in d.skills if normalize(s.name) in unrated] or d.skills[:1]
        for s in promoted:
            s.category = SkillCategory.must_have
        if not d.skills:
            names = [t for t in d.tools if t.strip()][:5]
            d.skills = [SkillRequirement(name=n, category=SkillCategory.must_have) for n in names] or [
                SkillRequirement(name="Compétences à préciser avec la DRH", category=SkillCategory.must_have)]
        todo.append("la priorité des compétences (indispensable / souhaitable)")
    if todo:
        note = "Points à préciser avec la DRH (complétés provisoirement à l'envoi) : " + " ; ".join(todo) + "."
        d.additional_info = "\n\n".join(x for x in ((d.additional_info or "").strip(), note) if x)[:5000]
    return d


class AssistantLLM(Protocol):
    def extract(self, draft: RecruitmentDraft, history: list[Message], message: str) -> DraftUpdate: ...
    def ask(self, draft: RecruitmentDraft, gaps: list[Gap], history: list[Message], language: str) -> str: ...


def _to_lc(history: list[Message]) -> list[BaseMessage]:
    return [HumanMessage(m.content) if m.role == "manager" else AIMessage(m.content) for m in history]


def _draft_json(draft: RecruitmentDraft) -> str:
    return json.dumps(draft.model_dump(mode="json", exclude_none=True), ensure_ascii=False, indent=1)


class GroqAssistantLLM:
    """Real model. Any provider error becomes LLMUnavailableError (HTTP 503) with a clear message."""

    def __init__(self, model_factory=get_chat_model):
        self._model_factory = model_factory

    def extract(self, draft: RecruitmentDraft, history: list[Message], message: str) -> DraftUpdate:
        # function_calling is the structured-output method most providers and gateways support.
        model = self._model_factory().with_structured_output(DraftUpdate, method="function_calling")
        messages = [SystemMessage(EXTRACT_SYSTEM.format(draft=_draft_json(draft))),
                    *_to_lc(history), HumanMessage(message)]
        return self._call(lambda: model.invoke(messages))

    def ask(self, draft: RecruitmentDraft, gaps: list[Gap], history: list[Message], language: str) -> str:
        model = self._model_factory()
        gap_lines = "\n".join(f"{i + 1}. {g.description}" for i, g in enumerate(gaps))
        system = ASK_SYSTEM.format(language_name=LANGUAGE_NAMES.get(language, "French"),
                                   draft=_draft_json(draft), gaps=gap_lines)
        reply = self._call(lambda: model.invoke([SystemMessage(system), *_to_lc(history)]))
        return clean_reply(str(reply.content))

    @staticmethod
    def _call(fn, attempts: int = 2):
        """Network errors are already retried by the client; this also retries once on unreadable model output."""
        for attempt in range(1, attempts + 1):
            try:
                result = fn()
                if result is None:  # structured output the parser could not read
                    raise ValueError("model returned no usable structured output")
                return result
            except LLMUnavailableError:
                raise
            except Exception as exc:  # rate limit after retries, timeout, invalid output...
                logger.warning("LLM call failed (attempt %d/%d): %s: %s",
                               attempt, attempts, type(exc).__name__, str(exc)[:300])
                if attempt == attempts:
                    raise LLMUnavailableError(
                        "L'assistant est momentanément indisponible. Réessayez dans un instant.") from exc


class RequestAssistant:
    def __init__(self, store: ConversationStore, backend: BackendClient, llm: AssistantLLM,
                 max_questions: int = 6, default_language: str = "fr"):
        self.store = store
        self.backend = backend
        self.llm = llm
        self.max_questions = max_questions
        self.default_language = default_language
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    # ---- conversation ----

    def start(self, user: UserContext, first_message: str | None = None) -> AssistantTurn:
        state = self.store.create(user.user_id, self.default_language)
        if first_message:
            return self.handle_message(user, state.id, first_message)
        greeting = GREETING.get(state.language, GREETING["fr"])
        self.store.add_message(state.id, "assistant", greeting)
        return AssistantTurn(conversation_id=state.id, status=state.status, assistant_message=greeting,
                             draft=state.draft, missing=[g for g in find_gaps(state.draft) if g.required])

    def handle_message(self, user: UserContext, conversation_id: str, text: str) -> AssistantTurn:
        with self._locks[conversation_id]:
            state = self.store.get(conversation_id, user.user_id)
            if state.status == ConversationStatus.submitted:
                raise InvalidStateError("Cette demande a déjà été envoyée à la DRH.")

            history = self.store.messages(conversation_id, limit=HISTORY_FOR_LLM)
            update = self.llm.extract(state.draft, history, text)
            self.store.add_message(conversation_id, "manager", text)

            if update.language:
                state.language = update.language
            manager_text = " ".join(m.content for m in self.store.messages(conversation_id) if m.role == "manager")
            state.draft, _dropped = drop_invented_skills(merge_update(state.draft, update), manager_text)
            state.vague_points = update.vague_points
            if state.draft.job_title:
                state.title = state.draft.job_title

            issues = self._submission_issues(state.draft)
            gaps = self._with_backend_gaps(find_gaps(state.draft, state.vague_points), issues)
            review = build_review(state.draft)
            blocking = review.missing + [_ISSUE_TEXT[i] for i in issues if i in _ISSUE_TEXT]
            reply = self._next_reply(state, gaps, blocking, history + [
                Message(role="manager", content=text, created_at="")])

            self.store.add_message(conversation_id, "assistant", reply)
            self.store.save(state)
            return AssistantTurn(
                conversation_id=state.id, status=state.status, assistant_message=reply, draft=state.draft,
                missing=[g for g in gaps if g.required],
                review=review if state.status == ConversationStatus.ready_for_review else None,
                blocking=blocking, warnings=review.warnings, can_submit=not blocking)

    def _next_reply(self, state: ConversationState, gaps: list[Gap], blocking: list[str],
                    history: list[Message]) -> str:
        if state.status == ConversationStatus.collecting:
            # Required points first, then what makes the request better; several questions in one reply.
            askable = sorted((g for g in gaps if self._can_ask(state, g)), key=lambda g: not g.required)
            if askable and state.questions_asked < self.max_questions:
                batch = askable[:QUESTIONS_PER_TURN]
                question = self.llm.ask(state.draft, batch, history, state.language)
                state.questions_asked += 1
                state.asked_keys.extend(g.key for g in batch)
                return question
            state.status = ConversationStatus.ready_for_review
        # Ready for review: a short message; the request is shown in the "Send to HR" dialog, not in the chat.
        if blocking:
            return NOT_READY.get(state.language, NOT_READY["fr"])
        return READY.get(state.language, READY["fr"])

    def _submission_issues(self, draft: RecruitmentDraft) -> list[str]:
        """What the real backend would still refuse (empty with backends that do not check before sending)."""
        check = getattr(self.backend, "submission_issues", None)
        issues = check(draft) if callable(check) else []
        return [i for i in issues if i not in _COVERED_ISSUES]

    @staticmethod
    def _with_backend_gaps(gaps: list[Gap], issues: list[str]) -> list[Gap]:
        """Make the backend's own requirements (reason, exact start date) required questions."""
        out = [g.model_copy(update={"required": True}) if g.key == "reason" and "reason" in issues else g
               for g in gaps if not (g.key == "timing" and "start_date" in issues)]  # start_date replaces it
        for key in ("reason", "start_date"):
            if key in issues and not any(g.key == key for g in out):
                out.append(_ISSUE_GAPS[key])
        return out

    @staticmethod
    def _can_ask(state: ConversationState, gap: Gap) -> bool:
        """Never ask the same thing twice, except a required point the manager still has not answered (once more)."""
        times = state.asked_keys.count(gap.key)
        return times == 0 or (gap.required and times < 2)

    # ---- sending to HR ----

    # ---- structured review form ----

    @staticmethod
    def _accept_edit(draft: RecruitmentDraft) -> RecruitmentDraft:
        """The manager's own edits: kept as typed, only blank entries are dropped."""
        d = draft.model_copy(deep=True)
        d.skills = [sk for sk in d.skills if (sk.name or "").strip()]
        for sk in d.skills:
            sk.name = sk.name.strip()
        d.responsibilities = [line.strip() for line in d.responsibilities if line and line.strip()]
        d.languages = [x.strip() for x in d.languages if x and x.strip()]
        d.tools = [x.strip() for x in d.tools if x and x.strip()]
        return d

    def _draft_review(self, state: ConversationState) -> DraftReview:
        completed = complete_draft(state.draft, None)  # what a submission would send
        issues = self._submission_issues(completed)
        review = build_review(completed)
        blocking = review.missing + [_ISSUE_TEXT[i] for i in issues if i in _ISSUE_TEXT]
        return DraftReview(draft=state.draft, blocking=blocking, warnings=review.warnings,
                           can_submit=not blocking, backend_request_id=state.backend_request_id)

    def review_draft(self, user: UserContext, conversation_id: str) -> DraftReview:
        state = self.store.get(conversation_id, user.user_id)
        return self._draft_review(state)

    def update_draft(self, user: UserContext, conversation_id: str, draft: RecruitmentDraft) -> DraftReview:
        """Save the form's edits on the conversation: going back to the chat keeps them."""
        with self._locks[conversation_id]:
            state = self.store.get(conversation_id, user.user_id)
            if state.status == ConversationStatus.submitted:
                raise InvalidStateError("Cette demande a déjà été envoyée à la DRH.")
            state.draft = self._accept_edit(draft)
            if state.draft.job_title:
                state.title = state.draft.job_title[:120]
            self.store.save(state)
            return self._draft_review(state)

    def save_draft(self, user: UserContext, conversation_id: str,
                   draft: RecruitmentDraft | None = None) -> SavedDraftOut:
        """Save the request as a backend draft (visible in "Mes demandes"), without sending it to HR."""
        with self._locks[conversation_id]:
            state = self.store.get(conversation_id, user.user_id)
            if state.status == ConversationStatus.submitted:
                raise InvalidStateError("Cette demande a déjà été envoyée à la DRH.")
            if draft is not None:
                state.draft = self._accept_edit(draft)
                if state.draft.job_title:
                    state.title = state.draft.job_title[:120]
            self.store.save(state)
            save = getattr(self.backend, "save_request_draft", None)
            if not callable(save):
                raise InvalidStateError("L'enregistrement en brouillon n'est pas disponible avec ce backend.")
            row = save(user, state.draft, state.backend_request_id)
            state.backend_request_id = row["id"]
            self.store.save(state)
            self.store.add_message(conversation_id, "assistant",
                                   DRAFT_SAVED.get(state.language, DRAFT_SAVED["fr"]))
            return SavedDraftOut(request_id=row["id"], status=row.get("status") or "draft")

    def submit(self, user: UserContext, conversation_id: str, confirm: bool,
               completions: SubmitCompletions | None = None,
               draft: RecruitmentDraft | None = None) -> SubmitOut:
        if not confirm:
            raise InvalidStateError("L'envoi doit être confirmé par le responsable.")
        with self._locks[conversation_id]:
            state = self.store.get(conversation_id, user.user_id)
            if state.status == ConversationStatus.submitted and state.submitted_request_id:
                # A second click returns the first result instead of sending twice.
                existing = self.backend.get_hiring_request(user, state.submitted_request_id)
                return SubmitOut(request_id=existing.request_id, status=existing.status,
                                 review=existing.review, briefing=existing.briefing)

            if draft is not None:
                state.draft = self._accept_edit(draft)
            unrated = {normalize(s.name) for s in state.draft.skills if s.category is None}
            # The click on « Envoyer à la DRH » sends: gaps are marked for HR instead of blocking the manager.
            state.draft = ready_for_hr(complete_draft(state.draft, completions), unrated)
            review = build_review(state.draft)
            if not review.complete:
                self.store.save(state)  # keep the manager's edits even when something is still missing
                raise InvalidStateError("Il manque encore : " + ", ".join(review.missing) + ".")

            briefing = build_hr_briefing(state.draft, user, self.backend)
            request = SubmittedRequest(
                request_id=state.backend_request_id or "", manager_id=user.user_id, conversation_id=state.id,
                draft=state.draft, review=review, briefing=briefing,
                submitted_at=datetime.now(UTC).isoformat(timespec="seconds"))
            create = getattr(self.backend, "create_or_update_request", None)
            if callable(create):
                row = create(user, state.draft, state.backend_request_id)
                # Remember the backend request before submitting it: if the submission fails, the retry submits
                # this same request instead of creating a second one.
                state.backend_request_id = row["id"]
                self.store.save(state)
                request_id = self.backend.submit_request(user, row)
            else:
                request_id = self.backend.submit_hiring_request(user, request)

            state.status = ConversationStatus.submitted
            state.submitted_request_id = request_id
            self.store.save(state)
            self.store.add_message(conversation_id, "assistant",
                                   SENT.get(state.language, SENT["fr"]).format(ref=request_id))
            return SubmitOut(request_id=request_id, status="submitted", review=review, briefing=briefing)

    # ---- housekeeping ----

    def update(self, user: UserContext, conversation_id: str, title: str | None, archived: bool | None
               ) -> ConversationState:
        with self._locks[conversation_id]:
            state = self.store.get(conversation_id, user.user_id)
            if title is not None and title.strip():
                state.title = title.strip()[:120]
            if archived is not None:
                state.archived = archived
            return self.store.save(state)
