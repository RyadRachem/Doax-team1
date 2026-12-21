"""Executable HTTP contract using fictional identities and a temporary backend."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json

from fastapi import Header, HTTPException
from fastapi.testclient import TestClient

from app.mock_backend.agent import create_app
from app.mock_backend.history import Backend
from app.mock_backend.seed import seed
from app.mock_backend.tools import ReviewTools


def main():
    with TemporaryDirectory() as temp:
        backend = Backend(Path(temp))
        seed(backend)
        tools = ReviewTools(backend, authorized_recruitments={"R1"})

        # Only the in-memory test client uses these fictional identities.
        def identity(authorization: str = Header("")):
            if authorization not in ("Bearer alice","Bearer bob"):
                raise HTTPException(401)
            return SimpleNamespace(id=authorization.split()[1], role="recruiter",
                                   authorized_recruitments={"R1"})

        with TestClient(create_app(backend, identity)) as client:
            client.headers["Authorization"] = "Bearer alice"
            check = client.post("/agent/recruitments/R1/consistency", json={"request":"Compare the grids"})
            check.raise_for_status()
            trace = client.get("/agent/runs/"+check.json()["run_id"]).json()
            assert trace["actions"][0]["tool"] == "check_consistency"
            proposed = client.post("/agent/recruitments/R1/posting-actions", json={
                "request":"Clarify the reporting responsibilities", "expected_version":1,
                "content":"Data analyst with SQL and weekly reporting"})
            proposed.raise_for_status()
            action = proposed.json()
            route = "/agent/runs/"+action["run_id"]
            confirm = "/agent/posting-actions/"+action["pending_action_id"]+"/confirm"
            assert client.get(route).json()["status"] == "pending"
            assert len(tools.get_version_history("posting","R1")) == 1
            other = {"Authorization":"Bearer bob"}
            assert client.get(route,headers=other).status_code == 404
            assert client.post(confirm,headers=other).status_code == 404
            client.headers.pop("Authorization")
            assert client.get(route).status_code == 401
            client.headers["Authorization"] = "Bearer alice"
            assert client.post(confirm).json()["version"] == 2
            assert client.post(confirm).status_code == 404
            response = client.get(route)
            assert "no-store" in response.headers["cache-control"]
            trace = response.json()
            change, = trace["changed_versions"]
            assert (change["source"],change["confirmed_by"],change["previous_version"],change["version"]) == (
                "via ai","alice",1,2)
            print("GET",route,response.status_code)
            print(json.dumps(trace, indent=2))
            stale = client.post("/agent/recruitments/R1/posting-actions", json={
                "request":"Change title", "expected_version":2, "content":"New title"}).json()
            backend.publish("posting","R1","Concurrent edit","hr",expected=2)
            conflict = client.post("/agent/posting-actions/"+stale["pending_action_id"]+"/confirm")
            failed = client.get("/agent/runs/"+stale["run_id"]).json()
            assert conflict.status_code == 409 and failed["status"] == "failed"
            assert failed["confirmation_status"] == "confirmed" and failed["changed_versions"] == []
            print("Unauthenticated 401 | other owner 404 | replay 404 | stale version 409")


if __name__ == "__main__":
    main()
