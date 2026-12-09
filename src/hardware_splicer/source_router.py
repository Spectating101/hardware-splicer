"""Catalogue source router for Hardware Splicer.

Matches an engineer's natural-language need (part ratings, pin thresholds,
footprints, prior-art schematics, teardown/salvage notes, or 3D CAD models)
to the candidate catalogue sources in ``data/data_sources.json``.

Supported routing methods:
  - ``bm25``: pure-Python Okapi BM25 (k1=1.5, b=0.75) with mixed-token splitting.
  - ``embed``: Ollama ``/api/embeddings`` vectors with cosine similarity via numpy.
  - ``hybrid``: reciprocal rank fusion (k=60) of the BM25 and embedding rankings,
    falling back to BM25 (and setting ``fallback=True``) if embeddings fail.

Each source also carries its typical needs, in the words people search with (``data/data_sources_use_for.json``).
Measured on 60 labelled needs and a separately written held-out set of 50 (``examples/source_router/``), these lifted
the right source into the top three from 82% to 93% and from 90% to 100% for BM25. Hybrid with nomic-embed-text ranks
the right source first most often (75% and 82%). Both sets and the needs text were written by one model family, so
shared wording may flatter these figures.

Boundary: this module routes queries to candidate source metadata and access
terms only. It never fetches, scrapes, or queries data from external sources.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Sequence
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any
import urllib.error
import urllib.request

import numpy as np

DEFAULT_CATALOGUE_PATH = Path(__file__).resolve().parent / "data" / "data_sources.json"
DEFAULT_EMBED_URL = "http://localhost:11434"
DEFAULT_EMBED_MODEL = "nomic-embed-text"
DEFAULT_CACHE_PATH = Path("~/.cache/hardware-splicer/source_router_vectors.json")

_WORD_RE = re.compile(r"[^\W_]+")
_MIXED_SPLIT_RE = re.compile(r"[0-9]+|[^\W_0-9]+")
_UNSET = object()

Embedder = Callable[[str], list[float]]
_EMBED_ERRORS = (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError)


def load_catalogue(path: Path | str | None = None) -> list[dict[str, Any]]:
    """Load the compiled source catalogue from JSON."""
    target = Path(path) if path is not None else DEFAULT_CATALOGUE_PATH
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"Expected list in catalogue JSON at {target}")
    # Each source's typical needs, in the words people search with (data_sources_use_for.json), widen the text both
    # rankings match on; HARDWARE_SPLICER_ROUTER_ENRICH=0 leaves them out (used to measure their effect).
    use_for_path = target.with_name("data_sources_use_for.json")
    if os.environ.get("HARDWARE_SPLICER_ROUTER_ENRICH", "1") != "0" and use_for_path.is_file():
        use_for = json.loads(use_for_path.read_text(encoding="utf-8"))
        data = [{**entry, "use_for": use_for.get(entry.get("name", ""), "")} for entry in data]
    return data


def document_text(source: dict[str, Any]) -> str:
    """Build the searchable text for a catalogue entry."""
    parts = (
        source.get("name", ""),
        source.get("group", ""),
        source.get("subgroup", ""),
        source.get("gives", ""),
        source.get("access", ""),
        source.get("automated_use", ""),
        source.get("licence", ""),
        source.get("use_for", ""),
    )
    return " ".join(str(part).strip() for part in parts if str(part).strip())


def tokenize(text: str) -> list[str]:
    """Lowercase, split on non-alphanumerics, and expand mixed letter/digit tokens.

    Keeps composite tokens such as ``"5v"``, ``"18650"``, and ``"c1043"`` while
    also appending the split parts of mixed tokens (e.g. ``"5"``, ``"v"``).
    """
    tokens: list[str] = []
    for tok in _WORD_RE.findall(text.lower()):
        tokens.append(tok)
        parts = _MIXED_SPLIT_RE.findall(tok)
        if len(parts) > 1:
            tokens.extend(parts)
    return tokens


class BM25Index:
    """Pure-Python Okapi BM25 index over tokenized documents."""

    def __init__(
        self,
        documents: Sequence[str],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.doc_tokens = [tokenize(doc) for doc in documents]
        self.n_docs = len(self.doc_tokens)
        self.doc_lens = [len(toks) for toks in self.doc_tokens]
        self.avgdl = sum(self.doc_lens) / self.n_docs if self.n_docs else 0.0
        self.tf: list[Counter[str]] = [Counter(toks) for toks in self.doc_tokens]

        df: Counter[str] = Counter()
        for counts in self.tf:
            for term in counts:
                df[term] += 1

        self.idf: dict[str, float] = {
            term: math.log(1.0 + (self.n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def score(self, query: str) -> list[float]:
        """Return BM25 scores aligned with the indexed documents."""
        if self.n_docs == 0 or self.avgdl == 0.0:
            return [0.0] * self.n_docs

        q_tokens = tokenize(query)
        scores = [0.0] * self.n_docs
        for term in q_tokens:
            idf = self.idf.get(term)
            if idf is None:
                continue
            for idx, counts in enumerate(self.tf):
                freq = counts.get(term, 0)
                if freq == 0:
                    continue
                dl = self.doc_lens[idx]
                norm = 1.0 - self.b + self.b * (dl / self.avgdl)
                denom = freq + self.k1 * norm
                scores[idx] += idf * (freq * (self.k1 + 1.0)) / denom
        return scores

    def rank(self, query: str) -> list[tuple[int, float]]:
        """Return ``(doc_idx, score)`` sorted by descending score, then index."""
        scores = self.score(query)
        return sorted(
            enumerate(scores),
            key=lambda item: (-item[1], item[0]),
        )


def is_nomic_model(model: str) -> bool:
    """Return True when the embedding model uses nomic search prefixes."""
    return "nomic" in model.lower()


def format_embed_prompt(text: str, *, model: str, is_query: bool) -> str:
    """Apply ``search_document: `` / ``search_query: `` prefixes for nomic models."""
    if is_nomic_model(model):
        prefix = "search_query: " if is_query else "search_document: "
        return f"{prefix}{text}"
    return text


def make_ollama_embedder(
    base_url: str | None = None,
    model: str | None = None,
    *,
    timeout: float = 15.0,
) -> Embedder:
    """Create a callable ``text -> list[float]`` backed by Ollama ``/api/embeddings``."""
    resolved_base = (
        base_url
        or os.environ.get("HARDWARE_SPLICER_EMBED_URL")
        or DEFAULT_EMBED_URL
    ).strip().rstrip("/")
    resolved_model = (
        model
        or os.environ.get("HARDWARE_SPLICER_EMBED_MODEL")
        or DEFAULT_EMBED_MODEL
    ).strip()
    endpoint = f"{resolved_base}/api/embeddings"

    def _embed(prompt: str) -> list[float]:
        payload = json.dumps({"model": resolved_model, "prompt": prompt}).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        vec = body.get("embedding") if isinstance(body, dict) else None
        if not isinstance(vec, list) or not vec:
            raise ValueError(f"Invalid Ollama embedding response from {endpoint}")
        return [float(x) for x in vec]

    return _embed


def _vector_cache_key(model: str, text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"{model}:{digest}"


def load_vector_cache(cache_path: Path) -> dict[str, list[float]]:
    """Read cached document vectors from JSON, returning ``{}`` if absent or invalid."""
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    cleaned: dict[str, list[float]] = {}
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, list) and value:
            try:
                cleaned[key] = [float(x) for x in value]
            except (TypeError, ValueError):
                continue
    return cleaned


def save_vector_cache(cache_path: Path, cache: dict[str, list[float]]) -> None:
    """Persist document vectors to JSON, creating parent directories if needed."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache), encoding="utf-8")


