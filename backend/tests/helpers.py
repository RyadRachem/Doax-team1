from datetime import UTC, datetime, timedelta


def full_request(**over) -> dict:
    data = {
        "title": "Data analyst",
        "reason": "new_position",
        "reason_details": "Growth of the BI team",
        "start_date": "2027-03-01",
        "responsibilities": "Build dashboards and maintain the warehouse",
        "languages": ["français", "anglais"],
        "tools": ["Power BI"],
        "positions": [{"location": "Alger", "count": 2}, {"location": "Oran", "count": 1}],
        "skills": [
            {"name": "SQL", "category": "must", "level": "advanced", "years": 3},
            {"name": "Power BI", "category": "learnable"},
        ],
    }
    data.update(over)
    return data


def create_request(client, headers, **over) -> dict:
    r = client.post("/requests", json=full_request(**over), headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def submit(client, headers, req: dict):
    return client.post(
        f"/requests/{req['id']}/submit", json={"version": req["version"]}, headers=headers
    )


def submitted_request(client, manager_headers, **over) -> dict:
    req = create_request(client, manager_headers, **over)
    r = submit(client, manager_headers, req)
    assert r.status_code == 200, r.text
    return r.json()


def approve(client, hr_headers, req: dict) -> dict:
    r = client.post(
        f"/requests/{req['id']}/review/approve",
        json={"version": req["version"]},
        headers=hr_headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


def approved_request(client, manager_headers, hr_headers, **over) -> dict:
    return approve(client, hr_headers, submitted_request(client, manager_headers, **over))


def assign(client, hr_headers, user, req: dict, role: str, **extra):
    return client.post(
        "/assignments",
        json={"user_id": user.public_id, "request_id": req["id"], "role_in_request": role, **extra},
        headers=hr_headers,
    )


def iso(delta_hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=delta_hours)).isoformat()
