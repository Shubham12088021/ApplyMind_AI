"""Prepare the pinned model or reconcile profiles in the configured database."""
import argparse

from backend.db.connection import build_engine
from backend.retrieval.settings import MODEL, REVISION
from backend.services import Tracker, local_profiles


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download-model", action="store_true", help="Download model files once, then exit")
    parser.add_argument("--user", type=int, help="Limit indexing to one profile")
    parser.add_argument("--rebuild", action="store_true", help="Recheck all source fields and reconstruct FAISS")
    args = parser.parse_args()
    if args.download_model:
        from huggingface_hub import snapshot_download
        snapshot_download(MODEL, revision=REVISION, allow_patterns=["*.json","vocab.txt","model.safetensors"])
        from backend.retrieval.embeddings import get_embedding_dimension
        print("Model ready:", MODEL, get_embedding_dimension())
        return
    from backend.retrieval.service import SemanticSearch
    engine = build_engine()
    try:
        owners = [args.user] if args.user is not None else [owner for owner, _ in local_profiles(engine)]
        for owner in owners:
            search = SemanticSearch(Tracker(engine, owner))
            search.sync(rebuild=args.rebuild)
            print(search.stats())
        if not owners:
            print("No profiles to index.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
