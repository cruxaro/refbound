"""Provision or measure one pinned M0 model using synthetic inputs."""

import argparse
import hashlib
import json
import os
import platform
import resource
import statistics
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

PROCESS_START = perf_counter()
SAMPLES = 20


@dataclass(frozen=True)
class Artifact:
    path: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Model:
    name: str
    repository: str
    revision: str
    files: tuple[Artifact, ...]


TOKENIZER = Artifact(
    "tokenizer.json", 711396, "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
)
TOKENIZER_CONFIG = Artifact(
    "tokenizer_config.json",
    1242,
    "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",
)
MODELS = {
    "embedding": Model(
        "BAAI/bge-small-en-v1.5",
        "Qdrant/bge-small-en-v1.5-onnx-Q",
        "aa8f8b060edb00e03bfdd08813a2949946c8ba55",
        (
            Artifact(
                "model_optimized.onnx",
                66465124,
                "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
            ),
            Artifact(
                "config.json",
                706,
                "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
            ),
            Artifact(
                "special_tokens_map.json",
                695,
                "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
            ),
            TOKENIZER,
            TOKENIZER_CONFIG,
        ),
    ),
    "reranker": Model(
        "Xenova/ms-marco-MiniLM-L-6-v2",
        "Xenova/ms-marco-MiniLM-L-6-v2",
        "a09144355adeed5f58c8ed011d209bf8ee5a1fec",
        (
            Artifact(
                "onnx/model.onnx",
                90992115,
                "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870",
            ),
            Artifact(
                "config.json",
                824,
                "d827779a72d27ae68cf878a6fc2e954542663fe21ca515d9f4783fc96be2d37e",
            ),
            Artifact(
                "special_tokens_map.json",
                125,
                "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3",
            ),
            TOKENIZER,
            TOKENIZER_CONFIG,
        ),
    ),
}


def verify_file(path: Path, artifact: Artifact) -> None:
    if path.stat().st_size != artifact.size:
        raise ValueError(f"Unexpected file size for {path}")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != artifact.sha256:
            raise ValueError(f"SHA-256 mismatch for {path}")


def provision(model: Model, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        for artifact in model.files:
            destination = directory / artifact.path
            if destination.exists():
                verify_file(destination, artifact)
                continue
            url = (
                f"https://huggingface.co/{model.repository}/resolve/{model.revision}/"
                f"{artifact.path}?download=true"
            )
            temporary_file = Path(staging) / "artifact"
            with urlopen(url, timeout=30) as response, temporary_file.open("wb") as output:
                remaining = artifact.size + 1
                while data := response.read(min(remaining, 1024 * 1024)):
                    output.write(data)
                    remaining -= len(data)
            verify_file(temporary_file, artifact)
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary_file.replace(destination)


def measure(kind: str, model: Model, directory: Path) -> dict[str, object]:
    for artifact in model.files:
        verify_file(directory / artifact.path, artifact)

    # ONNX Runtime initializes telemetry during import, before its Python opt-out API is usable.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"

    start = perf_counter()
    import onnxruntime
    from fastembed import TextEmbedding
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    provider = "CPUExecutionProvider"
    if provider not in onnxruntime.get_available_providers():
        raise RuntimeError(f"ONNX Runtime provider unavailable: {provider}")
    documents = ("The configure function accepts a timeout.", "The fixture paints a rectangle.")

    with tempfile.TemporaryDirectory() as cache:
        if kind == "embedding":
            embedder = TextEmbedding(
                model.name,
                cache_dir=cache,
                threads=1,
                providers=[provider],
                specific_model_path=str(directory),
                local_files_only=True,
            )

            def embed() -> list[list[float]]:
                return [vector.tolist() for vector in embedder.embed(documents, batch_size=2)]

            infer: Callable[[], Sequence[object]] = embed
        else:
            reranker = TextCrossEncoder(
                model.name,
                cache_dir=cache,
                threads=1,
                providers=[provider],
                specific_model_path=str(directory),
                local_files_only=True,
            )

            def rerank() -> list[float]:
                return list(reranker.rerank("How do I set a timeout?", documents, batch_size=2))

            infer = rerank

        loaded = perf_counter()
        if kind == "embedding":
            embeddings = embed()
            if len(embeddings) != len(documents) or any(
                len(vector) != 384 or not all(map(isfinite, vector)) for vector in embeddings
            ):
                raise ValueError("Expected two finite 384-dimensional embeddings")
            output: dict[str, object] = {"shape": [2, 384], "finite": True}
        else:
            scores = rerank()
            if len(scores) != len(documents) or not all(map(isfinite, scores)):
                raise ValueError("Expected two finite reranker scores")
            if scores[0] <= scores[1]:
                raise ValueError("Expected the timeout document to rank first")
            output = {"scores": scores, "finite": True}

        first = perf_counter()
        latencies = []
        for _ in range(SAMPLES):
            warm_start = perf_counter()
            infer()
            latencies.append((perf_counter() - warm_start) * 1000)

    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_scale = {"Darwin": 1, "Linux": 1024}.get(platform.system())
    return {
        "model": model.name,
        "revision": model.revision,
        "architecture": platform.machine(),
        "onnxruntime": onnxruntime.__version__,
        "provider": provider,
        "files_bytes": sum(file.size for file in model.files),
        "cold_to_first_ms": (first - PROCESS_START) * 1000,
        "import_and_load_ms": (loaded - start) * 1000,
        "first_inference_ms": (first - loaded) * 1000,
        "warm_samples": SAMPLES,
        "warm_median_ms": statistics.median(latencies),
        "warm_min_ms": min(latencies),
        "warm_max_ms": max(latencies),
        "peak_rss_bytes": peak_rss * rss_scale if rss_scale else None,
        **output,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=tuple(MODELS))
    parser.add_argument("model_root", type=Path)
    parser.add_argument("--provision", action="store_true", help="Download pinned artifacts only")
    args = parser.parse_args()
    model = MODELS[args.kind]
    directory = args.model_root.resolve() / args.kind
    if args.provision:
        provision(model, directory)
    else:
        print(json.dumps(measure(args.kind, model, directory), indent=2))


if __name__ == "__main__":
    main()
