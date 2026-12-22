from app.manager.draft import DraftUpdate
from app.schemas.recruitment import SkillCategory
from tests.conftest import HR, MANAGER, OTHER_MANAGER, RECRUITER, skill

M, L = SkillCategory.must_have, SkillCategory.learnable
BASE = "/manager/request-assistant/conversations"

# A realistic exchange: vague first message, then answers that fill the gaps.
SCRIPT = [
    DraftUpdate(job_title="Développeur backend", department="IT"),
    DraftUpdate(add_responsibilities=["Développer l'API du portail client"]),
    DraftUpdate(skills=[skill("Python"), skill("PostgreSQL")]),
    DraftUpdate(skills=[skill("Python", M), skill("PostgreSQL", M)], mentoring_available=True,
                team_context="Équipe de 4, encadré par le tech lead"),
    DraftUpdate(headcount=2, location="Alger", start_date="2027-02-01"),
    DraftUpdate(experience="1 à 3 ans", reason="workload"),
]
ANSWERS = [
    "Je cherche un développeur backend",
    "Il va développer l'API du portail client",
    "On utilise Python et PostgreSQL",
    "Python et PostgreSQL dès le début, il sera dans une équipe de 4 avec le tech lead",
    "Deux personnes, à Alger, pour février",
    "1 à 3 ans, c'est à cause de la charge de travail",
]


def run_script(client):
    turn = client.post(BASE, json={"message": ANSWERS[0]}, headers=MANAGER).json()
    conv_id = turn["conversation_id"]
    turns = [turn]
    for answer in ANSWERS[1:]:
        turns.append(client.post(f"{BASE}/{conv_id}/messages", json={"message": answer}, headers=MANAGER).json())
    return conv_id, turns


def test_questions_come_several_at_once_required_first(make_client):
    client, llm = make_client(SCRIPT)
    _, turns = run_script(client)
    first = llm.asked[0]
    assert len(first) >= 4  # several questions in one reply
    assert first[:4] == ["responsibilities", "skills", "headcount", "location"]  # required points first
    keys = [k for batch in llm.asked for k in batch]
    assert all(keys.count(k) <= 2 for k in keys)  # a point is asked at most twice
    assert "team" not in llm.asked[-1]  # answered in an earlier message, so no longer asked
    assert "revoir ma demande" in turns[-1]["assistant_message"]


def test_request_summary_is_never_written_in_the_chat(make_client):
    client, _ = make_client(SCRIPT)
    _, turns = run_script(client)
    assert all("**" not in t["assistant_message"] for t in turns)
    last = turns[-1]
    assert last["can_submit"] is True and last["blocking"] == []
    assert last["draft"]["job_title"] == "Développeur backend"  # the dialog shows the request from the draft


def test_every_turn_says_what_still_blocks_sending(make_client):
    client, _ = make_client([DraftUpdate(job_title="Comptable")])
    turn = client.post(BASE, json={"message": "Je cherche un comptable"}, headers=MANAGER).json()
    assert turn["can_submit"] is False
    assert any("missions" in b for b in turn["blocking"])


def test_detailed_first_message_needs_almost_no_questions(make_client):
    client, llm = make_client([DraftUpdate(
        job_title="Développeur backend", headcount=2, location="Alger", start_date="2027-02-01",
        reason="workload", experience="2 ans", mentoring_available=True,
        add_responsibilities=["API du portail client"], skills=[skill("Python", M)])])
    turn = client.post(BASE, json={"message": "2 développeurs backend Python à Alger pour février, "
                                              "API du portail client, 2 ans, encadrés"}, headers=MANAGER).json()
    assert turn["status"] == "ready_for_review"
    assert "revoir ma demande" in turn["assistant_message"]
    assert llm.asked == []


def test_full_flow_reaches_hr_with_briefing(make_client):
    client, _ = make_client(SCRIPT)
    conv_id, turns = run_script(client)
    assert turns[-1]["status"] == "ready_for_review"
    assert turns[-1]["review"]["complete"] is True

    sent = client.post(f"{BASE}/{conv_id}/submit", json={"confirm": True}, headers=MANAGER).json()
    request_id = sent["request_id"]
    assert sent["status"] == "submitted"

    hr_view = client.get(f"/hr/hiring-requests/{request_id}", headers=HR).json()
    assert hr_view["draft"]["job_title"] == "Développeur backend"
    briefing = hr_view["briefing"]
    assert briefing["open_duplicates"][0]["job_title"] == "Développeur Backend"  # REC-2026-024 is open
    assert briefing["matching_cvs"]["count"] == 4  # CAND-0101, 0102, 0106, 0110
    assert briefing["highlights"]


def test_second_click_does_not_send_twice(make_client):
    client, _ = make_client(SCRIPT)
    conv_id, _ = run_script(client)
    first = client.post(f"{BASE}/{conv_id}/submit", json={"confirm": True}, headers=MANAGER).json()
    second = client.post(f"{BASE}/{conv_id}/submit", json={"confirm": True}, headers=MANAGER).json()
    assert first["request_id"] == second["request_id"]
    assert len(client.get("/hr/hiring-requests", headers=HR).json()) == 1


def test_incomplete_request_is_sent_with_points_to_clarify(make_client):
    # The manager's click on « Envoyer à la DRH » sends; the gaps are listed for HR instead of blocking.
    client, _ = make_client([DraftUpdate(job_title="Comptable")])
    conv_id = client.post(BASE, json={"message": "Je cherche un comptable"}, headers=MANAGER).json()["conversation_id"]
    response = client.post(f"{BASE}/{conv_id}/submit", json={"confirm": True}, headers=MANAGER)
    assert response.status_code == 200, response.text
    assert len(client.get("/hr/hiring-requests", headers=HR).json()) == 1


