"""Explicit native fixture tool selection, independent of installed binaries."""
from pathlib import Path

import pytest

from examples import native_media_demo as demo
import tiberium_ai.asset_media_probe as probe


def test_explicit_wav_probe_skips_encoder_and_path_discovery(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected discovery or fixture encoding")

    captured = []
    def observe(data, **kwargs):
        captured.append((data, kwargs))
        return {"status": "unavailable", "reason_codes": ["fixture"]}

    monkeypatch.setattr(demo.shutil, "which", forbidden)
    monkeypatch.setattr(demo, "generate_mp4_fixture", forbidden)
    monkeypatch.setattr(probe, "probe_asset_media", observe)
    result = demo.run_demo("wav", ffprobe_executable="/chosen/ffprobe",
                           ffmpeg_executable="/unused/ffmpeg")
    assert captured[0][0] == demo.wav_fixture()
    assert captured[0][1]["executable"] == "/chosen/ffprobe"
    assert result["generation"] is None and result["enriched"] is None


@pytest.mark.parametrize("kind", ["audio-mp4", "video-mp4"])
def test_explicit_mp4_encoder_is_forwarded_without_implicit_fallback(monkeypatch, kind):
    calls = []
    def generate(requested, **kwargs):
        calls.append((requested, kwargs))
        return None, {"status": "unavailable", "reason_codes": ["fixture"]}

    monkeypatch.setattr(demo, "generate_mp4_fixture", generate)
    monkeypatch.setattr(probe, "probe_asset_media", lambda *a, **kw: pytest.fail("probe after failed generation"))
    result = demo.run_demo(kind, ffprobe_executable="/chosen/ffprobe",
                           ffmpeg_executable="/chosen/ffmpeg")
    assert calls == [(kind, {"executable": "/chosen/ffmpeg"})]
    assert result["observation"] is None


def test_explicit_generation_uses_only_selected_encoder(monkeypatch, tmp_path):
    executable = tmp_path / "chosen encoder"
    executable.write_bytes(b"fixture path, never executed")
    calls = []
    def native(argv, **options):
        calls.append((argv, options))
        return {"status": "failed_to_start", "returncode": None, "started": False,
            "stdout_complete": True, "stderr_complete": True, "stdout": b"", "stderr": b"",
            "error": "fixture", "elapsed_ms": 0.0}

    monkeypatch.setattr(demo.shutil, "which", lambda name: pytest.fail("implicit fallback"))
    monkeypatch.setattr(demo, "run_bounded", native)
    data, report = demo.generate_mp4_fixture("video-mp4", executable=str(executable))
    assert data is None and report["status"] == "unavailable"
    assert len(calls) == 1 and calls[0][0][0] == str(executable.resolve())
    assert not Path(calls[0][1]["cwd"]).exists()


def test_explicit_missing_encoder_does_not_search_or_start(monkeypatch, tmp_path):
    monkeypatch.setattr(demo.shutil, "which", lambda name: pytest.fail("implicit fallback"))
    monkeypatch.setattr(demo, "run_bounded", lambda *a, **kw: pytest.fail("unexpected process"))
    data, report = demo.generate_mp4_fixture("audio-mp4", executable=str(tmp_path / "absent"))
    assert data is None and report["status"] == "failed"
    assert report["native_calls"] == []


def test_explicit_missing_probe_does_not_search_or_change_path(monkeypatch, tmp_path):
    import os
    original = os.environ.get("PATH")
    monkeypatch.setattr(demo.shutil, "which", lambda name: pytest.fail("implicit fallback"))
    result = demo.run_demo("wav", ffprobe_executable=str(tmp_path / "absent"))
    assert result["observation"]["status"] == "unavailable"
    assert result["observation"]["native_calls"] == []
    assert os.environ.get("PATH") == original


@pytest.mark.parametrize("field", ["ffprobe_executable", "ffmpeg_executable"])
@pytest.mark.parametrize("value", ["", " padded", "nul\x00.exe", "\ud800", 1, Path("tool")])
def test_invalid_explicit_paths_fail_before_generation(monkeypatch, field, value):
    monkeypatch.setattr(demo, "generate_mp4_fixture", lambda *a, **kw: pytest.fail("generation before validation"))
    with pytest.raises(ValueError):
        demo.run_demo("video-mp4", **{field: value})


def test_cli_forwards_explicit_paths(monkeypatch, capsys):
    captured = []
    def run(kind, **kwargs):
        captured.append((kind, kwargs))
        return {"observation": {"status": "completed"}}

    monkeypatch.setattr(demo, "run_demo", run)
    assert demo.main(["--kind", "wav", "--ffprobe", "/chosen/probe", "--ffmpeg", "/chosen/encoder"]) == 0
    assert captured == [("wav", {"ffprobe_executable": "/chosen/probe", "ffmpeg_executable": "/chosen/encoder"})]
    assert '"completed"' in capsys.readouterr().out


def test_cli_invalid_path_exits_two_without_native_call(monkeypatch, capsys):
    monkeypatch.setattr(demo, "generate_mp4_fixture", lambda *a, **kw: pytest.fail("unexpected generation"))
    with pytest.raises(SystemExit) as exc:
        demo.main(["--kind", "video-mp4", "--ffprobe", ""])
    assert exc.value.code == 2
    assert capsys.readouterr().out == ""
