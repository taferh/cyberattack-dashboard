"""Sync a pipeline's work folder with Hugging Face datasets (ADR 0028).

- pull: before a run, fetch the source of truth (rdf/), the review queue and the logo cache from the private
  dataset, so merging sees every earlier run.
- push: after a run, upload everything but the derived indexes to the private dataset, and only the
  publication-filtered graph and logos to the public dataset (ADR 0021). Work left for the next run
  (raw/pending/) is replaced, not added to: a run takes over what it pulled (ADR 0039).

Needs huggingface_hub and a token with write access (HF_TOKEN).
"""

from __future__ import annotations

from pathlib import Path

PRIVATE_PATTERNS = ["rdf/**", "review/**", "public/logos/**", "raw/structured/*/**", "raw/pending/**"]  # */**: month caches
PUSH_IGNORE = ["build/index/**", "build/*.nq", "**/*.part"]


def pull(work: Path, private_repo: str) -> list[str]:
    from huggingface_hub import HfApi, snapshot_download

    api = HfApi()
    if not api.repo_exists(private_repo, repo_type="dataset"):
        return []
    path = snapshot_download(private_repo, repo_type="dataset", local_dir=work, allow_patterns=PRIVATE_PATTERNS)
    return sorted(str(p.relative_to(work)) for p in Path(path).rglob("*") if p.is_file())


def push(work: Path, private_repo: str, public_repo: str | None, message: str) -> None:
    from huggingface_hub import HfApi

    api = HfApi()
    api.create_repo(private_repo, repo_type="dataset", private=True, exist_ok=True)
    api.upload_folder(folder_path=work, repo_id=private_repo, repo_type="dataset", ignore_patterns=PUSH_IGNORE,
                      delete_patterns=["raw/pending/**"], commit_message=message)
    if public_repo and (work / "public/public.nt").exists():
        api.create_repo(public_repo, repo_type="dataset", private=False, exist_ok=True)
        api.upload_folder(folder_path=work / "public", repo_id=public_repo, repo_type="dataset",
                          commit_message=message)
