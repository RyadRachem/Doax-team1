"""Interactive, read-only fictional recruitment. No live accounts or private files."""
import argparse
from contextlib import closing
from time import time

from fastapi.testclient import TestClient
import httpx

from app.core.gateway import Gateway
from app.llm import LLM
from app.rag.embeddings import Encoder
from app.rag.guarded import create_app
from app.rag.hybrid import sync_linked
from app.rag.vector_store import VectorStore
from app.roles.backend import RoleBackend
from eval.measure import workspace
from scripts.demo_hybrid import samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--interactive",action="store_true")
    parser.add_argument("--gateway",action="store_true",help="Order anonymous claims using the configured gateway")
    args = parser.parse_args()

    def respond(req):
        if req.url.path == "/auth/me":
            return httpx.Response(200,json=dict(id="demo",role="recruiter",must_change_password=False))
        if req.url.path != "/requests/R1/agent-access":
            return httpx.Response(404)
        return httpx.Response(200,json=dict(user_id="demo",role="recruiter",request_id="R1",
            stage="screening",expires_at=int(time())+120,authorized_ids=list("ABCD"),
            allowed_skills=["SQL","Power BI","Kubernetes"],tools=["search_cvs","why_not"]))

    with workspace() as root, closing(VectorStore(root/"chroma",linked=True)) as store:
        encoder = Encoder()
        index = root/"index.db"
        sync_linked(index,samples(root),store,encoder)
        api = create_app(RoleBackend(transport=httpx.MockTransport(respond)),store=store,encoder=encoder,
                         path=index,audit_path=root/"audit.db",llm=LLM(Gateway()) if args.gateway else None)
        with TestClient(api) as client:
            client.headers["Authorization"] = "Bearer demo"
            def ask(text):
                body = dict(request_id="R1",tool="search_cvs",question=text)
                if text.startswith("/gap "):
                    parts = text.split(maxsplit=2)
                    if len(parts) != 3:
                        print("Use /gap B Power BI")
                        return
                    body.update(tool="why_not",application_id=parts[1],question=parts[2])
                response = client.post("/agent/evidence",json=body)
                data = response.json()
                print(response.status_code,data.get("answer",data.get("message",data.get("error"))))
                for cite in data.get("citations",[]):
                    print(f"  [{cite['ref']}] {cite['document_id']} p{cite['page']} | {cite['quotation']}")
            print("Fictional CVs | synthetic permissions | local E5")
            for question in ("Who used SQL?", "/gap B Pourquoi Power BI ?", "Qui utilise Kubernetes ?"):
                print(question)
                ask(question)
            if args.interactive:
                while text := input("Question (Enter to stop)> ").strip():
                    ask(text)
            print(client.get("/agent/usage").json())


if __name__ == "__main__":
    main()
