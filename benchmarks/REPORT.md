# Benchmark report

Made by `python benchmarks/run.py report` from `benchmarks/results/*.json`; every number is from a run. Changes are against the first scenario in each table. A column of repeated runs shows their mean, then [lowest–highest, n=runs]. See README.md for the scenarios.

## talk-03m → tr, voxcpm, quality gate, `--whisper_model base`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39
- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 | B2 | B3 | B1 @9234b22 | B3 @9234b22 |
|---|---|---|---|---|---|
| Wall time (s) | 270.89 [251.16–290.63, n=2] (+0%) | 462.44 (+71%) | 339.89 (+25%) | 235.47 (-13%) | 303.64 [303.49–303.8, n=2] (+12%) |
| Wall s per video minute | 88.23 [81.8–94.66, n=2] (+0%) | 50.21 (-43%) | 36.9 (-58%) | 76.69 (-13%) | 32.97 [32.95–32.98, n=2] (-63%) |
| extract_audio (s, mean) | 0.25 [0.24–0.26, n=2] (+0%) | 0.27 (+8%) | 0.25 (+0%) | 0.22 (-12%) | 0.26 [n=2] (+4%) |
| clean_audio (s, mean) | 0.785 [0.78–0.79, n=2] (+0%) | 0.81 (+3%) | 0.82 (+4%) | 1.02 (+30%) | 0.86 [0.85–0.87, n=2] (+10%) |
| transcription (s, mean) | 20.95 [20.79–21.12, n=2] (+0%) | 57.75 (+176%) | 15.33 (-27%) | 8.18 (-61%) | 13.04 [12.74–13.34, n=2] (-38%) |
| merge_sentences (s, mean) | 0 [n=2] | 0.03 | 0 | 0 | 0 [n=2] |
| translation (s, mean) | 0 [n=2] | 0 | 0 | 0 | 0 [n=2] |
| synthesis (s, mean) | 240.72 [221.21–260.23, n=2] (+0%) | 392.24 (+63%) | 314.07 (+30%) | 218.04 (-9%) | 278.58 [277.84–279.33, n=2] (+16%) |
| assembly (s, mean) | 3.36 [3.33–3.39, n=2] (+0%) | 3.33 (-1%) | 3.26 (-3%) | 3.43 (+2%) | 3.36 [3.35–3.37, n=2] (+0%) |
| Seconds per line | 7.77 [7.14–8.39, n=2] (+0%) | 12.65 (+63%) | 10.13 (+30%) | 7.03 (-9%) | 8.98 [8.96–9.01, n=2] (+16%) |
| GPU sm avg (%) | 20.8 [19.3–22.3, n=2] (+0%) | 45.9 (+121%) | 56.9 (+174%) | 20.9 (+0%) | 68.05 [66.7–69.4, n=2] (+227%) |
| GPU sm p95 (%) | 99 [n=2] (+0%) | 100 (+1%) | 100 (+1%) | 98 (-1%) | 100 [n=2] (+1%) |
| CPU throttled (%) | 8.26 [8.23–8.29, n=2] (+0%) | 42.93 (+420%) | 21.26 (+157%) | 0.17 (-98%) | 0.13 [n=2] (-98%) |
| Threads (max) | 1532 [1516–1548, n=2] (+0%) | 4548 (+197%) | 2368 (+55%) | 481 (-69%) | 813 [n=2] (-47%) |
| Peak memory (MB) | 2518.4 [2511.8–2525, n=2] (+0%) | 2548.4 (+1%) | 2671.2 (+6%) | 2643.2 (+5%) | 2632.3 [2630.1–2634.5, n=2] (+5%) |
| GPU memory peak (MB, whole GPU) | – | – | – | 9941 | 29788 [29635–29941, n=2] |
| Peak VRAM, voxa process (MB) | 1401.4 [n=2] (+0%) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 [n=2] (+0%) |
| Quality gate flags per dub | 0 [n=2] | 0 | 0 | 0 | 0 [n=2] |
| Drift median (ms) | 0 [n=2] | 0 | 0 | 0 | 0 [n=2] |
| Drift max (ms) | 17.5 [13–22, n=2] (+0%) | 127 (+626%) | 385 (+2100%) | 306 (+1649%) | 350.5 [309–392, n=2] (+1903%) |
| Cost per video minute | 0.0539 [0.05–0.0578, n=2] (+0%) | 0.0307 (-43%) | 0.0226 (-58%) | 0.0469 (-13%) | 0.0202 [0.0201–0.0202, n=2] (-63%) |

Names (openai): heard 43/46, kept in translation 44/44