def cosine_similarities(doc_matrix: np.ndarray, query_vec: np.ndarray) -> np.ndarray:
    """Compute cosine similarity between each row of ``doc_matrix`` and ``query_vec``."""
    if doc_matrix.size == 0:
        return np.zeros((0,), dtype=np.float64)
    q_norm = float(np.linalg.norm(query_vec))
    if q_norm == 0.0:
        return np.zeros((doc_matrix.shape[0],), dtype=np.float64)
    d_norms = np.linalg.norm(doc_matrix, axis=1)
    dots = doc_matrix @ query_vec
    denom = d_norms * q_norm
    return np.where(denom > 0.0, dots / np.where(denom > 0.0, denom, 1.0), 0.0)


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[int]],
    *,
    k: int = 60,
) -> list[tuple[int, float]]:
    """Fuse ranked document-index lists using Reciprocal Rank Fusion."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc_idx in enumerate(ranking, start=1):
            scores[doc_idx] = scores.get(doc_idx, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def _format_result(source: dict[str, Any], score: float) -> dict[str, Any]:
    return {
        "name": source["name"],
        "score": float(score),
        "group": source.get("group", ""),
        "gives": source.get("gives", ""),
        "access": source.get("access", ""),
        "automated_use": source.get("automated_use", ""),
        "licence": source.get("licence", ""),
        "checked": bool(source.get("checked", False)),
        "urls": list(source.get("urls", [])),
    }


class SourceRouter:
    """Routes engineering data needs to catalogue sources via BM25, embeddings, or RRF."""

    def __init__(
        self,
        catalogue: Sequence[dict[str, Any]] | None = None,
        *,
        catalogue_path: Path | str | None = None,
        embedder: Embedder | None = None,
        embed_url: str | None = None,
        embed_model: str | None = None,
        cache_path: Path | str | None | object = _UNSET,
        k1: float = 1.5,
        b: float = 0.75,
        rrf_k: int = 60,
    ) -> None:
        self.catalogue = (
            list(catalogue)
            if catalogue is not None
            else load_catalogue(catalogue_path)
        )
        self.documents = [document_text(entry) for entry in self.catalogue]
        self.bm25 = BM25Index(self.documents, k1=k1, b=b)
        self.rrf_k = rrf_k

        self.embed_model = (
            embed_model
            or os.environ.get("HARDWARE_SPLICER_EMBED_MODEL")
            or DEFAULT_EMBED_MODEL
        ).strip()
        self.embed_url = (
            embed_url
            or os.environ.get("HARDWARE_SPLICER_EMBED_URL")
            or DEFAULT_EMBED_URL
        ).strip()
        self._embedder = embedder
        self._doc_matrix: np.ndarray | None = None

        if cache_path is _UNSET:
            self.cache_path = DEFAULT_CACHE_PATH.expanduser() if embedder is None else None
        elif cache_path is None:
            self.cache_path = None
        else:
            self.cache_path = Path(cache_path).expanduser()

    def _get_embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = make_ollama_embedder(
                base_url=self.embed_url,
                model=self.embed_model,
            )
        return self._embedder

    def _ensure_doc_vectors(self) -> np.ndarray:
        if self._doc_matrix is not None:
            return self._doc_matrix
        if not self.documents:
            self._doc_matrix = np.zeros((0, 0), dtype=np.float64)
            return self._doc_matrix

        cache: dict[str, list[float]] = (
            load_vector_cache(self.cache_path) if self.cache_path is not None else {}
        )
        embedder = self._get_embedder()
        vectors: list[list[float]] = []
        dirty = False

        for text in self.documents:
            key = _vector_cache_key(self.embed_model, text)
            vec = cache.get(key)
            if vec is None:
                prompt = format_embed_prompt(text, model=self.embed_model, is_query=False)
                vec = [float(x) for x in embedder(prompt)]
                cache[key] = vec
                dirty = True
            vectors.append(vec)

        if dirty and self.cache_path is not None:
            save_vector_cache(self.cache_path, cache)

        self._doc_matrix = np.asarray(vectors, dtype=np.float64)
        return self._doc_matrix

    def _embed_rank(self, query: str) -> list[tuple[int, float]]:
        doc_matrix = self._ensure_doc_vectors()
        if doc_matrix.size == 0:
            return []
        embedder = self._get_embedder()
        prompt = format_embed_prompt(query, model=self.embed_model, is_query=True)
        q_vec = np.asarray([float(x) for x in embedder(prompt)], dtype=np.float64)
        sims = cosine_similarities(doc_matrix, q_vec)
        return sorted(
            ((idx, float(sims[idx])) for idx in range(len(self.catalogue))),
            key=lambda item: (-item[1], item[0]),
        )

    def route(
        self,
        query: str,
        k: int = 5,
        method: str = "hybrid",
    ) -> dict[str, Any]:
        """Return top-``k`` sources matching ``query`` under ``method``."""
        if method not in ("hybrid", "bm25", "embed"):
            raise ValueError(f"Unknown routing method {method!r}; expected hybrid, bm25, or embed")
        if k < 0:
            raise ValueError(f"k must be non-negative, got {k}")

        fallback = False
        fallback_reason: str | None = None
        effective_method = method

        if method == "bm25":
            ranked = self.bm25.rank(query)
        else:
            try:
                embed_ranked = self._embed_rank(query)
                if method == "embed":
                    ranked = embed_ranked
                else:
                    bm25_ranked = self.bm25.rank(query)
                    bm25_ids = [idx for idx, score in bm25_ranked if score > 0.0]
                    embed_ids = [idx for idx, _ in embed_ranked]
                    ranked = reciprocal_rank_fusion([bm25_ids, embed_ids], k=self.rrf_k)
            except _EMBED_ERRORS as exc:
                fallback = True
                fallback_reason = str(exc) or type(exc).__name__
                effective_method = "bm25"
                ranked = self.bm25.rank(query)

        results = [_format_result(self.catalogue[idx], score) for idx, score in ranked[:k]]
        response: dict[str, Any] = {
            "query": query,
            "method": effective_method,
            "requested_method": method,
            "fallback": fallback,
            "results": results,
        }
        if fallback_reason is not None:
            response["fallback_reason"] = fallback_reason
        return response


def route(
    query: str,
    k: int = 5,
    method: str = "hybrid",
    *,
    catalogue: Sequence[dict[str, Any]] | None = None,
    catalogue_path: Path | str | None = None,
    embedder: Embedder | None = None,
    embed_url: str | None = None,
    embed_model: str | None = None,
    cache_path: Path | str | None | object = _UNSET,
) -> dict[str, Any]:
    """Route a single query to top-``k`` catalogue sources."""
    router = SourceRouter(
        catalogue=catalogue,
        catalogue_path=catalogue_path,
        embedder=embedder,
        embed_url=embed_url,
        embed_model=embed_model,
        cache_path=cache_path,
    )
    return router.route(query, k=k, method=method)


def evaluate_queries(
    eval_items: Sequence[dict[str, Any]],
    *,
    methods: Sequence[str] = ("bm25", "embed", "hybrid"),
    router: SourceRouter | None = None,
    catalogue: Sequence[dict[str, Any]] | None = None,
    embedder: Embedder | None = None,
    cache_path: Path | str | None | object = _UNSET,
) -> dict[str, dict[str, Any]]:
    """Compute hit@1, hit@3, recall@5, MRR, and misses@3 per method."""
    active_router = router or SourceRouter(
        catalogue=catalogue,
        embedder=embedder,
        cache_path=cache_path,
    )
    top_k = max(5, len(active_router.catalogue))
    n = len(eval_items)
    report: dict[str, dict[str, Any]] = {}

    for method in methods:
        hit1_sum = 0.0
        hit3_sum = 0.0
        recall5_sum = 0.0
        mrr_sum = 0.0
        misses_at_3: list[str] = []
        fallback_count = 0

        for item in eval_items:
            query = item["query"]
            relevant = set(item.get("relevant", []))
            best = item.get("best")
            res = active_router.route(query, k=top_k, method=method)
            ranked = res["results"]
            if res.get("fallback"):
                fallback_count += 1

            if ranked and best is not None and ranked[0]["name"] == best:
                hit1_sum += 1.0

            hit3 = any(r["name"] in relevant for r in ranked[:3])
            if hit3:
                hit3_sum += 1.0
            else:
                misses_at_3.append(query)

            if relevant:
                top5_names = {r["name"] for r in ranked[:5]}
                recall5_sum += len(top5_names & relevant) / len(relevant)

            for rank_idx, r in enumerate(ranked, start=1):
                if r["name"] in relevant:
                    mrr_sum += 1.0 / rank_idx
                    break

        report[method] = {
            "queries": n,
            "hit@1": hit1_sum / n if n else 0.0,
            "hit@3": hit3_sum / n if n else 0.0,
            "recall@5": recall5_sum / n if n else 0.0,
            "mrr": mrr_sum / n if n else 0.0,
            "misses_at_3": misses_at_3,
            "fallback_count": fallback_count,
        }

    return report


def _format_eval_report(report: dict[str, dict[str, Any]]) -> str:
    lines: list[str] = []
    for method, stats in report.items():
        lines.append(
            f"[{method}] queries={stats['queries']} "
            f"hit@1={stats['hit@1']:.3f} "
            f"hit@3={stats['hit@3']:.3f} "
            f"recall@5={stats['recall@5']:.3f} "
            f"MRR={stats['mrr']:.3f}"
            + (
                f" (fallback={stats['fallback_count']})"
                if stats["fallback_count"]
                else ""
            )
        )
        misses = stats["misses_at_3"]
        if misses:
            lines.append(f"  misses@3 ({len(misses)}):")
            for q in misses:
                lines.append(f"    - {q}")
        else:
            lines.append("  misses@3 (0)")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for routing queries and evaluating routing methods."""
    parser = argparse.ArgumentParser(prog="python -m hardware_splicer.source_router")
    subparsers = parser.add_subparsers(dest="command", required=True)

    route_parser = subparsers.add_parser("route", help="Route a single engineering query")
    route_parser.add_argument("query")
    route_parser.add_argument("--method", default="hybrid", choices=("hybrid", "bm25", "embed"))
    route_parser.add_argument("--k", type=int, default=5)

    eval_parser = subparsers.add_parser("eval", help="Evaluate routing methods on a query JSON file")
    eval_parser.add_argument("eval_file", type=Path)
    eval_parser.add_argument("--methods", default="bm25,embed,hybrid")

    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "route":
        out = route(args.query, k=args.k, method=args.method)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    eval_items = json.loads(args.eval_file.read_text(encoding="utf-8"))
    methods = [m.strip() for m in args.methods.split(",") if m.strip()]
    report = evaluate_queries(eval_items, methods=methods)
    print(_format_eval_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
