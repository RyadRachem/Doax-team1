"""Local multilingual E5 inference with masked mean pooling and cosine normalization."""
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .model_files import CHECKSUMS, DIRECTORY, WEIGHTS, valid


class Encoder:
    def __init__(self):
        if not all(valid(DIRECTORY / name, checksum) for name, checksum in CHECKSUMS.items()):
            raise RuntimeError("Missing or invalid model. Run python -m scripts.download_embeddings")
        self.tokenizer = Tokenizer.from_file(str(DIRECTORY / "tokenizer.json")).compile()
        self.pad = self.tokenizer.token_to_id("<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        self.session = ort.InferenceSession(str(DIRECTORY / WEIGHTS), options,
                                            providers=["CPUExecutionProvider"])

    def embed(self, texts: list[str], *, query: bool = False) -> np.ndarray:
        if not texts or any(not t.strip() for t in texts):
            raise ValueError("Provide nonempty text")
        prefix = "query: " if query else "passage: "
        tokens = [self.tokenizer.encode(prefix + text).ids for text in texts]
        width = max(map(len, tokens))
        if width > 512:
            raise ValueError("Text exceeds 512 tokens. Split it before embedding.")
        ids = np.full((len(tokens), width), self.pad, dtype=np.int64)
        mask = np.zeros_like(ids)
        for i, row in enumerate(tokens):
            ids[i, :len(row)] = row
            mask[i, :len(row)] = 1
        states, = self.session.run(["last_hidden_state"], {
            "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)
        })
        pooled = (states * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms == 0).any():
            raise ValueError("Invalid model output")
        return (pooled / norms).astype(np.float32)
