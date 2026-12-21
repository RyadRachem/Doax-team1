"""Run python -m scripts.export_contract from agentic/ after changing the models."""
import json
from pathlib import Path

from app.schemas.candidate import CandidateImport, ImportReceipt

DESTINATION = Path(__file__).resolve().parents[2] / "docs" / "candidate-import"
MODELS = {"request": CandidateImport, "response": ImportReceipt}


def schema_for(model):
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            **model.model_json_schema()}


if __name__ == "__main__":
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for name, model in MODELS.items():
        path = DESTINATION / f"{name}.schema.json"
        path.write_text(json.dumps(schema_for(model), indent=2) + "\n", encoding="utf-8")
