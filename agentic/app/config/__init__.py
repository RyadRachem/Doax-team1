import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Pipeline(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    extraction_schema_version: str
    chunking_version: str = Field(pattern=r"^chunk-v[1-9][0-9]*$")
    chunk_size: int = Field(ge=32, le=400)
    overlap: Literal[0]
    split_rules: Literal["page-section-line"]
    embedding_model: str
    embedding_revision: str
    retrieval_version: str
    top_k: int = Field(ge=1, le=20)
    hybrid_weights: tuple[float, float]
    rrf_k: int = Field(gt=0)
    reranker: Literal[False]
    constraint_checker_version: str
    tool_schema_version: str
    event_schema_version: str


CONFIG_PATH = Path(os.environ.get("DOXA_PIPELINE", Path(__file__).with_name("pipeline.yaml")))
PIPELINE = Pipeline.model_validate(yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")))
