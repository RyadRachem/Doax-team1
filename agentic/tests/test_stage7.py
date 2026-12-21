"""Local contract tests. Load the backend team's own validators when their checkout exists."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import runpy
import pytest
from app.actions.stage7 import Stage7, ZONE, local, email
from app.actions.candidate_magic_link import create_magic_token, verify_magic_token, parse_requested_datetime
from app.core.permissions import UserContext, Role
from app.core.exceptions import BackendUnavailableError, PermissionDeniedError, StaleDataError
from app.roles.backend import Identity

MODULES = Path(__file__).resolve().parents[3]/"Doax-backend/backend/app/modules"
USER = UserContext(user_id="e",role=Role.internal_evaluator,token="test")
PARAMS = dict(assessor="Mehdi",date="2032-06-10",start_time="14:00",end_time="17:00",reason="Emergency")
START,END = "2032-06-10T13:00:00Z","2032-06-10T14:00:00Z"
LATER = "2032-06-13T09:00:00Z"


class Fixture:
    def __init__(self):
        self.iv = dict(id="I",application_id="A",candidate=dict(id="C",full_name="Test"),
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

    def _request(self,user,method,path,**kwargs):
        assert user.token == "test"
        if method=="POST":
            payload = kwargs["json"]
            self.posts.append((path,payload))
            if path=="/evaluation/slots":
                return self.free
            assert path=="/evaluation/replanning/apply" and payload["dry_run"] is True
            return dict(applied=False,emails_queued=0,items=[{"interview_id":"I"}])
        return {"/evaluation/replanning":[dict(interview=self.iv,vacancies=[self.vacancy])],
                "/evaluation/interviews":dict(total=1,items=[self.iv]),
                "/evaluation/interviews/I":self.iv}[path]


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
    action = SimpleNamespace(action_type="reschedule_after_withdrawal",params=PARAMS,preview=res.preview)
    with pytest.raises(BackendUnavailableError):
        service.confirm(action)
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
    for route,payload in backend.posts:
        schema["SlotsIn" if route.endswith("/slots") else "ReplanApplyIn"].model_validate(payload)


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
