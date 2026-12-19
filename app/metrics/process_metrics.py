"""Process metrics from recent Git history: how often a file changes, how many people
change it, and how many of those changes look like bug fixes.

These are not model inputs (the training datasets have no history). They feed a
separate "hotspot" ranking: risky code that also changes often is where defects tend
to land (change frequency is a strong defect predictor in the literature).
"""
from __future__ import annotations

import re
from collections import defaultdict

RECORD_SEP, FIELD_SEP = "\x1e", "\x1f"
# `git log` format matching parse_log(): one record per commit, then the changed paths.
LOG_FORMAT = f"--format={RECORD_SEP}%H{FIELD_SEP}%ae{FIELD_SEP}%cI{FIELD_SEP}%s"
FIX_PATTERN = re.compile(r"\b(fix(es|ed)?|bug|defect|patch(ed)?|crash|regression|hotfix)\b",
                         re.IGNORECASE)


def parse_log(text: str) -> dict:
    """Parse `git log LOG_FORMAT --name-only` output into per-file process metrics."""
    files: dict[str, dict] = defaultdict(lambda: {"commits": 0, "authors": set(),
                                                  "fix_commits": 0, "last_changed": None})
    n_commits = 0
    oldest = newest = None
    for record in text.split(RECORD_SEP)[1:]:
        header, _, body = record.partition("\n")
        parts = header.split(FIELD_SEP)
        if len(parts) < 4:
            continue
        _sha, author, date, subject = parts[0], parts[1], parts[2], FIELD_SEP.join(parts[3:])
        n_commits += 1
        newest = newest or date  # git log is newest first
        oldest = date
        is_fix = bool(FIX_PATTERN.search(subject))
        for path in filter(None, (line.strip() for line in body.splitlines())):
            f = files[path]
            f["commits"] += 1
            f["authors"].add(author.lower())
            f["fix_commits"] += is_fix
            f["last_changed"] = f["last_changed"] or date
    return {
        "commits_analysed": n_commits,
        "oldest": oldest,
        "newest": newest,
        "files": {p: {**v, "authors": len(v["authors"])} for p, v in files.items()},
    }


if __name__ == "__main__":  # self-check
    sample = (f"{RECORD_SEP}a{FIELD_SEP}x@y{FIELD_SEP}2024-02-01T00:00:00Z{FIELD_SEP}Fix crash in parser\n\n"
              f"src/p.py\nsrc/q.py\n"
              f"{RECORD_SEP}b{FIELD_SEP}Z@y{FIELD_SEP}2024-01-01T00:00:00Z{FIELD_SEP}Add prefix option\n\nsrc/p.py\n")
    out = parse_log(sample)
    assert out["commits_analysed"] == 2 and out["oldest"].startswith("2024-01")
    assert out["files"]["src/p.py"] == {"commits": 2, "authors": 2, "fix_commits": 1,
                                         "last_changed": "2024-02-01T00:00:00Z"}
    assert out["files"]["src/q.py"]["fix_commits"] == 1
    assert not FIX_PATTERN.search("Add prefix option") and FIX_PATTERN.search("hotfix: x")
    print("ok")
