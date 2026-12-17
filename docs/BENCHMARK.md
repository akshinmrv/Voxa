# Speech quality benchmark

Most dubbing tools ask you to judge the output by ear. Voxa measures it: every synthesized
clip can be transcribed back with a second ASR model and compared against the text that was
supposed to be spoken. The result is a **round-trip word error rate** — 0.00 means the engine
said exactly what it was given, 0.80 means most of it came back wrong.

This is not a measure of how *pleasant* a voice sounds. It measures whether the words survive,
which is what actually breaks in a dub: a voice that does not really cover the target language
mangles it into something an ASR model — and a listener — cannot recover.

## Reproducing it

The clip is Voxa's own demo: a script, slides drawn in code and a synthetic narrator, made by
`scripts/make_demo.py` (it is also at `web/public/demo/original.mp4`). The script writes a
hand-made translation per language on the clip's own timings, and `--translations` voices
those instead of translating, so the run needs no translation service and measures the
speech alone:

```bash
pip install faster-whisper                          # the gate ASR
python scripts/make_demo.py --out demo_build        # Gemini narrates: needs GEMINI_API_KEY
python scripts/benchmark.py \
    --video demo_build/original.mp4 --translations demo_build \
    --langs tr az fr ru es de --engines edge \
    --whisper-model small --gate-model large-v3
```

Without a Gemini key, `--narrator edge` narrates with Edge instead; the clip is then a second
longer and the numbers move by a few hundredths. Leave out `--translations` to translate with
`--translator` (default `google`) instead. The runs share one working directory, so the clip
is transcribed once and only the synthesis is repeated per language.

## Results

**Source:** `web/public/demo/original.mp4` from `scripts/make_demo.py` (narrated by Gemini 3.8
Flash TTS), 19.4 s of English, 4 lines.
**Transcription:** `small` · **Translation:** hand-made (`--translations`) · **Engine:** `edge` ·
**Date:** 2026-12-17

| Language | Gate `base`: flagged | Gate `base`: avg WER | Gate `large-v3`: flagged | Gate `large-v3`: avg WER |
|---|---|---|---|---|
| 🇫🇷 French (`fr`) | 0 / 4 | 0.01 | 0 / 4 | **0.00** |
| 🇩🇪 German (`de`) | 0 / 4 | 0.15 | 0 / 4 | **0.04** |
| 🇹🇷 Turkish (`tr`) | 0 / 4 | 0.18 | 0 / 4 | **0.05** |
| 🇪🇸 Spanish (`es`) | 0 / 4 | 0.09 | 0 / 4 | **0.08** |
| 🇷🇺 Russian (`ru`) | — | — | 0 / 4 | **0.08** |
| 🇦🇿 Azerbaijani (`az`) | **2 / 4** | **0.56** | 0 / 4 | **0.14** |

Russian has no `base` column: during that pass Edge answered the requests for its Russian
voices with no audio. Voxa did what it should, it kept the lines that worked and refused to
make a dub with silent gaps, but there was no complete dub to score. The `large-v3` pass ran
later, when Edge voiced Russian again.

### What this shows

**The gate model matters as much as the voice.** With a `base` gate the Azerbaijani dub looks
broken, two of four lines flagged and a WER of 0.56. The same audio scored by `large-v3` is
at 0.14 with nothing flagged, and Whisper `turbo` writes it down almost word for word (the
differences are spellings such as *mətin* for *mətn*). The voice was fine; the small model
couldn't hear the language. `base` is a sound gate for well-resourced languages and a poor
one for Azerbaijani, so use `small` or larger there before trusting a flag.

With a strong gate the European languages, Russian and Turkish come back nearly intact
(0.00–0.08)
and Azerbaijani is still the hardest, which is the ordering the pipeline is built to surface
rather than hide.

These numbers are for Voxa's default engine, `edge`. The dubs in `web/public/demo/` were made
with Gemini 3.8 Flash TTS instead, in the narrator's voice.

## Limitations — read before quoting these numbers

This is a **pilot run, not an authoritative benchmark.** Specifically:

1. **The sample is four lines.** One misheard word still moves the average a lot. These
   numbers cannot support a confident per-language ranking.
2. **WER is content-dependent.** The script has a brand name ("Voxa") that engines and gates
   treat differently per language; another script would give other numbers for the same
   engine.
3. **One engine, one take.** Comparing `edge` against `openai` needs an API key, and nothing
   here is averaged over repeated runs.
4. **The translations are hand-made**, so they are likely cleaner than a machine
   translation would be. That isolates the speech, which is the point, but it is not what a
   default `google` run produces.

An earlier run (2026-07-18), on a clip that is no longer distributed, recorded `az` + edge at
0.82 with a `base` gate, and an internal one before it 0.41. Read next to the table above,
that is mostly the gate: **a WER figure without its clip, its gate model and its date
attached is not a claim you can defend.**

## Extending it

Adding a language costs one run:

```bash
python scripts/benchmark.py --video clip.mp4 --langs uz --engines edge
```

Useful directions, roughly in order of value:

- **Longer source material** — a 3–5 minute clip with 30+ segments, so a single word stops
  dominating the average.
- **Engine comparison** — `--engines edge openai` on the same clip (needs `OPENAI_API_KEY`).
- **Low-resource languages** — `az`, `ka`, `hy`, `uz`, `kk`, `sw`, `vi`. These are where the
  differences are large and where almost nobody publishes numbers.
- **Gate sensitivity** — `--gate-model base` vs `small` vs `large-v3`. A weak gate model
  misreads a good voice (see Azerbaijani above), so the gate needs calibrating per language.

Contributions of measured numbers are welcome — please include the source clip (or a link to
it) alongside the table so the run can be reproduced.
