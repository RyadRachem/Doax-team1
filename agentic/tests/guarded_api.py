"""Offline HTTP checks using fictional PDFs, real E5 and a simulated permission endpoint."""
from contextlib import closing
from time import time

import httpx
from fastapi.testclient import TestClient

from app.rag.embeddings import Encoder
from app.rag.guarded import create_app
from app.rag.hybrid import sync_linked
from app.rag.vector_store import VectorStore
from app.roles.backend import RoleBackend
from eval.measure import workspace
from scripts.demo_hybrid import samples


def main():
    scope = dict(user_id="u",role="recruiter",request_id="R1",stage="screening",expires_at=int(time())+300,
                 authorized_ids=["A","B","C","D"],allowed_skills=["Power BI","SQL","Kubernetes"],
                 tools=["search_cvs","why_not","submit_evaluation"])
    invalidate = False
    calls = []

    def respond(request):
        nonlocal invalidate
        assert request.headers["authorization"] == "Bearer fictional"
        calls.append(request.url.path)
        if request.url.path == "/auth/me":
            return httpx.Response(200,json=dict(id="u",role="recruiter",must_change_password=False))
        assert request.url.path == "/requests/R1/agent-access"
        response = httpx.Response(200,json=scope)
        if invalidate:
            scope["authorized_ids"] = []
        return response

    with workspace() as root, closing(VectorStore(root/"vectors",linked=True)) as store:
        encoder = Encoder()
        index = root/"index.db"
        sync_linked(index,samples(root),store,encoder)
        backend = RoleBackend(transport=httpx.MockTransport(respond))
        app = create_app(backend,store=store,encoder=encoder,path=index,audit_path=root/"audit.db")
        with TestClient(app) as client:
            url = "/agent/evidence"
            body = dict(request_id="R1",question="Who used Power BI?",tool="search_cvs")
            assert client.post(url,json=body).status_code == 401
            client.headers["Authorization"] = "Bearer fictional"
            assert client.get("/agent/tools/R1").json()["tools"] == ["search_cvs","why_not"]
            for changes in ({"role":"recruiter"},{"authorized_ids":["restricted"]},{"tool":"submit_evaluation"}):
                assert client.post(url,json={**body,**changes}).status_code == 422
            response = client.post(url,json=body)
            assert response.status_code == 200, response.text
            data = response.json()
            assert "Power BI" in data["answer"] and data["citations"]
            stats = client.get("/agent/usage").raise_for_status().json()["scenarios"]
            assert stats[0]["scenario"] == "search_cvs" and stats[0]["worst_tokens"] == 0
            assert "restricted" not in response.text and not data["no_evidence"]
            c = next(item for item in data["results"] if item["application_id"]=="C")
            quote = c["checks"][0]["citation"]
            assert quote["quotation"] == "PowerBI, Excel"
            print("Verified inline citation",quote["quotation"],quote["start"],quote["end"])
            assert client.get("/agent/runs/"+data["run_id"]).status_code == 200
            assert client.post(url,json={**body,"question":"Kubernetes"}).json()["no_evidence"]
            assert client.post(url,json={**body,"tool":"why_not","application_id":"restricted"}).status_code == 403
            gap = client.post(url,json={**body,"tool":"why_not","application_id":"B"}).json()
            assert gap["results"][0]["checks"][0]["status"] == "weak"
            assert client.post(url,json={**body,"question":"Find Python"}).status_code == 400
            assert client.post(url,json={**body,"question":"Find women using SQL"}).status_code == 400
            scope["stage"] = "closed"
            assert client.get("/agent/tools/R1").json()["tools"] == []
            assert client.post(url,json=body).status_code == 403
            scope["stage"] = "screening"
            scope["expires_at"] = 0
            assert client.post(url,json=body).status_code == 403
            scope["expires_at"] = int(time())+300
            invalidate = True
            assert client.post(url,json=body).status_code == 403
            assert client.post(url,json=body).json()["results"] == []
            assert calls.count("/auth/me") == 1
            print("401 anonymous | 422 forged fields | 403 expired or revoked | 0 restricted results")


if __name__ == "__main__":
    main()
