"""The glossary (audit F-05): names and terms held out of the translation as marks and put
back after it, with the suffix the target language puts on a name, and a line that lost a
mark translated again."""
import asyncio
import logging
from types import SimpleNamespace

import pytest

import voxa
from voxa import GlossaryTerm as T


def test_a_glossary_has_terms_kept_as_written_and_terms_rendered_otherwise():
    text = """# names
Voxa
  Hugging Face
dubbing => dublaj
voxa
=> nothing
"""
    assert voxa.parse_glossary(text) == [T("Voxa", "Voxa"), T("Hugging Face", "Hugging Face"),
                                         T("dubbing", "dublaj")]


TERMS = [T("Voxa", "Voxa"), T("Hugging Face", "Hugging Face"), T("Face", "Face"),
         T("POC", "POC"), T("ffmpeg", "FFmpeg")]


def test_terms_become_marks_one_per_use_longest_first_whole_words_only():
    masked, targets = voxa.protect_terms(
        "Voxa uses Hugging Face, and voxa's ffmpeg; Voxanet and Facebook don't count.", TERMS)
    assert masked == "⟦1⟧ uses ⟦2⟧, and ⟦3⟧'s ⟦4⟧; Voxanet and Facebook don't count."
    assert targets == ["Voxa", "Hugging Face", "Voxa", "FFmpeg"]
    assert voxa.protect_terms("nothing here", TERMS) == ("nothing here", [])
    assert voxa.protect_terms("Voxa", []) == ("Voxa", [])


@pytest.mark.parametrize("lang, translated, said", [
    ("tr", "⟦1⟧ye gönder", "POC'ye gönder"),
    ("tr", "⟦1⟧'ye gönder", "POC'ye gönder"),
    ("tr", "⟦1⟧’ye gönder", "POC'ye gönder"),
    ("tr", "⟦1⟧ ile", "POC ile"),
    ("az", "⟦1⟧nın səsi", "POC-nın səsi"),
    ("az", "⟦1⟧'nın səsi", "POC-nın səsi"),
    ("en", "⟦1⟧'s voice", "POC's voice"),
    ("de", "⟦1⟧s Stimme", "POCs Stimme"),
])
def test_a_suffix_on_a_term_is_joined_as_the_language_joins_it(lang, translated, said):
    assert voxa.restore_terms(translated, ["POC"], lang) == (said, [])


def test_restoring_says_which_marks_the_translation_lost():
    assert voxa.restore_terms("⟦2⟧ çalışıyor", ["Voxa", "FFmpeg"], "tr") == (
        "FFmpeg çalışıyor", [1])
    assert voxa.restore_terms("⟦7⟧ x", ["Voxa"], "tr") == (" x", [1])   # a mark it made up


def _args(**kw):
    return SimpleNamespace(target_lang="tr", translator="openai", openai_model="m",
                           openai_api_key=None, translation_prompt=None, ollama_model=None, **kw)


def test_a_line_that_lost_a_mark_is_translated_again_once(monkeypatch, caplog):
    segments = [{"text": "Voxa uses ffmpeg.", "start": 0.0, "end": 2.0},
                {"text": "No terms here.", "start": 2.0, "end": 4.0}]
    to_translate, marks = voxa._protect_segments(segments, TERMS)
    assert to_translate[0]["text"] == "⟦1⟧ uses ⟦2⟧." and to_translate[1] is segments[1]
    asked = []

    def again(text, args, source_lang):
        asked.append(text)
        return "⟦1⟧, ⟦2⟧'yi kullanır."
    monkeypatch.setattr(voxa, "_translate_one", again)
    translated = [{"text": "⟦1⟧ kullanır.", "start": 0.0, "end": 2.0},     # lost ⟦2⟧
                  {"text": "Burada terim yok.", "start": 2.0, "end": 4.0}]
    voxa._restore_segments(translated, marks, _args(), None, logging.getLogger())
    assert asked == ["⟦1⟧ uses ⟦2⟧."]
    assert [s["text"] for s in translated] == ["Voxa, FFmpeg'yi kullanır.", "Burada terim yok."]


