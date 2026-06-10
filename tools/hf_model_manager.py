"""
HuggingFace Model Manager — lazy-loads pretrained models with local cache.
Tasks: code_summarization (CodeT5+), code_similarity (CodeBERT), semantic_search (MiniLM).
"""

import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger("ai-ide-builder.hf_model_manager")

MODELS_DIR = Path(__file__).parent.parent / "models"
MODELS_DIR.mkdir(exist_ok=True)

MODEL_REGISTRY: dict[str, dict[str, str]] = {
    "code_summarization": {
        "model_id": "Salesforce/codet5p-770m",
        "task": "text2text-generation",
        "description": "Code summarization and docstring generation",
    },
    "code_similarity": {
        "model_id": "microsoft/codebert-base",
        "task": "feature-extraction",
        "description": "Code-NL bimodal embedding for similarity and search",
    },
    "semantic_search": {
        "model_id": "sentence-transformers/all-MiniLM-L6-v2",
        "task": "sentence-similarity",
        "description": "Fast semantic embeddings for workspace file search",
    },
}


class HFModelManager:
    """
    Lazy loader for HuggingFace models.
    Models are downloaded on first use and cached in ./models/
    Thread-safe for single-process use (not safe across forked workers).
    """

    def __init__(self, models_dir: Path | None = None):
        self._models_dir = models_dir or MODELS_DIR
        self._loaded: dict[str, Any] = {}
        self._codebert_tokenizer: Any = None
        self._codebert_model: Any = None
        os.environ.setdefault("TRANSFORMERS_CACHE", str(self._models_dir))
        os.environ.setdefault("HF_HOME", str(self._models_dir))

    def _load(self, task_name: str) -> Any:
        if task_name in self._loaded:
            return self._loaded[task_name]

        if task_name not in MODEL_REGISTRY:
            raise ValueError(f"Unknown model task: {task_name}. Available: {list(MODEL_REGISTRY)}")

        spec = MODEL_REGISTRY[task_name]
        model_id = spec["model_id"]
        logger.info("Loading %s (%s)...", model_id, task_name)

        try:
            if task_name == "semantic_search":
                from sentence_transformers import SentenceTransformer
                model = SentenceTransformer(model_id, cache_folder=str(self._models_dir))
            else:
                from transformers import pipeline
                model = pipeline(
                    spec["task"], model=model_id,
                    cache_dir=str(self._models_dir),
                )
            self._loaded[task_name] = model
            logger.info("Loaded %s successfully", model_id)
            return model
        except Exception as exc:
            logger.error("Failed to load %s: %s", model_id, exc)
            raise

    def _ensure_codebert(self):
        if self._codebert_tokenizer is not None:
            return
        from transformers import AutoTokenizer, AutoModel
        logger.info("Loading CodeBERT tokenizer and model for similarity task...")
        self._codebert_tokenizer = AutoTokenizer.from_pretrained(
            "microsoft/codebert-base", cache_dir=str(self._models_dir),
        )
        self._codebert_model = AutoModel.from_pretrained(
            "microsoft/codebert-base", cache_dir=str(self._models_dir),
        )

    def run(self, task_name: str, **kwargs) -> Any:
        model = self._load(task_name)
        return self._inference(task_name, model, **kwargs)

    def is_loaded(self, task_name: str) -> bool:
        return task_name in self._loaded or (
            task_name == "code_similarity" and self._codebert_model is not None
        )

    def _inference(self, task_name: str, model: Any, **kwargs) -> Any:
        if task_name == "code_summarization":
            return self._inference_summarization(model, **kwargs)
        elif task_name == "code_similarity":
            return self._inference_similarity(**kwargs)
        elif task_name == "semantic_search":
            return self._inference_search(model, **kwargs)
        raise ValueError(f"No inference handler for task: {task_name}")

    def _inference_summarization(self, model: Any, **kwargs) -> str:
        code = kwargs.get("code", "")
        language = kwargs.get("language", "Python")
        if not code.strip():
            return ""
        input_text = f"Summarize {language}: {code}"[:512]
        result = model(input_text, max_new_tokens=128)
        return result[0]["generated_text"] if result else ""

    def _inference_similarity(self, **kwargs) -> dict[str, Any]:
        import torch
        import torch.nn.functional as F

        code_a = kwargs.get("code_a", "")
        code_b = kwargs.get("code_b", "")
        if not code_a or not code_b:
            return {"similarity": 0.0}

        self._ensure_codebert()

        def embed(text: str) -> Any:
            tokens = self._codebert_tokenizer(
                text, return_tensors="pt", truncation=True, max_length=512,
            )
            with torch.no_grad():
                outputs = self._codebert_model(**tokens)
            return outputs.last_hidden_state[:, 0, :]

        emb_a = embed(code_a)
        emb_b = embed(code_b)
        similarity = F.cosine_similarity(emb_a, emb_b).item()
        return {"similarity": round(similarity, 4)}

    def _inference_search(self, model: Any, **kwargs) -> list[dict[str, Any]]:
        from sentence_transformers import util

        query = kwargs.get("query", "")
        corpus = kwargs.get("corpus", [])
        top_k = kwargs.get("top_k", 5)

        if not query or not corpus:
            return []

        query_emb = model.encode(query, convert_to_tensor=True)
        corpus_embs = model.encode(corpus, convert_to_tensor=True)
        hits = util.semantic_search(query_emb, corpus_embs, top_k=min(top_k, len(corpus)))[0]

        return [
            {"index": h["corpus_id"], "score": round(h["score"], 4), "text": corpus[h["corpus_id"]]}
            for h in hits
        ]

    def get_available_models(self) -> dict[str, dict]:
        return {
            name: {**spec, "loaded": self.is_loaded(name)}
            for name, spec in MODEL_REGISTRY.items()
        }

    def unload(self, task_name: str) -> bool:
        if task_name in self._loaded:
            del self._loaded[task_name]
            logger.info("Unloaded model: %s", task_name)
            return True
        if task_name == "code_similarity" and self._codebert_model is not None:
            self._codebert_model = None
            self._codebert_tokenizer = None
            logger.info("Unloaded CodeBERT")
            return True
        return False

    def summarize_file(self, file_path: str, language: str = "python") -> str:
        try:
            code = Path(file_path).read_text(encoding="utf-8", errors="replace")
            return self.run("code_summarization", code=code, language=language)
        except Exception as exc:
            logger.error("summarize_file failed: %s", exc)
            return ""

    def search_workspace(
        self, query: str, file_contents: dict[str, str], top_k: int = 5,
    ) -> list[dict[str, Any]]:
        if not file_contents:
            return []
        paths = list(file_contents.keys())
        contents = list(file_contents.values())
        results = self.run("semantic_search", query=query, corpus=contents, top_k=top_k)
        for r in results:
            r["file_path"] = paths[r["index"]]
        return results
