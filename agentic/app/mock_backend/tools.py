"""Read tools bound to the host's authorized HR recruitment scope."""
from contextlib import closing, contextmanager
import json
import sqlite3

from .history import body, latest


class ReviewTools:
    def __init__(self, backend, *, authorized_recruitments):
        if isinstance(authorized_recruitments, str):
            raise TypeError("Expected a collection of recruitment IDs")
        self._scope = frozenset(authorized_recruitments)
        self._uri = backend.path.resolve().as_uri() + "?mode=ro"

    @contextmanager
    def _read(self):
        with closing(sqlite3.connect(self._uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db

    def get_version_history(self, entity, id):
        with self._read() as db:
            rows = db.execute("SELECT * FROM revisions WHERE entity=? AND id=? ORDER BY version",
                              (entity, id)).fetchall()
            if not rows or rows[0]["recruitment"] not in self._scope:
                raise LookupError("Unavailable history")
            history = []
            for row in rows:
                item = dict(row)
                item["body"] = json.loads(item["body"])
                item["events"] = [dict(e) for e in db.execute("""SELECT kind,actor,note,created_at
                    FROM annotations WHERE entity=? AND id=? AND version=? ORDER BY rowid""",
                    (entity, id, row["version"]))]
                if entity == "evaluation":
                    current = latest(db, "rubric", row["recruitment"])
                    item["older_rubric"] = current["version"] != item["body"]["rubric_version"]
                history.append(item)
            return history

    def check_consistency(self, recruitment_id):
        if recruitment_id not in self._scope:
            raise LookupError("Unavailable recruitment")
        with self._read() as db:
            current = latest(db, "rubric", recruitment_id)
            if not current:
                raise LookupError("Unavailable rubric")
            rows = db.execute("""SELECT r.* FROM revisions r JOIN (
                SELECT id,MAX(version) v FROM revisions WHERE entity='evaluation' AND recruitment=?
                GROUP BY id) t ON r.id=t.id AND r.version=t.v WHERE r.entity='evaluation' ORDER BY r.id""",
                (recruitment_id,)).fetchall()
            assessments = []
            for row in rows:
                data = body(row)
                assessments.append(dict(evaluation=row["id"], version=row["version"],
                    **{k:data[k] for k in ("candidate","rubric_version","posting_version","criteria")}))
            stale = [r["evaluation"] for r in assessments if r["rubric_version"] != current["version"]]
            warnings = ["older_rubric"] if stale else []
            if len({r["candidate"] for r in assessments}) > 1:
                if len({r["rubric_version"] for r in assessments}) > 1:
                    warnings.append("rubric_version_mismatch")
                if len({json.dumps(r["criteria"], sort_keys=True) for r in assessments}) > 1:
                    warnings.append("criteria_mismatch")
            return dict(recruitment_id=recruitment_id, current_rubric=current["version"],
                        warnings=warnings, flagged_evaluations=stale, assessments=assessments)
