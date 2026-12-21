"""Run the reviewed manager snapshot and F9 adapter in one isolated demo process."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
RYAD = "985ef6bbaa0c6faf5911756e9ab465174db59911"
FIRST = ("Two Backend Developers in Oran to build Python APIs and maintain payment services. "
         "Python and SQL required, Docker preferred. New position starting 2027-03-01, "
         "two years experience, mentoring available.")
FIX = "Actually make that one person in Alger."


def load_snapshot(folder: Path):
    # The reviewed commit is read locally. Never check out over uncommitted work.
    archive = folder / "manager.zip"
    git = ["git", "-c", f"safe.directory={ROOT.parent.as_posix()}", "-C", str(ROOT.parent)]
    subprocess.run([*git, "archive", "--format=zip", f"--output={archive}", RYAD, "agentic/app"],
                   check=True)
    sys.path.insert(0, str(archive / "agentic"))
    import app
    app.__path__.append(str(ROOT / "app"))


def scripted_assistant(db, updates, *, max_questions=6):
    from app.database.connection import init_db
    from app.manager.draft import DraftUpdate
    from app.manager.interview import RequestAssistant
    from app.memory.conversations import ConversationStore
    from app.tools.backend_client import MockBackendClient

    class Script:
        def extract(self, draft, history, message):
            return DraftUpdate.model_validate(updates.pop(0))

        def ask(self, draft, gaps, history, language):
            return f"Please clarify {gaps[0].key}."

    init_db(str(db))
    return RequestAssistant(ConversationStore(str(db)), MockBackendClient(str(db)), Script(),
                            max_questions=max_questions, default_language="en")


def example_update():
    return dict(language="en", job_title="Backend Developer", location="Oran", headcount=2,
                reason="new_position", start_date="2027-03-01", experience="2 years",
                mentoring_available=True,
                add_responsibilities=["Build Python APIs", "Maintain payment services"],
                skills=[dict(name="Python", category="must_have"), dict(name="SQL", category="must_have"),
                        dict(name="Docker", category="nice_to_have")])


def demo(folder):
    import httpx
    from fastapi.testclient import TestClient
    from app.roles.backend import RoleBackend
    from app.roles.manager_review import BASE, create_review_app
    from scripts.demo_roles import respond

    assistant = scripted_assistant(folder / "demo.db", [example_update(), dict(headcount=1, location="Alger")])
    app = create_review_app(assistant, RoleBackend(transport=httpx.MockTransport(respond)))
    print("Offline demo with scripted replies and fictional request history.")
    with TestClient(app, headers={"Authorization": "Bearer offline-demo"}) as client:
        path = BASE
        for message in (FIRST, FIX):
            result = client.post(path, json={"message": message}).raise_for_status().json()
            print(f"\nManager\n{message}\n\nAssistant\n{result['assistant_message']}")
            path = f"{BASE}/{result['conversation_id']}/messages"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Run the cross-branch API tests")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        load_snapshot(Path(folder))
        if args.test:
            suite = unittest.defaultTestLoader.discover(str(ROOT / "tests" / "integration"),
                                                        pattern="manager_contract.py")
            if not suite.countTestCases() or not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
                return 1
        else:
            demo(Path(folder))


if __name__ == "__main__":
    raise SystemExit(main())
