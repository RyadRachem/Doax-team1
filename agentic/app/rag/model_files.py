"""Pinned CPU model assets. Downloading is separate from processing private CVs."""
from hashlib import file_digest
from pathlib import Path

MODEL = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
WEIGHTS = "model_qint8_avx512_vnni.onnx"
CHECKSUMS = {
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    WEIGHTS: "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
}
DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "models" / REVISION


def valid(path: Path, expected: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest() == expected