## talk-03m → tr, voxcpm, quality gate, `--whisper_model turbo --whisper-backend auto`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @f04-decoded |
|---|---|
| Wall time (s) | 139.47 (+0%) |
| Wall s per video minute | 45.42 (+0%) |
| extract_audio (s, mean) | 0.23 (+0%) |
| clean_audio (s, mean) | 0.88 (+0%) |
| transcription (s, mean) | 5.94 (+0%) |
| merge_sentences (s, mean) | 0 |
| translation (s, mean) | 0.01 (+0%) |
| synthesis (s, mean) | 124.12 (+0%) |
| assembly (s, mean) | 3.51 (+0%) |
| Seconds per line | 4 (+0%) |
| GPU sm avg (%) | 40.3 (+0%) |
| GPU sm p95 (%) | 99 (+0%) |
| CPU throttled (%) | 1.93 (+0%) |
| Threads (max) | 423 (+0%) |
| Peak memory (MB) | 2645.8 (+0%) |
| GPU memory peak (MB, whole GPU) | 8213 (+0%) |
| Quality gate flags per dub | 1 (+0%) |
| Drift median (ms) | 0 |
| Drift max (ms) | 8 (+0%) |
| Cost per video minute | 0.0278 (+0%) |

## talk-10m → tr, voxcpm, quality gate, `--whisper_model base`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39
- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 | B2 | B3 | B1 @9234b22 | B3 @9234b22 |
|---|---|---|---|---|---|
| Wall time (s) | 477.35 (+0%) | 918.89 (+92%) | 789.13 (+65%) | 321.98 (-33%) | 740.78 [739.71–741.84, n=2] (+55%) |
| Wall s per video minute | 47.6 (+0%) | 30.54 (-36%) | 26.23 (-45%) | 32.11 (-33%) | 24.62 [24.59–24.66, n=2] (-48%) |
| extract_audio (s, mean) | 0.82 (+0%) | 0.62 (-24%) | 0.67 (-18%) | 0.7 (-15%) | 0.64 [0.62–0.66, n=2] (-22%) |
| clean_audio (s, mean) | 2.58 (+0%) | 2.79 (+8%) | 2.59 (+0%) | 2.72 (+5%) | 2.72 [2.69–2.76, n=2] (+6%) |
| transcription (s, mean) | 35.19 (+0%) | 80.46 (+129%) | 32.31 (-8%) | 18.99 (-46%) | 28.27 [28.08–28.46, n=2] (-20%) |
| merge_sentences (s, mean) | 0 | 0 | 0 | 0 | 0 [n=2] |
| translation (s, mean) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) | 0.01 [n=2] (+0%) |
| synthesis (s, mean) | 423.3 (+0%) | 813.29 (+92%) | 731.21 (+73%) | 284.43 (-33%) | 687.29 [685.31–689.27, n=2] (+62%) |
| assembly (s, mean) | 10.43 (+0%) | 10.6 (+2%) | 10.57 (+1%) | 10.38 (+0%) | 10.77 [10.64–10.9, n=2] (+3%) |
| Seconds per line | 3.75 (+0%) | 7.2 (+92%) | 6.47 (+73%) | 2.52 (-33%) | 6.08 [6.06–6.1, n=2] (+62%) |
| GPU sm avg (%) | 35 (+0%) | 67.2 (+92%) | 76.9 (+120%) | 50.5 (+44%) | 83.8 [82.8–84.8, n=2] (+139%) |
| GPU sm p95 (%) | 98 (+0%) | 100 (+2%) | 100 (+2%) | 99 (+1%) | 100 [n=2] (+2%) |
| CPU throttled (%) | 6.32 (+0%) | 22.64 (+258%) | 10.05 (+59%) | 0.28 (-96%) | 0.07 [0.05–0.09, n=2] (-99%) |
| Threads (max) | 1516 (+0%) | 4548 (+200%) | 2368 (+56%) | 482 (-68%) | 813 [n=2] (-46%) |
| Peak memory (MB) | 2655.1 (+0%) | 2658.9 (+0%) | 2737.6 (+3%) | 2674.1 (+1%) | 2665.85 [2659.1–2672.6, n=2] (+0%) |
| GPU memory peak (MB, whole GPU) | – | – | – | 9881 | 29847 [29635–30059, n=2] |
| Peak VRAM, voxa process (MB) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 [n=2] (+0%) |
| Quality gate flags per dub | 0 | 0 | 0 | 0 | 0 [n=2] |
| Drift median (ms) | 0 | 0 | 0 | 0 | 0 [n=2] |
| Drift max (ms) | 416 (+0%) | 411 (-1%) | 416 (+0%) | 620 (+49%) | 329.5 [246–413, n=2] (-21%) |
| Cost per video minute | 0.0291 (+0%) | 0.0187 (-36%) | 0.016 (-45%) | 0.0196 (-33%) | 0.0151 [0.015–0.0151, n=2] (-48%) |

Names (openai): heard 86/101, kept in translation 87/87