def test_ready_for_hr_marks_every_gap():
    from datetime import date

    from app.manager.interview import TO_CONFIRM, ready_for_hr
    from app.schemas.recruitment import RecruitmentDraft, SkillCategory, SkillRequirement

    d = ready_for_hr(RecruitmentDraft(job_title="Comptable", location="Alger et Oran", start_date="février 2027",
                                      skills=[SkillRequirement(name="Sage", category=SkillCategory.nice_to_have)]),
                     unrated={"sage"}, today=date(2026, 12, 22))
    assert d.location == "Alger" and d.headcount == 1 and d.start_date == "2027-02-01"
    assert d.responsibilities == [TO_CONFIRM + "."]
    assert d.skills[0].category == SkillCategory.must_have
    assert "Points à préciser avec la DRH" in d.additional_info and "février 2027" in d.additional_info
    complete = RecruitmentDraft(job_title="X", location="Alger", start_date="2027-03-01", headcount=2,
                                responsibilities=["Tenir la comptabilité"], reason="workload",
                                skills=[SkillRequirement(name="Sage", category=SkillCategory.must_have)])
    assert ready_for_hr(complete, unrated=set()).additional_info is None


def test_submit_without_confirmation_is_refused(make_client):
    client, _ = make_client(SCRIPT)
    conv_id, _ = run_script(client)
    assert client.post(f"{BASE}/{conv_id}/submit", json={"confirm": False}, headers=MANAGER).status_code == 409


def test_conversation_can_be_resumed(make_client):
    client, _ = make_client(SCRIPT)
    conv_id, _ = run_script(client)
    data = client.get(f"{BASE}/{conv_id}", headers=MANAGER).json()
    assert data["state"]["title"] == "Développeur backend"
    assert data["state"]["draft"]["location"] == "Alger"
    assert len(data["messages"]) == 2 * len(ANSWERS)
    listed = client.get(BASE, headers=MANAGER).json()
    assert [c["id"] for c in listed] == [conv_id]


def test_other_manager_cannot_see_or_use_conversation(make_client):
    client, _ = make_client(SCRIPT)
    conv_id, _ = run_script(client)
    assert client.get(f"{BASE}/{conv_id}", headers=OTHER_MANAGER).status_code == 404
    assert client.post(f"{BASE}/{conv_id}/messages", json={"message": "x"}, headers=OTHER_MANAGER).status_code == 404
    assert client.get(BASE, headers=OTHER_MANAGER).json() == []


def test_only_managers_use_the_assistant_and_only_hr_sees_requests(make_client):
    client, _ = make_client()
    assert client.post(BASE, json={}, headers=RECRUITER).status_code == 403
    assert client.get("/hr/hiring-requests", headers=MANAGER).status_code == 403


def test_rename_and_archive(make_client):
    client, _ = make_client()
    conv_id = client.post(BASE, json={}, headers=MANAGER).json()["conversation_id"]
    client.patch(f"{BASE}/{conv_id}", json={"title": "Dev backend Q1", "archived": True}, headers=MANAGER)
    assert client.get(BASE, headers=MANAGER).json() == []
    archived = client.get(BASE, params={"include_archived": True}, headers=MANAGER).json()
    assert archived[0]["title"] == "Dev backend Q1"


def test_question_limit_moves_to_review(make_client):
    client, llm = make_client([DraftUpdate(job_title="Comptable")], max_questions=2)
    conv_id = client.post(BASE, json={"message": "Un comptable"}, headers=MANAGER).json()["conversation_id"]
    client.post(f"{BASE}/{conv_id}/messages", json={"message": "je ne sais pas"}, headers=MANAGER)
    turn = client.post(f"{BASE}/{conv_id}/messages", json={"message": "aucune idée"}, headers=MANAGER).json()
    assert len(llm.asked) == 2
    assert turn["status"] == "ready_for_review"
    assert turn["review"]["complete"] is False  # still cannot be sent


def test_dialog_completions_let_the_manager_send_anyway(make_client):
    client, _ = make_client([DraftUpdate(job_title="Comptable", skills=[skill("Excel")])])
    conv_id = client.post(BASE, json={"message": "Je cherche un comptable, Excel"},
                          headers=MANAGER).json()["conversation_id"]
    completions = {"responsibilities": "Tenir la comptabilité\nPréparer la clôture", "location": "Oran",
                   "headcount": 1, "must_have_skill": "Excel"}
    sent = client.post(f"{BASE}/{conv_id}/submit", json={"confirm": True, "completions": completions},
                       headers=MANAGER)
    assert sent.status_code == 200, sent.text
    hr_view = client.get(f"/hr/hiring-requests/{sent.json()['request_id']}", headers=HR).json()
    assert hr_view["draft"]["location"] == "Oran"
    assert hr_view["draft"]["responsibilities"] == ["Tenir la comptabilité", "Préparer la clôture"]
    assert hr_view["draft"]["skills"] == [{"name": "Excel", "category": "must_have", "reason": None}]


def test_chat_never_lists_what_is_missing(make_client):
    client, _ = make_client([DraftUpdate(job_title="Comptable")], max_questions=1)
    conv_id = client.post(BASE, json={"message": "Un comptable"}, headers=MANAGER).json()["conversation_id"]
    turn = client.post(f"{BASE}/{conv_id}/messages", json={"message": "je ne sais pas"}, headers=MANAGER).json()
    assert "Il manque" not in turn["assistant_message"]
    assert "revoir ma demande" in turn["assistant_message"]