def test_a_term_lost_twice_is_said_and_the_better_take_kept(monkeypatch, caplog):
    _, marks = voxa._protect_segments([{"text": "Voxa and POC", "start": 0, "end": 1}], TERMS)
    monkeypatch.setattr(voxa, "_translate_one", lambda text, args, src: "⟦1⟧ ve")
    translated = [{"text": "ve", "start": 0, "end": 1}]
    with caplog.at_level(logging.WARNING):
        voxa._restore_segments(translated, marks, _args(), None, logging.getLogger())
    assert translated[0]["text"] == "Voxa ve"
    assert "left out 1 glossary term" in caplog.text and "POC" in caplog.text


def test_the_translators_are_told_to_keep_the_marks():
    seen = []

    def chat(system, user, model, json_mode, key):
        seen.append(system)
        return '{"translations": ["a", "b"]}' if json_mode else "a"
    voxa._llm_translate_chunk(["⟦1⟧ works", "plain"], "Turkish", "tr", "m", chat, None, [])
    voxa._llm_translate_chunk(["plain", "plain"], "Turkish", "tr", "m", chat, None, [])
    voxa._llm_translate_single("⟦1⟧ works", "tr", "m", chat)
    assert voxa.MARKS_RULE in seen[0] and voxa.MARKS_RULE not in seen[1]
    assert voxa.MARKS_RULE in seen[2]


def test_a_glossary_changes_the_translations_signature_only_when_given():
    base = dict(target_lang="tr", translator="google", speech_rate=15.0, llm_batch_size=25,
                parallel=False)

    def own(**kw):
        return voxa._stage_own_params("translation", SimpleNamespace(**base, **kw))
    assert own() == own(glossary_terms=[]) and "glossary" not in own()
    assert own(glossary_terms=[T("Voxa", "Voxa")])["glossary"] == [["Voxa", "Voxa"]]


def _dry_run(tmp_path, monkeypatch, capsys, *argv):
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x" * 10)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(voxa, "_check_runtime_deps", lambda: True)
    monkeypatch.setattr(voxa, "_check_external_tools", lambda: True)
    monkeypatch.setattr(voxa.sys, "argv", ["voxa", str(video), "--dry-run", "--target_lang",
                                           "tr", "--env-file", str(tmp_path / "none.env"),
                                           *argv])
    code = asyncio.run(voxa.main())
    return code, capsys.readouterr().out


def test_a_dry_run_counts_the_glossary_and_a_missing_one_stops_the_run(tmp_path, monkeypatch,
                                                                     capsys):
    glossary = tmp_path / "terms.txt"
    glossary.write_text("Voxa\nPOC\n# not this\n", encoding="utf-8")
    code, out = _dry_run(tmp_path, monkeypatch, capsys, "--glossary", str(glossary))
    assert "keeps 2 glossary terms" in out
    code, out = _dry_run(tmp_path, monkeypatch, capsys, "--glossary", str(tmp_path / "no.txt"))
    assert code == 1 and "Glossary file not found" in out


# ── the console ──

def test_the_console_keeps_a_glossary_and_gives_it_to_every_dub(tmp_path, monkeypatch):
    srv = pytest.importorskip("voxa_server")
    from fastapi.testclient import TestClient
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    try:
        client = TestClient(srv.app)
        assert client.get("/api/settings").json()["translation"]["glossary"] is None
        saved = client.put("/api/settings",
                           json={"translation": {"glossary": "Voxa\nPOC => P.O.C."}}).json()
        assert saved["translation"]["glossary"] == "Voxa\nPOC => P.O.C."
        too_long = client.put("/api/settings", json={"translation": {
            "glossary": "x" * (srv.GLOSSARY_MAX_CHARS + 1)}})
        assert too_long.status_code == 422
    finally:
        srv.app.dependency_overrides.pop(srv.require_local, None)

    job_dir = tmp_path / "job"
    job_dir.mkdir()
    args = srv.glossary_args(srv.read_settings(), job_dir)
    assert args == ["--glossary", str(job_dir / "glossary.txt")]
    assert voxa.load_glossary(args[1]) == [T("Voxa", "Voxa"), T("POC", "P.O.C.")]
    assert srv.glossary_args({"translation": {"glossary": "# only a comment"}}, job_dir) == []
    assert srv.glossary_args({}, job_dir) == []
