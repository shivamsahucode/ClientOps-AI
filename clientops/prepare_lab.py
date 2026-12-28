"""Explicit one-time download of public, hash-pinned sources and tests. No scripts run."""

import hashlib

import httpx

from .blind_lab import CACHE, TARGETS


def main():
    with httpx.Client(timeout=30, trust_env=False, follow_redirects=True) as client:
        for name, (_, repo, revision, source, tests) in TARGETS.items():
            for path, digest in {"index.js": source, **tests}.items():
                dest = CACHE / name / path
                if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
                    continue
                raw = (
                    client.get(f"https://raw.githubusercontent.com/{repo}/{revision}/{path}")
                    .raise_for_status()
                    .content
                )
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError(f"Unexpected bytes at {repo}/{path}")
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(raw)
            print("Verified", name)


if __name__ == "__main__":
    main()
