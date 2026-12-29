import os
from functools import lru_cache

MODEL = "intfloat/multilingual-e5-small"
REV = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
ENCODER = MODEL + "@" + REV


@lru_cache
def encoder():
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch

    torch.set_num_threads(3)
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL, revision=REV, local_files_only=True, device="cpu")


def embed(text: str) -> list[float]:
    m = encoder()
    q = "query: " + text
    if len(m.tokenizer(q)["input_ids"]) > m.max_seq_length:
        raise ValueError()
    return m.encode(q, normalize_embeddings=True).tolist()


def cache_ready() -> bool:
    from huggingface_hub import try_to_load_from_cache

    return all(
        isinstance(try_to_load_from_cache(MODEL, name, revision=REV), str)
        for name in ("config.json", "model.safetensors", "tokenizer.json")
    )
