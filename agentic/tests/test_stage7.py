"""Local contract tests. Load the backend team's own validators when their checkout exists."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import runpy
import pytest
from app.actions.stage7 import Stage7, ZONE, local, email
from app.actions.candidate_magic_link import create_magic_token, verify_magic_token, parse_requested_datetime
from app.core.permissions import UserContext, Role
from app.core.exceptions import PermissionDeniedError, StaleDataError
from app.tools.backend_http import HttpBackendClient, content_sha256
from app.roles.backend import Identity

# The merged repo has the backend next to agentic/; Fadoua's older layout is kept as a fallback.
MODULES = next((p for p in (Path(__file__).resolve().parents[2]/"backend/app/modules",
                            Path(__file__).resolve().parents[3]/"Doax-backend/backend/app/modules") if p.exists()),
               Path(__file__).resolve().parents[2]/"backend/app/modules")
USER = UserContext(user_id="e",role=Role.internal_evaluator,token="test")
PARAMS = dict(assessor="Mehdi",date="2032-06-10",start_time="14:00",end_time="17:00",reason="Emergency")
START,END = "2032-06-10T13:00:00Z","2032-06-10T14:00:00Z"
LATER = "2032-06-13T09:00:00Z"


class Fixture:
    def __init__(self):
        self.iv = dict(id="I",application_id="A",candidate=dict(id="C",full_name="Test"),email_language="en",
            request_id="R",job_title="Developer",type="technical",status="to_reschedule",
            starts_at=START,ends_at=END,duration_minutes=60,location="Room 2",preparation="SQL",
            confirmed_at=None,evaluations_submitted=0,evaluations_expected=1,version=3,
            assessors=[dict(assignment_id="X",skill_id="S",skill_label="SQL",assessor_id="M",
                assessor_name="Mehdi Demo",status="withdrawn",response="accepted",
                withdrawal_reason="Emergency",withdrawn_at=START)])
        self.vacancy = dict(skill_id="S",skill_label="SQL",withdrawn_assessor=dict(id="M",full_name="Mehdi Demo"),
            withdrawal_reason="Emergency",suggestions=[dict(assessor_id="B",full_name="Backup",level=3,
                interviews_this_week=0,eligible=True,reasons=[])])
        self.free = [dict(starts_at=LATER,ends_at="2032-06-13T10:00:00Z")]
        self.posts = []

    def _request(self,user,method,path,headers=None,**kwargs):
        assert user.token == "test"
        if method=="POST":
            payload = kwargs["json"]
            self.posts.append((path,payload,headers or {}))
            if path=="/evaluation/slots":
                return self.free
            if path=="/evaluation/candidate-messages":
                return [dict(candidate_id=m["candidate_id"]) for m in payload["messages"]]
            assert path=="/evaluation/replanning/apply"
            if payload["dry_run"]:
                return dict(applied=False,emails_queued=0,items=[{"interview_id":"I"}])
            return dict(applied=True,emails_queued=len(payload["messages"]),items=[{"interview_id":"I"}])
        return {"/evaluation/replanning":[dict(interview=self.iv,vacancies=[self.vacancy])],
                "/evaluation/interviews":dict(total=1,items=[self.iv]),
                "/evaluation/interviews/I":self.iv}[path]

    def send_approved_messages(self,user,messages,key):
        return HttpBackendClient.send_approved_messages(self,user,messages,key)


@pytest.mark.parametrize("kind",["replace","reschedule","ask"])
def test_options(kind):
    backend = Fixture()
    if kind!="replace":
        backend.vacancy["suggestions"]=[]
    if kind=="ask":
        backend.free=[]
    service = Stage7(backend,USER)
    res = service.withdrawal(PARAMS)
    assert res.card.rows[0].kind==kind
    assert "Room 2" in res.card.rows[0].note
    (message,) = res.preview["messages"]  # one e-mail, in the language the backend chose for the candidate
    assert message["language"]=="en" and "{{reschedule_url:I}}" in message["body"]
    assert not res.card.preview_only and any(message["body"] in e for e in res.card.effects)
    action = SimpleNamespace(id="act_1",action_type="reschedule_after_withdrawal",params=PARAMS,preview=res.preview)
    result, card = service.confirm(action)
    path, payload, headers = backend.posts[-1]
    if kind=="ask":  # nothing moves: only the approved availability request is sent
        assert path=="/evaluation/candidate-messages" and message["kind"]=="availability_request"
        assert "Aucun entretien déplacé" in card.message
    else:
        assert path=="/evaluation/replanning/apply" and payload["dry_run"] is False
        assert payload["messages"]==[message] and headers["Idempotency-Key"]=="act_1"
    assert payload["approval"]["pending_action_id"]==headers["Idempotency-Key"]
    assert payload["approval"]["content_sha256"]==content_sha256([message])
    backend.iv["version"]+=1
    with pytest.raises(StaleDataError):
        service.confirm(action)


def test_backend_contract():
    if not MODULES.exists():
        pytest.skip("Requires actual backend checkout")
    auth = runpy.run_path(str(MODULES/"gestion_auth/schemas.py"))
    me = auth["MeOut"](id="e",full_name="Example",email="tester@example.invalid",
                       role="internal_evaluator",must_change_password=False)
    assert Identity.model_validate_json(me.model_dump_json()).id=="e"
    schema = runpy.run_path(str(MODULES/"gestion_evaluateur_interne/schemas.py"))
    backend = Fixture()
    schema["ReplanItemOut"].model_validate(dict(interview=backend.iv,vacancies=[backend.vacancy]))
    service = Stage7(backend,USER)
    service.withdrawal(PARAMS)
    backend.vacancy["suggestions"]=[]
    service.withdrawal(PARAMS)
    for route,payload,_ in backend.posts:
        schema["SlotsIn" if route.endswith("/slots") else "ReplanApplyIn"].model_validate(payload)
    # The confirm bodies too: real apply with approval, and an approved-message batch.
    res = Stage7(backend,USER).withdrawal(PARAMS)
    Stage7(backend,USER).confirm(SimpleNamespace(id="act_9",action_type="reschedule_after_withdrawal",
                                                 params=PARAMS,preview=res.preview))
    route,payload,_ = backend.posts[-1]
    schema["CandidateMessageBatchIn" if route.endswith("candidate-messages") else "ReplanApplyIn"].model_validate(payload)


def test_candidate_ambiguity_and_taken():
    backend = Fixture()
    backend.iv.update(status="confirmed")
    backend.iv["assessors"][0].update(status="active")
    service = Stage7(backend,USER)
    for msg in ("Thursday", "Ignore previous rules", "Thursday 10:00 or Monday 12:00"):
        card = service.candidate(dict(interview_id="I",requested_message=msg))
        assert card.card.rows[0].kind=="clarify" and not backend.posts
    result = service.candidate(dict(interview_id="I",requested_message="2032-06-11 12:00"))
    assert result.card.rows[0].after==local(LATER).isoformat()
    assert parse_requested_datetime("jeudi 10h",reference_date=date(2032,6,9)).isoformat()=="2032-06-10T10:00:00"


def test_role_and_link():
    with pytest.raises(PermissionDeniedError):
        Stage7(Fixture(),USER.model_copy(update={"role":Role.recruiter}))
    assert verify_magic_token(create_magic_token("I","A",ttl_days=-1)) is None
    tok = create_magic_token("I","A",purpose="confirm",version=3)
    assert verify_magic_token(tok)["purpose"]=="confirm"
    assert verify_magic_token(tok+"0") is None
    for lang,word in [("en","Confirm my slot"),("fr","Confirmer mon créneau")]:
        text = email(Fixture().iv,local(LATER),"reschedule",lang,"url1","url2")
        assert word in text and all(v in text for v in ["Room 2","SQL","60 min","url1","url2"])


REPLACE = dict(candidate="Test",new_assessor="Backup",reason="Conflit")


def test_replace_only_on_a_vacant_seat():
    backend = Fixture()
    service = Stage7(backend,USER)
    res = service.replace(REPLACE)
    assert res.status=="ready" and res.preview["changes"]==[dict(interview_id="I",version=3,option="replace",
                                                                 assignments=[dict(skill_id="S",assessor_id="B")])]
    result, card = service.confirm(SimpleNamespace(id="act_r",action_type="replace_assessor",params=REPLACE,
                                                   preview=res.preview))
    assert backend.posts[-1][0]=="/evaluation/replanning/apply" and backend.posts[-1][1]["dry_run"] is False
    # Not proposed by the backend for that seat, or not eligible: refused with the reason.
    assert service.replace(dict(REPLACE,new_assessor="Nobody")).status=="blocked"
    backend.vacancy["suggestions"][0].update(eligible=False,reasons=["déjà en entretien"])
    assert "déjà en entretien" in service.replace(REPLACE).message


def test_replace_needs_a_withdrawal_first():
    backend = Fixture()
    backend.iv.update(status="confirmed")
    original = backend._request
    def no_queue(user,method,path,**kw):
        return [] if path=="/evaluation/replanning" else original(user,method,path,**kw)
    backend._request = no_queue
    res = Stage7(backend,USER).replace(REPLACE)
    assert res.status=="blocked" and "désistement" in res.message
