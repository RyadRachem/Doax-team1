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


def test_questions_follow_what_is_missing(make_client):
    client, llm = make_client(SCRIPT)
    _, turns = run_script(client)
    asked = [t["assistant_message"] for t in turns]
    assert asked[0] == "ASK:responsibilities"  # job known, missions are the first gap
    assert asked[1] == "ASK:skills"
    assert asked[2] == "ASK:skill_categories"
    assert asked[3] == "ASK:headcount"  # team was answered in the same message, so it is skipped
    assert all(len(set(q)) == len(q) for q in [[a for a in asked if a.startswith("ASK:")]])  # no repeats


def test_detailed_first_message_needs_almost_no_questions(make_client):
    client, llm = make_client([DraftUpdate(
        job_title="Développeur backend", headcount=2, location="Alger", start_date="2027-02-01",
        reason="workload", experience="2 ans", mentoring_available=True,
        add_responsibilities=["API du portail client"], skills=[skill("Python", M)])])
    turn = client.post(BASE, json={"message": "2 développeurs backend Python à Alger pour février, "
                                              "API du portail client, 2 ans, encadrés"}, headers=MANAGER).json()
    assert turn["status"] == "ready_for_review"
    assert "Envoyer à la DRH" in turn["assistant_message"]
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


def test_incomplete_request_cannot_be_sent(make_client):
    client, _ = make_client([DraftUpdate(job_title="Comptable")])
    conv_id = client.post(BASE, json={"message": "Je cherche un comptable"}, headers=MANAGER).json()["conversation_id"]
    response = client.post(f"{BASE}/{conv_id}/submit", json={"confirm": True}, headers=MANAGER)
    assert response.status_code == 409
    assert "missions" in response.json()["error"]["message"]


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
