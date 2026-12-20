"""Length budgets by how fast the voice really speaks (audit F-06): the rate each dub learns,
the lines said shorter before they are voiced, and a glossary term the rewording keeps."""
import asyncio
import json
import logging
from types import SimpleNamespace

import voxa
from voxa import GlossaryTerm as T


def test_a_rate_is_learnt_from_the_last_dubs_of_that_voice_and_language(tmp_path):
    path = tmp_path / "rates.json"
    assert voxa.learnt_speech_rate("voxcpm", "tr", path) is None
    for rate in (16.0, 17.0, 30.0):
        voxa.record_speech_rate("voxcpm", "tr-TR", rate, path)
    assert voxa.learnt_speech_rate("voxcpm", "tr", path) == 17.0          # the median
    assert voxa.learnt_speech_rate("chatterbox", "tr", path) is None
    for _ in range(voxa.RATE_RUNS_KEPT):
        voxa.record_speech_rate("voxcpm", "tr", 12.0, path)
    assert json.loads(path.read_text())["voxcpm:tr"] == [12.0] * voxa.RATE_RUNS_KEPT
    path.write_text("not json")
    assert voxa.learnt_speech_rate("voxcpm", "tr", path) is None
    voxa.record_speech_rate("voxcpm", "tr", 15.0, path)                    # starts again
    assert voxa.learnt_speech_rate("voxcpm", "tr", path) == 15.0


def test_a_line_too_long_for_its_time_is_found_before_it_is_voiced():
    segments = [{"text": "x" * 60, "start": 0.0, "end": 2.0},      # 4 s at 15/s into ~2.35 s
                {"text": "short", "start": 3.0, "end": 5.0},
                {"text": "y" * 25, "start": 6.0, "end": 7.0}]       # last: its own 1 s only
    found = dict(voxa.lines_to_shorten(segments, 15.0))
    assert set(found) == {0, 2}
    assert found[0] < 60 and found[2] < 25
    assert voxa.lines_to_shorten(segments, 100.0) == []               # a fast voice fits them


def _args(**kw):
    base = dict(target_lang="tr", translator="openai", openai_model="m", openai_api_key=None,
                translation_prompt=None, speech_rate=15.0, speech_rate_used=15.0,
                subtitles_only=False, glossary_terms=None)
    return SimpleNamespace(**{**base, **kw})


def test_long_lines_are_said_shorter_before_voicing(monkeypatch):
    asked = []

    def shorten(text, max_chars):
        asked.append(max_chars)
        return text[:max_chars]
    monkeypatch.setattr(voxa, "_line_shortener", lambda args: shorten)
    segments = [{"text": "x" * 60, "start": 0.0, "end": 2.0},
                {"text": "short", "start": 3.0, "end": 5.0}]
    assert voxa.shorten_before_voicing(segments, _args(), logging.getLogger()) == 1
    assert len(segments[0]["text"]) == asked[0] < 60 and segments[1]["text"] == "short"
    # no LLM translator, or subtitles only: nothing changes
    monkeypatch.setattr(voxa, "_line_shortener", lambda args: None)
    assert voxa.shorten_before_voicing(segments, _args(), logging.getLogger()) == 0
    monkeypatch.setattr(voxa, "_line_shortener", lambda args: shorten)
    assert voxa.shorten_before_voicing([{"text": "x" * 60, "start": 0.0, "end": 2.0}],
                                       _args(subtitles_only=True), logging.getLogger()) == 0


def test_a_rewording_that_drops_a_glossary_term_is_not_used(monkeypatch):
    answers = iter(["⟦1⟧'ye kısa", "kısa ama terimsiz"])
    asked = []

    def plain(text, max_chars):
        asked.append(text)
        return next(answers)
    monkeypatch.setattr(voxa, "_plain_shortener", lambda args: plain)
    shorten = voxa._line_shortener(_args(glossary_terms=[T("POC", "POC")]))
    long_line = "POC'ye gönderilen uzun mu uzun bir satır"
    assert shorten(long_line, 20) == "POC'ye kısa"
    assert asked == ["⟦1⟧'ye gönderilen uzun mu uzun bir satır"]
    assert shorten(long_line, 20) is None


def test_placing_lines_measures_how_fast_the_voice_spoke(tmp_path, monkeypatch):
    import numpy as np
    import soundfile as sf
    monkeypatch.setattr(voxa, "_TIMING", voxa._TimingRun())

    def render(i, text, final_file, target):
        sf.write(str(final_file), 0.3 * np.ones(24000, "float32"), 24000)     # 1.0 s
        return True
    subs = [voxa.Subtitle(i + 1, voxa._seconds_to_subtime(i * 3.0),
                          voxa._seconds_to_subtime(i * 3.0 + 2.0), "a" * 15) for i in range(2)]
    asyncio.run(voxa.synthesize_timeline(
        subs, engine="test", prefix="t", sample_rate=24000, work_dir=tmp_path, concat_list=[],
        temp_files=[], render=render, text_of=lambda s: s.text, desc="t", media_ms=7000))
    assert [round(r) for r in voxa._TIMING.rates] == [15, 15]


def _dry_run(tmp_path, monkeypatch, capsys, *argv):
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x" * 10)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(voxa, "_check_runtime_deps", lambda: True)
    monkeypatch.setattr(voxa, "_check_external_tools", lambda: True)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(voxa.sys, "argv", ["voxa", str(video), "--dry-run", "--target_lang",
                                           "tr", "--translator", "openai", "--tts", "edge",
                                           "--env-file", str(tmp_path / "none.env"), *argv])
    asyncio.run(voxa.main())
    return capsys.readouterr().out


def test_a_dub_budgets_by_the_learnt_rate_unless_one_is_given(tmp_path, monkeypatch, capsys):
    assert "~15 chars/s length budget)" in _dry_run(tmp_path, monkeypatch, capsys)
    voxa.record_speech_rate("edge", "tr", 17.5)
    out = _dry_run(tmp_path, monkeypatch, capsys)
    assert "~17.5 chars/s length budget, learnt from edge's dubs)" in out
    out = _dry_run(tmp_path, monkeypatch, capsys, "--speech-rate", "13")
    assert "~13 chars/s length budget)" in out


def test_segments_with_more_words_than_their_time_are_dropped():
    # the last 1.4 s of the 10-minute test video, as faster-whisper turbo heard it
    heard = [{"start": 596.64, "end": 600.34,
              "text": " When every clip is placed, Voxa joins them into one long track."},
             {"start": 600.34, "end": 600.36, "text": " People from the ac."},
             {"start": 600.36, "end": 600.42, "text": " Tom pounds a bird no longer waits."},
             {"start": 600.44, "end": 600.46, "text": " Theenders nowpack."},
             {"start": 601.62, "end": 601.70, "text": " On his back only puts unlock the JK."},
             {"start": 602.0, "end": 602.0, "text": " Yes."},             # kept: 3 letters
             {"start": 603.0, "end": 603.6, "text": " Absolutely, right."}]
    kept = voxa.drop_unspeakable_segments(heard)
    assert [k["start"] for k in kept] == [596.64, 602.0, 603.0]
