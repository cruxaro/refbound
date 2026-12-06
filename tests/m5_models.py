"""Deterministic model substitutes for subprocess tests only."""

import os
import struct
import sys
import time
from collections.abc import Sequence

import refbound.mcp_server as server
from refbound.cli import main
from refbound.embeddings import Embedded, Embedder
from refbound.reranker import Relevance, Reranker

VECTOR = Embedded(struct.pack("=384f", 1, *([0] * 383)), False)


def run() -> None:
    seen_embed: set[Embedder] = set()
    seen_rank: set[Reranker] = set()

    def embed(self: Embedder, documents: Sequence[bytes], *, query: bool = False) -> list[Embedded]:
        if self not in seen_embed:
            seen_embed.add(self)
            print("loaded embedding substitute", file=sys.stderr, flush=True)
            if "mcp" in sys.argv:
                print("diverted model stdout")
        if documents and b"slowrequest" in documents[0]:
            print("native batch started", file=sys.stderr, flush=True)
            time.sleep(0.8)
        return [VECTOR for _ in documents]

    def score(
        self: Reranker, question: str, passages: Sequence[str], **options: object
    ) -> list[Relevance]:
        if self not in seen_rank:
            seen_rank.add(self)
            print("loaded reranker substitute", file=sys.stderr, flush=True)
        return [Relevance(8.0 - index, False, False) for index, _ in enumerate(passages)]

    setattr(Embedder, "embed", embed)
    setattr(Reranker, "score", score)
    if os.environ.get("REFBOUND_M5_TEST_LIMITS") == "1":
        setattr(server, "_QUERY_SECONDS", 0.20)
        setattr(server, "_RESPONSE_BYTES", 12000)
    try:
        raise SystemExit(main())
    finally:
        print(
            f"models initialized: {len(seen_embed)}/{len(seen_rank)}", file=sys.stderr, flush=True
        )


if __name__ == "__main__":
    run()
