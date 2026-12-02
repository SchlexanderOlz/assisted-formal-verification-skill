"""Sources of truth: scan the repo, record the run's sources, snapshot outside folders, report them."""
import json
from pathlib import Path

import pytest

from lpkit import package, review, sources
from lpkit.common import LpError


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "decisions").mkdir(parents=True)
    (root / "docs" / "decisions" / "2026-03-01-policy.md").write_text("# Cancellation policy\nFree up to 24 h.\n")
    (root / "legal").mkdir()
    (root / "legal" / "agb.md").write_text("# AGB\n§ 5 Stornierung, Stand 2026-02-01\n")
    (root / "src" / "content").mkdir(parents=True)
    (root / "src" / "content" / "faq.md").write_text("# FAQ\n")
    (root / "src" / "fees.ts").write_text("export const f = 1\n")
    (root / "node_modules" / "x" / "docs").mkdir(parents=True)
    (root / "node_modules" / "x" / "docs" / "a.md").write_text("# not ours\n")
    (root / "README.md").write_text("# Booking app\n")
    rdir = root / ".lean-proof" / "runs" / "r1"
    rdir.mkdir(parents=True)
    vault = tmp_path / "vault" / "decisions"
    vault.mkdir(parents=True)
    (vault / "2026-05-02-no-show.md").write_text("---\ncreated: 2026-05-02\n---\n# No-show costs 100 %\n")
    (vault / "image.png").write_bytes(b"\x89PNG")
    return root, rdir, vault


def test_scan_finds_intent_folders_and_root_files_but_not_dependencies(repo):
    root, _, _ = repo
    got = {c["path"]: c for c in sources.scan(root)}
    assert {"README.md", "docs", "legal", "src/content"} <= set(got) and not any("node_modules" in p for p in got)
    assert got["docs"]["newest"] == "2026-03-01" and got["docs"]["files"] == 1
    assert "2026-03-01-policy.md: Cancellation policy" in got["docs"]["titles"]


def test_scan_lists_every_root_text_file_except_tooling_and_history(repo):
    root, _, _ = repo
    for name in ("PRODUCT.md", "FEATURES.md", "CHANGELOG.md", "LICENSE.md", "CLAUDE.md", "AGENTS.md", "notes.txt"):
        (root / name).write_text(f"# {name}\n")
    (root / "package.json").write_text("{}")
    got = {c["path"] for c in sources.scan(root) if c["kind"] == "root file"}
    assert got == {"README.md", "PRODUCT.md", "FEATURES.md", "notes.txt"}


def test_outside_folders_are_snapshotted_into_the_run_and_packaged(repo):
    root, rdir, vault = repo
    sources.add(root, rdir, "docs", "docs", "", "scan", "dated decisions")
    e = sources.add(root, rdir, "vault", str(vault), "secondbrain: Efforts/X/decisions", "owner", "owner named it")
    assert e["path"] == ".lean-proof/runs/r1/sources/vault" and e["files"] == 1 and e["newest"] == "2026-05-02"
    assert (rdir / "sources" / "vault" / "2026-05-02-no-show.md").is_file() and not (rdir / "sources" / "vault" / "image.png").exists()
    labelled = sources.intent_sources({"intent": {"sources": ["ignored"]}}, rdir)
    assert labelled == [("docs", "docs"), ("vault", ".lean-proof/runs/r1/sources/vault")]
    sources.skip(rdir, "legal", "terms of another product")
    run = {"sources": sources.load(rdir)}
    text = "\n".join(review.sources_section(run["sources"]))
    assert "`vault` (named by you) | secondbrain: Efforts/X/decisions | 1 | 2026-05-02 | owner named it" in text
    assert "`docs` (found by the scout)" in text and "- `legal`: terms of another product" in text


def test_add_rejects_missing_or_empty_sources(repo):
    root, rdir, vault = repo
    with pytest.raises(LpError, match="does not exist"):
        sources.add(root, rdir, "x", "nope", "", "owner", "r")
    (root / "empty").mkdir()
    with pytest.raises(LpError, match="no text files"):
        sources.add(root, rdir, "x", "empty", "", "owner", "r")
    with pytest.raises(LpError, match="given-by"):
        sources.add(root, rdir, "x", "docs", "", "someone", "r")


def test_without_a_record_the_config_sources_apply_and_connector_entries_wait_for_the_agent(repo):
    _, rdir, _ = repo
    cfg = {"intent": {"sources": ["docs", "secondbrain:Efforts/X/decisions"]}}
    assert sources.intent_sources(cfg, rdir) == [("docs", "docs")]


def test_connector_notes_must_name_their_origin_and_searches_are_reported(repo):
    root, rdir, _ = repo
    snap = rdir / "sources" / "secondbrain"
    snap.mkdir(parents=True)
    (snap / "2026-11-03-buffer.md").write_text("---\norigin: secondbrain:Efforts/X/decisions/buffer.md\ndate: 2026-11-03\n---\n# Buffer\n")
    (snap / "loose.md").write_text("# no front matter\n")
    with pytest.raises(LpError, match="origin:.*loose.md"):
        sources.add(root, rdir, "secondbrain", str(snap), "secondbrain: Efforts/X", "scan", "decisions", from_connector=True)
    (snap / "loose.md").unlink()
    e = sources.add(root, rdir, "secondbrain", str(snap), "secondbrain: Efforts/X", "scan", "decisions", from_connector=True)
    assert e["kind"] == "connector" and e["newest"] == "2026-11-03" and e["path"] == ".lean-proof/runs/r1/sources/secondbrain"
    sources.connector(rdir, "secondbrain", ["booking", "cancellation fee"], "14 notes found, 6 used")
    text = "\n".join(review.sources_section(sources.load(rdir)))
    assert "Connector `secondbrain` searched for “booking”, “cancellation fee”: 14 notes found, 6 used." in text
    sources.connector(rdir, "none", [], "none available in this session")
    assert "Connectors: none available in this session." in "\n".join(review.sources_section(sources.load(rdir)))
