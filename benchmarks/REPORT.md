# Benchmark report

Made by `python benchmarks/run.py report` from `benchmarks/results/*.json`; every number is from a run. Changes are against the first scenario in each table. A column of repeated runs shows their mean, then [lowest–highest, n=runs]. See README.md for the scenarios.

## talk-03m → tr, voxcpm, quality gate, `--whisper_model base`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39

| Metric | B1 | B2 | B3 |
|---|---|---|---|
| Wall time (s) | 270.89 [251.16–290.63, n=2] (+0%) | 462.44 (+71%) | 339.89 (+25%) |
| Wall s per video minute | 88.23 [81.8–94.66, n=2] (+0%) | 50.21 (-43%) | 36.9 (-58%) |
| extract_audio (s, mean) | 0.25 [0.24–0.26, n=2] (+0%) | 0.27 (+8%) | 0.25 (+0%) |
| clean_audio (s, mean) | 0.79 [0.78–0.79, n=2] (+0%) | 0.81 (+3%) | 0.82 (+4%) |
| transcription (s, mean) | 20.95 [20.79–21.12, n=2] (+0%) | 57.75 (+176%) | 15.33 (-27%) |
| merge_sentences (s, mean) | 0 [n=2] | 0.03 | 0 |
| translation (s, mean) | 0 [n=2] | 0 | 0 |
| synthesis (s, mean) | 240.72 [221.21–260.23, n=2] (+0%) | 392.24 (+63%) | 314.07 (+30%) |
| assembly (s, mean) | 3.36 [3.33–3.39, n=2] (+0%) | 3.33 (-1%) | 3.26 (-3%) |
| Seconds per line | 7.77 [7.14–8.39, n=2] (+0%) | 12.65 (+63%) | 10.13 (+30%) |
| GPU sm avg (%) | 20.8 [19.3–22.3, n=2] (+0%) | 45.9 (+121%) | 56.9 (+174%) |
| GPU sm p95 (%) | 99 [n=2] (+0%) | 100 (+1%) | 100 (+1%) |
| CPU throttled (%) | 8.26 [8.23–8.29, n=2] (+0%) | 42.93 (+420%) | 21.26 (+157%) |
| Threads (max) | 1532 [1516–1548, n=2] (+0%) | 4548 (+197%) | 2368 (+55%) |
| Peak memory (MB) | 2518.4 [2511.8–2525, n=2] (+0%) | 2548.4 (+1%) | 2671.2 (+6%) |
| Peak VRAM, voxa process (MB) | 1401.4 [n=2] (+0%) | 1401.4 (+0%) | 1401.4 (+0%) |
| Quality gate flags per dub | 0 [n=2] | 0 | 0 |
| Drift median (ms) | 0 [n=2] | 0 | 0 |
| Drift max (ms) | 17.5 [13–22, n=2] (+0%) | 127 (+626%) | 385 (+2100%) |
| Cost per video minute | 0.05 [0.05–0.0578, n=2] (+0%) | 0.0307 (-39%) | 0.0226 (-55%) |

Names (openai): heard 43/46, kept in translation 44/44

## talk-10m → tr, voxcpm, quality gate, `--whisper_model base`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39

| Metric | B1 | B2 | B3 |
|---|---|---|---|
| Wall time (s) | 477.35 (+0%) | 918.89 (+92%) | 789.13 (+65%) |
| Wall s per video minute | 47.6 (+0%) | 30.54 (-36%) | 26.23 (-45%) |
| extract_audio (s, mean) | 0.82 (+0%) | 0.62 (-24%) | 0.67 (-18%) |
| clean_audio (s, mean) | 2.58 (+0%) | 2.79 (+8%) | 2.59 (+0%) |
| transcription (s, mean) | 35.19 (+0%) | 80.46 (+129%) | 32.31 (-8%) |
| merge_sentences (s, mean) | 0 | 0 | 0 |
| translation (s, mean) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) |
| synthesis (s, mean) | 423.3 (+0%) | 813.29 (+92%) | 731.21 (+73%) |
| assembly (s, mean) | 10.43 (+0%) | 10.6 (+2%) | 10.57 (+1%) |
| Seconds per line | 3.75 (+0%) | 7.2 (+92%) | 6.47 (+73%) |
| GPU sm avg (%) | 35 (+0%) | 67.2 (+92%) | 76.9 (+120%) |
| GPU sm p95 (%) | 98 (+0%) | 100 (+2%) | 100 (+2%) |
| CPU throttled (%) | 6.32 (+0%) | 22.64 (+258%) | 10.05 (+59%) |
| Threads (max) | 1516 (+0%) | 4548 (+200%) | 2368 (+56%) |
| Peak memory (MB) | 2655.1 (+0%) | 2658.9 (+0%) | 2737.6 (+3%) |
| Peak VRAM, voxa process (MB) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 (+0%) |
| Quality gate flags per dub | 0 | 0 | 0 |
| Drift median (ms) | 0 | 0 | 0 |
| Drift max (ms) | 416 (+0%) | 411 (-1%) | 416 (+0%) |
| Cost per video minute | 0.0291 (-3%) | 0.0187 (-38%) | 0.016 (-47%) |

Names (openai): heard 86/101, kept in translation 87/87
