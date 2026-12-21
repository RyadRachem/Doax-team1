"""Offline multipart smoke test with local E5, temporary Chroma and fictional data."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.ingestion.service import Intake
from app.ingestion.triggers import Triggers, create_app
from app.rag.embeddings import Encoder
from app.rag.vector_store import VectorStore
from tests.ingestion.test_intake import pdf


def main():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        key = "fictional-service-key-for-tests"
        service = Intake(Encoder(), root=root)
        data = pdf(root / "test.pdf").read_bytes()
        files = [("files", ("bad.pdf", b"bad")), ("files", ("test.pdf", data))]
        with TestClient(create_app(Triggers(service, root), key)) as client:
            denied = client.post("/agent/ingest", files=files)
            assert denied.status_code == 401
            client.headers["Authorization"] = "Bearer " + key
            batch = client.post("/agent/ingest", files=files)
            statuses = [item[0]["status"] for item in batch.json()]
            assert statuses == ["failed", "staged"], batch.text
            for item in batch.json():
                trace = client.get("/agent/runs/"+item[0]["run_id"]).raise_for_status().json()
                assert trace["results_summary"] == item[0]["status"]
            repeat = client.post("/agent/ingest", files=files[1:]).json()[0][0]["status"]
            assert repeat == "skipped"
            print(denied.status_code, batch.status_code, *statuses, repeat)
        (root / "test.pdf").unlink()
        def snapshot(version):
            with closing(VectorStore(root / "chroma", linked=False, chunk_version=version)) as store:
                collection = store.collection
                return collection.name, collection.id, collection.get(include=["documents"])
        old = snapshot("chunk-v1")
        service.rebuild(linked=False, version="chunk-v2")
        new = snapshot("chunk-v2")
        assert old == snapshot("chunk-v1") and new[1] != old[1]
        assert old[2]["documents"] == new[2]["documents"] and new[2]["ids"]
        print(old[0], "unchanged", len(old[2]["ids"]))
        print(new[0], "rebuilt", len(new[2]["ids"]))


if __name__ == "__main__":
    main()
