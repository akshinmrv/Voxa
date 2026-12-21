"""Only Edge speaks with edge-tts: a missing or broken one stops an Edge dub, with the
command that fixes it, and leaves a dub with another voice alone.

A user's aiohttp lost its modules (everything but __init__.py and the compiled parsers), so
`import edge_tts` failed, Voxa counted it among the required packages, and every dub, a
Chatterbox one too, stopped with "Missing required packages: edge_tts"."""
import asyncio
import json
import logging
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import voxa

ROOT = Path(__file__).resolve().parent.parent

BROKEN = ImportError("cannot import name 'hdrs' from partially initialized module 'aiohttp' "
                     "(most likely due to a circular import) (C:\\aiohttp\\__init__.py)",
                     name="aiohttp")


def _args(tts, **extra):
    return SimpleNamespace(translator="google", tts=tts, target_lang="tr",
                           whisper_backend="openai", videos=[], **extra)


@pytest.fixture
def broken_edge(monkeypatch):
    monkeypatch.setattr(voxa, "edge_tts", None)
    monkeypatch.setattr(voxa, "_EDGE_IMPORT_ERROR", BROKEN)
    monkeypatch.setattr(voxa, "_engine_problems", lambda engine, lang: [])


def test_a_broken_edge_names_the_package_that_wont_load(broken_edge):
    problem = voxa.edge_problem()
    assert problem.startswith("Edge can't speak: edge-tts is installed, but the package "
                              "aiohttp won't load (ImportError: cannot import name 'hdrs' "
                              "from partially initialized module 'aiohttp'). Reinstall Voxa: ")
    assert problem.endswith(", or choose another --tts")
    assert "C:\\aiohttp" not in problem


def test_a_missing_edge_says_it_isnt_installed(monkeypatch):
    monkeypatch.setattr(voxa, "edge_tts", None)
    monkeypatch.setattr(voxa, "_EDGE_IMPORT_ERROR",
                        ModuleNotFoundError("No module named 'edge_tts'", name="edge_tts"))
    assert voxa.edge_problem().startswith("Edge can't speak: edge-tts isn't installed. ")


def test_an_edge_that_loads_has_no_problem(monkeypatch):
    monkeypatch.setattr(voxa, "edge_tts", object())
    assert voxa.edge_problem() is None


@pytest.mark.parametrize("tts", ["chatterbox", "voxcpm", "openai", "gemini", "piper"])
def test_a_dub_with_another_voice_isnt_stopped_by_edge(broken_edge, monkeypatch, tts):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert not any("Edge" in p for p in voxa.plan_blockers(_args(tts)))


def test_an_edge_dub_is_stopped_before_it_starts(broken_edge):
    assert any(p.startswith("Edge can't speak") for p in voxa.plan_blockers(_args("edge")))


def test_subtitles_only_dont_need_edge(broken_edge):
    blockers = voxa.plan_blockers(_args("edge", subtitles_only=True))
    assert not any("Edge" in p for p in blockers)


def test_the_edge_adapter_refuses_with_the_fix(broken_edge):
    with pytest.raises(voxa.TTSError) as e:
        asyncio.run(voxa._tts_edge([], _args("edge"), None, None, None,
                                   logging.getLogger("test")))
    assert "aiohttp" in str(e.value) and "Reinstall Voxa" in str(e.value)


def _import_voxa_with(tmp_path, modules):
    """Import voxa in a fresh interpreter whose path starts with the given modules, and say
    what it counted as missing and what Edge's problem is."""
    for name, source in modules.items():
        path = tmp_path / name / "__init__.py"
        path.parent.mkdir(parents=True)
        path.write_text(source, encoding="utf-8")
    code = ("import json, sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]; import voxa; "
            "print(json.dumps({'missing': voxa._MISSING_DEPS, 'problem': voxa.edge_problem()}))")
    out = subprocess.run([sys.executable, "-c", code, str(tmp_path), str(ROOT)],
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_an_edge_whose_dependency_is_broken_is_not_a_missing_required_package(tmp_path):
    # The user's case: edge-tts there, aiohttp half gone.
    got = _import_voxa_with(tmp_path, {
        "edge_tts": "from voxa_test_aiohttp import ClientSession\n",
        "voxa_test_aiohttp": "from . import hdrs as hdrs\n",
    })
    assert "edge_tts" not in got["missing"]
    assert "the package voxa_test_aiohttp won't load" in got["problem"]


def test_an_edge_that_raises_something_else_on_import_is_caught(tmp_path):
    got = _import_voxa_with(tmp_path, {"edge_tts": "raise RuntimeError('damaged')\n"})
    assert "edge_tts" not in got["missing"]
    assert got["problem"].startswith("Edge can't speak: edge-tts won't load "
                                     "(RuntimeError: damaged). ")
