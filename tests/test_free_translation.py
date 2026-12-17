"""The free translation path (audit WP-03): Google is told the video's language, reads lines in
blocks, is asked again after a growing wait and left alone once it refuses; Ollama shortens a
line that is too long for its time. Nothing here reaches a network."""
import json

import pytest

import voxa


@pytest.fixture(autouse=True)
def calm(monkeypatch):
    """No real waiting, no randomness, and no refusal left over from another test."""
    waits = []
    monkeypatch.setattr(voxa, "_sleep", waits.append)
    monkeypatch.setattr(voxa.random, "uniform", lambda a, b: 0.0)
    voxa._google_refusal(False)
    yield waits
    voxa._google_refusal(False)


class TooManyRequests(Exception):
    pass


class FakeGoogle:
    """GoogleTranslator: records what it was asked, answers "T:<line>" for each line."""
    calls = []
    refuse = False
    drop_a_line = False
    known = {"auto", "az", "en", "tr", "zh-CN", "iw"}

    def __init__(self, source, target):
        if source not in self.known:
            raise ValueError(f"{source} is not supported")
        self.source, self.target = source, target

    def translate(self, text):
        FakeGoogle.calls.append((self.source, self.target, text))
        if FakeGoogle.refuse:
            raise TooManyRequests("Server Error: You made too many requests to the server")
        lines = [f"T:{line}" for line in text.split("\n")]
        if FakeGoogle.drop_a_line and len(lines) > 1:
            lines = lines[:-1]
        return "\n".join(lines)


@pytest.fixture
def google(monkeypatch):
    FakeGoogle.calls, FakeGoogle.refuse, FakeGoogle.drop_a_line = [], False, False
    monkeypatch.setattr(voxa, "GoogleTranslator", FakeGoogle)
    monkeypatch.setattr(voxa, "translate_ollama", lambda text, *a, **k: text)
    return FakeGoogle


# ── the language Google is told ──

@pytest.mark.parametrize("given, code", [(None, "auto"), ("", "auto"), ("az", "az"),
                                         ("AZ", "az"), ("zh", "zh-CN"), ("he", "iw"),
                                         ("pt-BR", "pt-BR")])
def test_google_is_told_the_language_in_its_own_code(given, code):
    assert voxa.google_source(given) == code


def test_a_language_google_does_not_know_is_left_to_it_to_guess(google):
    voxa.translate_with_retry("Salam", "en", "google", "llama3", source_lang="xx")
    assert google.calls[0][0] == "auto"


# ── blocks ──

def test_lines_go_to_google_in_blocks_that_stay_under_its_limit():
    texts = ["a" * 100] * 10 + ["b" * 5000] + ["c"]
    blocks = voxa.google_blocks(texts, block_chars=450)
    assert blocks[0] == [0, 1, 2, 3]                   # 4 × 101 characters fit in 450
    assert [11] in blocks and [10] in blocks           # a long line goes alone
    assert sorted(i for b in blocks for i in b) == list(range(len(texts)))


def test_a_block_is_one_request_and_each_line_keeps_its_place(google):
    texts = [f"line {i}" for i in range(30)]
    out = voxa.translate_google_lines(texts, "en", "az")
    assert out == [f"T:line {i}" for i in range(30)]
    assert len(google.calls) == 1
    source, target, text = google.calls[0]
    assert (source, target) == ("az", "en") and text.count("\n") == 29


def test_a_line_break_inside_a_line_does_not_shift_the_others(google):
    out = voxa.translate_google_lines(["one\ntwo", "three"], "en", "az")
    assert out == ["T:one two", "T:three"]


def test_a_block_that_comes_back_short_is_asked_line_by_line(google):
    google.drop_a_line = True
    out = voxa.translate_google_lines(["a", "b", "c"], "en", "az")
    assert out == ["T:a", "T:b", "T:c"]
    assert len(google.calls) == 1 + 3


# ── waiting and refusing ──

def test_a_failing_translator_is_asked_again_after_a_growing_wait(monkeypatch, calm):
    answers = iter([RuntimeError("timeout"), RuntimeError("timeout"), "Hello"])

    class Flaky(FakeGoogle):
        def translate(self, text):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer
    monkeypatch.setattr(voxa, "GoogleTranslator", Flaky)
    assert voxa.translate_with_retry("Salam", "en", "google", "llama3", source_lang="az") \
        == "Hello"
    assert calm == [voxa.TRANSLATE_BACKOFF_S, 2 * voxa.TRANSLATE_BACKOFF_S]


def test_once_google_refuses_it_is_not_asked_again(google, calm):
    google.refuse = True
    texts = [f"line {i}" for i in range(5)]
    out = voxa.translate_google_lines(texts, "en", "az", block_chars=20)
    assert out == texts                       # left for the fallback and the untranslated check
    assert len(google.calls) == 1             # the first refusal, then nothing
    assert voxa._GOOGLE_REFUSED is True
    assert calm == []                         # and no waiting on a refusal either
    assert "turned the requests away" in voxa._untranslated_reason("google", "en")


# ── Ollama ──

class _Reply:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


def test_ollama_is_told_the_language_it_translates_from(monkeypatch):
    sent = []

    def post(url, json=None, timeout=None):
        sent.append(json)
        return _Reply({"response": "Hello"})
    monkeypatch.setattr(voxa, "requests", type("R", (), {"post": staticmethod(post)}))
    assert voxa.translate_ollama("Salam", "en", "llama3", "az") == "Hello"
    assert "following Azerbaijani text into English" in sent[0]["prompt"]
    voxa.translate_ollama("Salam", "en", "llama3")
    assert "following text into English" in sent[1]["prompt"]


def test_with_ollama_a_line_too_long_for_its_time_is_said_in_fewer_words(monkeypatch):
    from types import SimpleNamespace
    asked = []

    def post(url, json=None, timeout=None):
        asked.append((url, json))
        return _Reply({"message": {"content": "Qısa sətir."}})
    monkeypatch.setattr(voxa, "requests", type("R", (), {"post": staticmethod(post)}))
    args = SimpleNamespace(translator="ollama", ollama_model="qwen3", target_lang="az",
                           translation_prompt="")
    shorten = voxa._line_shortener(args)
    assert shorten is not None
    assert shorten("Bu, öz vaxtına sığmayan çox uzun bir sətirdir.", 20) == "Qısa sətir."
    url, body = asked[0]
    assert url.endswith("/api/chat") and body["model"] == "qwen3"
    assert "at most 20 characters" in body["messages"][0]["content"]
    assert json.dumps(body, ensure_ascii=False).count("Bu, öz vaxtına") == 1


def test_google_has_no_one_to_shorten_with():
    from types import SimpleNamespace
    assert voxa._line_shortener(SimpleNamespace(translator="google")) is None
