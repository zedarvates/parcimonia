"""Fail when vendored plugin copies drift from their recorded sources.

SOURCES.json is the provenance contract of plugins/parcimonia-local: every
vendored file records either a byte-identical library source or an explicit
snapshot digest of the sources it was derived from. This test turns that
manual discipline into a CI gate: editing a source without re-vendoring (or
without recording the new digests) fails the suite instead of silently
creating two divergent implementations.
"""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "parcimonia-local"


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def test_sources_manifest_lists_existing_vendored_files():
    manifest = json.loads((PLUGIN / "SOURCES.json").read_text(encoding="utf-8"))
    vendored = {path.relative_to(PLUGIN).as_posix()
                for path in (PLUGIN / "_vendor").glob("*.py")
                if path.name != "__init__.py"}
    assert set(manifest) == vendored


def test_byte_copies_match_their_library_sources():
    manifest = json.loads((PLUGIN / "SOURCES.json").read_text(encoding="utf-8"))
    for name, record in manifest.items():
        if record.get("project") != "parcimonia":
            continue
        if "source_sha256" in record:
            # Derived subsets are checked against their snapshot digests below.
            continue
        vendored = PLUGIN / name
        source = ROOT / record["source"]
        assert source.is_file(), f"missing declared source {record['source']}"
        assert vendored.read_bytes() == source.read_bytes(), (
            f"{name} diverged from {record['source']}; re-vendor the plugin "
            "copy or record the divergence explicitly."
        )


def test_derived_subsets_track_their_recorded_source_digests():
    manifest = json.loads((PLUGIN / "SOURCES.json").read_text(encoding="utf-8"))
    derived = {name: record for name, record in manifest.items()
               if "source_sha256" in record}
    assert derived, "no derived vendored file declared; update this test's scope"
    for name, record in derived.items():
        for source_name, expected in record["source_sha256"].items():
            source = ROOT / source_name
            assert source.is_file(), f"missing declared source {source_name}"
            assert _digest(source) == expected, (
                f"{source_name} changed since {name} was vendored; "
                "re-vendor the subset or update SOURCES.json deliberately."
            )


def test_adapted_copies_declare_their_upstream_baseline():
    manifest = json.loads((PLUGIN / "SOURCES.json").read_text(encoding="utf-8"))
    for name, record in manifest.items():
        source = ROOT / record["source"]
        if source.is_file() and _digest(source) != record["sha256"]:
            # A local adaptation must name the exact upstream it diverges from.
            assert record.get("upstream_sha256") not in (None, record["sha256"]), (
                f"{name} diverges from its declared source without an "
                "upstream_sha256 baseline."
            )
            assert record.get("local_modifications"), (
                f"{name} diverges from its declared source without recorded "
                "local_modifications."
            )
