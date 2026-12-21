"""Offline cache and immutability acceptance check. All writes use a temporary directory."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
from unittest.mock import Mock

from app.llm import LLM, verify_recorded
from app.prompts.loader import DIRECTORY, PromptError


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "prompts"
        shutil.copytree(DIRECTORY, root, ignore=shutil.ignore_patterns("__pycache__"))
        db = Path(tmp) / "calls.db"
        fake = Mock(provider="synthetic", model="offline-demo")
        fake._complete.return_value = ('{"labels":{"s0":"mentioned_only"}}', None, None)
        for run, version in [("A", 1), ("A-repeat", 1), ("B", 2)]:
            llm = LLM(fake, root=root, database=db, run_id=run)
            llm.call(prompt_name="evidence_extraction", prompt_version=version,
                     user_input='{"skills":["s0"],"cues":[],"allowed":["mentioned_only"]}')
        with closing(sqlite3.connect(db)) as conn:
            rows = conn.execute("SELECT run_id,prompt_version,cache_hit,cache_key FROM llm_call_log ORDER BY id").fetchall()
        print("Offline model | run | version | cache_hit | key prefix")
        for run, version, hit, key in rows:
            print(f"{run} | v{version} | {hit} | {key[:16]}")
        if rows[0][3] == rows[2][3] or fake._complete.call_count != 2:
            raise RuntimeError("Cache isolation failed")
        file = root / "evidence_extraction.v1.md"
        file.write_bytes(file.read_bytes() + b"\nChanged during test")
        try:
            verify_recorded(db, root)
        except PromptError as exc:
            print(f"Expected rejection: {exc}")
        else:
            raise RuntimeError("Modified prompt was accepted")


if __name__ == "__main__":
    main()
