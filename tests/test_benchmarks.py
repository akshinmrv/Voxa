"""The benchmark harness's pure parts (benchmarks/run.py, benchmarks/make_media.py), and the
synthesis numbers RunMetrics now records for it."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "benchmarks" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run = _load("run")
media = _load("make_media")


# ── names ──

@pytest.mark.parametrize("text,term,n", [
    ("Whisper listens, and Whisper writes.", "Whisper", 2),
    ("Whisper'ı və Piper'i işlədir.", "Whisper", 1),          # a Turkish/Azerbaijani suffix
    ("Voxa leans on FF mpeg for audio.", "FFmpeg", 1),        # split by transcription
    ("Models from HuggingFace and Hugging Face.", "Hugging Face", 2),
    ("A rapid change.", "API", 0),                            # not inside another word
    ("Two APIs and an API.", "API", 2),
    ("Ein leises Flüstern.", "Whisper", 0),                   # translated: lost
    ("Visual Studio Code und Visual Studio.", "Visual Studio Code", 1),
    ("", "Voxa", 0),
    ("Written for Vox as benchmarks.", "Voxa", 0),           # a word split in two: not heard
    ("Written for Voxa's benchmarks.", "Voxa", 1),
    ("Models on Hugging Faces.", "Hugging Face", 1),
])
def test_count_term(text, term, n):
    assert run.count_term(text, term) == n


def test_asr_heard_counts_each_use_at_most_once():
    got = run.asr_heard(["Whisper and FFmpeg.", "Whisper again."],
                        ["whisper and ff mpeg", "whisper whisper whisper"],
                        ["Whisper", "FFmpeg", "Ollama"])
    assert got["said"] == 3 and got["heard"] == 3 and got["rate"] == 1.0
    assert "Ollama" not in got["terms"]                       # never said: not counted


def test_translation_kept_names_what_was_lost():
    pairs = [("Whisper runs on PyTorch.", "Whisper läuft auf PyTorch."),
             ("Windows and Slack.", "Fenster und Slack.")]
    got = run.translation_kept(pairs, ["Whisper", "PyTorch", "Windows", "Slack"])
    assert (got["used"], got["kept"]) == (4, 3)
    assert got["missed"] == ["Windows"]
    assert got["rate"] == 0.75


def test_glossary_terms_are_all_in_the_script():
    script = (ROOT / "benchmarks" / "script_en.txt").read_text(encoding="utf-8")
    terms = json.loads((ROOT / "benchmarks" / "glossary.json").read_text())["terms"]
    assert len(terms) == len(set(terms)) == 50
    assert all(run.count_term(script, t) >= 2 for t in terms)


# ── the machine ──

def test_cpu_stat_v2_and_v1():
    v2 = "usage_usec 100\nnr_periods 200\nnr_throttled 50\nthrottled_usec 9000\n"
    v1 = "nr_periods 10\nnr_throttled 1\nthrottled_time 123456\n"
    assert run.parse_cpu_stat(v2)["nr_throttled"] == 50
    assert run.parse_cpu_stat(v1) == {"nr_periods": 10, "nr_throttled": 1,
                                      "throttled_time": 123456}


def test_read_cpu_stat_takes_the_first_with_throttling(tmp_path):
    (tmp_path / "a").write_text("usage_usec 1\n")
    (tmp_path / "b").write_text("nr_periods 4\nnr_throttled 2\n")
    assert run.read_cpu_stat([str(tmp_path / "missing"), str(tmp_path / "a"),
                              str(tmp_path / "b")]) == {"nr_periods": 4, "nr_throttled": 2}
    assert run.read_cpu_stat([str(tmp_path / "missing")]) is None


def test_throttling_delta():
    got = run.throttling({"nr_periods": 100, "nr_throttled": 10},
                         {"nr_periods": 300, "nr_throttled": 60})
    assert got == {"nr_throttled": 50, "nr_periods": 200, "throttled_pct": 25.0}
    assert run.throttling(None, {"nr_throttled": 1})["throttled_pct"] is None


def test_parse_dmon_reads_the_sm_column():
    text = ("# gpu    sm   mem   enc   dec   jpg   ofa\n"
            "# Idx     %     %     %     %     %     %\n"
            "    0    45    12     0     0     -     -\n"
            "    0     -     3     0     0     -     -\n"
            "    0    97    40     0     0     -     -\n")
    assert run.parse_dmon(text) == [45.0, 97.0]
    assert run.parse_dmon("") == []


def test_parse_dmon_reads_the_whole_gpus_memory():
    text = ("# gpu    sm   mem   enc   dec   jpg   ofa    fb  bar1  ccpm\n"
            "# Idx     %     %     %     %     %     %    MB    MB    MB\n"
            "    0     0     0     0     0     0     0  6787     5     0\n"
            "    0   100    41     0     0     0     0 29341     5     0\n")
    assert run.parse_dmon(text, "fb") == [6787.0, 29341.0]
    assert run.parse_dmon(text) == [0.0, 100.0]


def test_p95_and_summary():
    assert run.p95([]) is None
    assert run.p95([5]) == 5
    assert run.p95(list(range(1, 101))) == 95
    assert run.summarize([10, 20, 30]) == {"avg": 20.0, "p95": 30, "samples": 3}


# ── scenarios and the report ──

def _job(total, synth, lines, med, mx, flagged=0, threads=4):
    return {"status": "done", "stages": {"transcription": {"seconds": 10.0},
                                         "synthesis": {"seconds": synth}},
            "total_seconds": total, "lines": lines, "sec_per_line": synth / lines,
            "drift_ms": {"median": med, "max": mx}, "flagged": flagged, "threads": threads,
            "device": "cuda", "peak_memory_mb": 900, "peak_vram_mb": None}


def test_combine_averages_dubs_and_keeps_the_worst_drift():
    got = run.combine([_job(100, 60, 30, 100, 300), _job(120, 80, 30, 200, 900, flagged=2),
                       None], wall=130, media_seconds=180)
    assert got["dubs"] == 3 and got["done"] == 2
    assert got["stages_mean_seconds"]["synthesis"] == 70.0
    assert got["stages_mean_seconds"]["assembly"] is None
    assert got["drift_ms"] == {"median": 150.0, "max": 900}
    assert got["flagged_per_dub"] == 1.0                     # 0 and 2
    assert got["wall_seconds_per_video_minute"] == round(130 / 9, 2)
    assert got["peak_vram_mb"] is None and got["threads_per_dub"] == [4]


def test_a_scenario_not_built_yet_is_refused_without_running(capsys, monkeypatch):
    monkeypatch.setitem(run.SCENARIOS, "B9", {"jobs": 1, "share": True, "unavailable": True,
                                              "about": "later"})
    assert run.main(["run", "--scenario", "B9", "--video", "x", "--lang", "de"]) == 2
    assert "isn't built yet" in capsys.readouterr().out


def test_b4_and_b5_run_their_dubs_with_the_engine_pool():
    assert run.SCENARIOS["B4"]["pool"] and run.SCENARIOS["B4"]["jobs"] == 3
    assert run.SCENARIOS["B5"]["one_after_another"] and run.SCENARIOS["B5"]["jobs"] == 2


def test_change_shows_percent_against_the_baseline():
    assert run.change(None, 5) == "–"
    assert run.change(150, 100) == "150 (+50%)"
    assert run.change(100, 100) == "100 (+0%)"
    assert run.change(7, None) == "7"


def _result(scenario, wall, started, label=None, gpu="G, 595.1, 80 GB", os_name="Linux"):
    return {"scenario": scenario, "started": started, "lang": "de", "tts": "voxcpm",
            "quality_gate": True, "video": {"id": "talk-03m"}, "label": label,
            "machine": {"cpu": "X", "gpu": gpu, "os": os_name, "cpu_quota": 31.1},
            "summary": {"wall_seconds": wall, "drift_ms": {"median": 1, "max": 2}},
            "terms": {"translator": "ollama", "asr": {"heard": 99, "said": 100},
                      "translation": {"kept": 90, "used": 100, "missed": ["Windows"]}}}


def test_report_puts_scenarios_side_by_side():
    md = run.report([_result("B1", 100, "2026-12-18T10:00"),
                     _result("B3", 80, "2026-12-18T11:00"), {"video": "terms only"}])
    assert "| Metric | B1 | B3 |" in md
    assert "| Wall time (s) | 100 (+0%) | 80 (-20%) |" in md
    assert "heard 99/100, kept in translation 90/100; missed: Windows" in md
    assert "- G, 595.1, 80 GB; Linux; CPU quota 31.1" in md
    assert run.report([]).endswith("No results yet.\n")


def test_a_repeated_run_shows_its_mean_and_range_not_only_the_last():
    md = run.report([_result("B1", 250, "2026-12-19T11:06"), _result("B1", 290, "2026-12-19T11:24"),
                     _result("B3", 340, "2026-12-19T11:18")])
    assert "| Wall time (s) | 270 [250–290, n=2] (+0%) | 340 (+26%) |" in md
    assert "| Drift max (ms) | 2 [n=2] (+0%) | 2 (+0%) |" in md


def test_a_later_change_gets_its_own_columns_on_another_pod():
    md = run.report([_result("B1", 250, "2026-12-19T11:06"),
                     _result("B3", 340, "2026-12-19T11:18"),
                     # after the change: another pod, another driver and kernel, same GPU
                     _result("B3", 300, "2026-12-20T09:00", label="abc1234",
                             gpu="G, 600.0, 80 GB", os_name="Linux-6.9"),
                     _result("B3", 280, "2026-12-20T09:30", label="abc1234",
                             gpu="G, 600.0, 80 GB", os_name="Linux-6.9")])
    assert md.count("## talk-03m") == 1
    assert "| Metric | B1 | B3 | B3 @abc1234 |" in md
    assert "| Wall time (s) | 250 (+0%) | 340 (+36%) | 290 [280–300, n=2] (+16%) |" in md


@pytest.mark.parametrize("values, baseline, text", [
    ([None], 5, "–"), ([7], None, "7"), ([150], 100, "150 (+50%)"),
    ([1, 3], 2, "2 [1–3, n=2] (+0%)"), ([4, 4], None, "4 [n=2]")])
def test_cell(values, baseline, text):
    assert run.cell(values, baseline) == text


def test_small_values_keep_their_digits_and_changes_use_unrounded_numbers():
    # a cost of 0.015 a minute, the mean of two runs: not 0.02
    assert run.cell([0.015, 0.0151], 0.0291) == "0.0151 [0.015–0.0151, n=2] (-48%)"
    # the baseline is the mean of its own runs, so it shows +0% against itself
    md = run.report([_result("B1", 0.029, "2026-12-19T11:06"),
                     _result("B1", 0.0292, "2026-12-19T11:24")])
    assert "| Wall time (s) | 0.0291 [0.029–0.0292, n=2] (+0%) |" in md
    assert run.change(10.38, 10.43) == "10.38 (+0%)"  # not -0%
    assert run.change(2.5249, 3.75) == "2.52 (-33%)"


# ── the videos ──

def test_parse_script_attaches_each_line_to_its_slide():
    lines = media.parse_script("# One | first\nHello.\n\nAgain.\n# Two\nBye.\n")
    assert [(x["text"], x["title"], x["sub"]) for x in lines] == [
        ("Hello.", "One", "first"), ("Again.", "One", "first"), ("Bye.", "Two", "")]


def test_lay_out_and_take_until():
    spans = media.lay_out([2.0, 3.0, 1.0], lead=0.5, gap=1.0)
    assert spans == [(0.5, 2.5), (3.5, 6.5), (7.5, 8.5)]
    assert media.take_until(spans, 6) == 2
    assert media.take_until(spans, 100) == 3


def test_manifest_names_three_videos_with_fingerprints():
    manifest = json.loads((ROOT / "benchmarks" / "manifest.json").read_text())
    ids = [v["id"] for v in manifest["videos"]]
    assert ids == ["talk-03m", "talk-10m", "talk-30m"]
    for v in manifest["videos"]:
        assert len(v["sha256"]) == 64 and v["file"] == f"media/{v['id']}.mp4"


# ── RunMetrics: the synthesis numbers ──

def test_run_metrics_records_lines_drift_and_flags():
    import voxa
    clock = iter([0.0, 0.0, 10.0, 10.0, 70.0, 80.0]).__next__
    m = voxa.RunMetrics(clock=clock)
    m.stage("transcription")
    m.stage("synthesis")
    m.note_synthesis(4, [-5.0, 100.0, 300.0, 200.0], flagged=1, checked=4)
    got = m.report(0)
    assert got["lines"] == 4
    assert got["sec_per_line"] == 15.0                       # 60 s of synthesis / 4 lines
    assert got["drift_ms"] == {"median": 150, "max": 300}     # early counts as 0
    assert (got["flagged"], got["checked"]) == (1, 4)


def test_run_metrics_without_synthesis_leaves_them_empty():
    import voxa
    m = voxa.RunMetrics(clock=iter([0.0, 0.0, 5.0, 5.0]).__next__)
    m.stage("synthesis", skipped=True)
    m.note_synthesis(3, [], flagged=None, checked=0)
    got = m.report(0)
    assert got["sec_per_line"] is None                        # taken from an earlier run
    assert got["drift_ms"] == {"median": None, "max": None}
    assert got["flagged"] is None


def test_glossary_runs_give_voxa_the_glossarys_terms(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import voxa
    monkeypatch.setattr(run, "HERE", tmp_path)
    (tmp_path / "glossary.json").write_text('{"terms": ["Voxa", "Hugging Face"]}',
                                            encoding="utf-8")
    assert run.glossary_args(SimpleNamespace(glossary=False)) == []
    flag, path = run.glossary_args(SimpleNamespace(glossary=True))
    assert flag == "--glossary"
    assert [t.source for t in voxa.load_glossary(path)] == ["Voxa", "Hugging Face"]
