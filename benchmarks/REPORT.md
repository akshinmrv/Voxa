# Benchmark report

Made by `python benchmarks/run.py report` from `benchmarks/results/*.json`; every number is from a run. Changes are against the first scenario in each table. A column of repeated runs shows their mean, then [lowest–highest, n=runs]. See README.md for the scenarios.

## talk-03m → tr, chatterbox, quality gate, `--whisper_model turbo --whisper-backend auto`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @79308f9 | B3 @79308f9 | B1 @phase3b | B4 @phase3b | B4 @phase3b-2workers | B1 @phase4-learning | B1 @phase4 |
|---|---|---|---|---|---|---|---|
| Wall time (s) | 229.51 (+0%) | 295.31 (+29%) | 213.55 (-7%) | 300.09 (+31%) | 353.83 (+54%) | 233.53 (+2%) | 260.51 (+14%) |
| Wall s per video minute | 74.75 (+0%) | 32.06 (-57%) | 69.55 (-7%) | 32.58 (-56%) | 38.41 (-49%) | 76.06 (+2%) | 84.85 (+14%) |
| extract_audio (s, mean) | 0.22 (+0%) | 0.29 (+32%) | 0.32 (+45%) | 0.3 (+36%) | 0.27 (+23%) | 0.25 (+14%) | 0.27 (+23%) |
| clean_audio (s, mean) | 0.75 (+0%) | 0.84 (+12%) | 0.81 (+8%) | 0.8 (+7%) | 0.87 (+16%) | 0.79 (+5%) | 0.78 (+4%) |
| transcription (s, mean) | 11.01 (+0%) | 9.09 (-17%) | 4.82 (-56%) | 8.89 (-19%) | 8.85 (-20%) | 4.92 (-55%) | 5.24 (-52%) |
| merge_sentences (s, mean) | 0.09 (+0%) | 0 (-100%) | 0 (-100%) | 0 (-100%) | 0 (-100%) | 0 (-100%) | 0 (-100%) |
| translation (s, mean) | 0.02 (+0%) | 0.01 (-50%) | 0.01 (-50%) | 0.01 (-50%) | 0.01 (-50%) | 30.8 (+153900%) | 61.47 (+307250%) |
| synthesis (s, mean) | 208.06 (+0%) | 270.78 (+30%) | 198.03 (-5%) | 268.96 (+29%) | 321.05 (+54%) | 187.66 (-10%) | 183.79 (-12%) |
| assembly (s, mean) | 4.56 (+0%) | 4.6 (+1%) | 4.65 (+2%) | 4.59 (+1%) | 4.68 (+3%) | 4.25 (-7%) | 4.27 (-6%) |
| Seconds per line | 6.71 (+0%) | 8.73 (+30%) | 6.39 (-5%) | 8.68 (+29%) | 10.36 (+54%) | 5.52 (-18%) | 5.41 (-19%) |
| GPU sm avg (%) | 35 (+0%) | 81.5 (+133%) | 36.5 (+4%) | 79.2 (+126%) | 77.2 (+121%) | 29.8 (-15%) | 26.6 (-24%) |
| GPU sm p95 (%) | 92 (+0%) | 100 (+9%) | 81 (-12%) | 99 (+8%) | 100 (+9%) | 65 (-29%) | 65 (-29%) |
| CPU throttled (%) | 1.96 (+0%) | 4.03 (+106%) | 2.34 (+19%) | 4.56 (+133%) | 3.93 (+101%) | 1.97 (+1%) | 2.01 (+3%) |
| Threads (max) | 354 (+0%) | 586 (+66%) | 322 (-9%) | 618 (+75%) | 574 (+62%) | 341 (-4%) | 323 (-9%) |
| Peak memory (MB) | 2880.7 (+0%) | 2637.3 (-8%) | 2646.7 (-8%) | 2645.2 (-8%) | 2634.4 (-9%) | 2658.9 (-8%) | 2654.6 (-8%) |
| GPU memory peak (MB, whole GPU) | 5887 (+0%) | 17283 (+194%) | 6129 (+4%) | 17133 (+191%) | 12616 (+114%) | 5209 (-12%) | 5525 (-6%) |
| Quality gate flags per dub | 3 (+0%) | 1.67 (-44%) | 3 (+0%) | 0.33 (-89%) | 0.67 (-78%) | 4 (+33%) | 2 (-33%) |
| Drift median (ms) | 0 | 3.67 | 11 | 1 | 0.67 | 0 | 0 |
| Drift max (ms) | 1519 (+0%) | 631 (-58%) | 4093 (+169%) | 1674 (+10%) | 1047 (-31%) | 411 (-73%) | 186 (-88%) |
| Cost per video minute | 0.0457 (+0%) | 0.0196 (-57%) | 0.0425 (-7%) | 0.0199 (-56%) | 0.0235 (-49%) | 0.0465 (+2%) | 0.0519 (+14%) |

Names (openai): heard 44/46, kept in translation 44/44

## talk-03m → tr, chatterbox, quality gate, `--whisper_model turbo --whisper-backend auto --openai_model gpt-5.5`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @fffff46 |
|---|---|
| Wall time (s) | 241.27 (+0%) |
| Wall s per video minute | 78.58 (+0%) |
| extract_audio (s, mean) | 0.23 (+0%) |
| clean_audio (s, mean) | 0.75 (+0%) |
| transcription (s, mean) | 5.21 (+0%) |
| merge_sentences (s, mean) | 0 |
| translation (s, mean) | 30.16 (+0%) |
| synthesis (s, mean) | 195.36 (+0%) |
| assembly (s, mean) | 4.38 (+0%) |
| Seconds per line | 5.75 (+0%) |
| GPU sm avg (%) | 33 (+0%) |
| GPU sm p95 (%) | 84 (+0%) |
| CPU throttled (%) | 1.68 (+0%) |
| Threads (max) | 322 (+0%) |
| Peak memory (MB) | 2651.3 (+0%) |
| GPU memory peak (MB, whole GPU) | 5367 (+0%) |
| Quality gate flags per dub | 2 (+0%) |
| Drift median (ms) | 0 |
| Drift max (ms) | 411 (+0%) |
| Cost per video minute | 0.048 (+0%) |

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

| Metric | B1 @f04-decoded | B1 @79308f9 | B3 @79308f9 | B1 @phase3b | B4 @phase3b | B5 @phase3b | B1 @phase4-learning | B1 @phase4 |
|---|---|---|---|---|---|---|---|---|
| Wall time (s) | 139.47 (+0%) | 145.57 (+4%) | 276.02 (+98%) | 136.13 (-2%) | 255.34 (+83%) | 215.68 (+55%) | 159.42 (+14%) | 164.88 (+18%) |
| Wall s per video minute | 45.42 (+0%) | 47.41 (+4%) | 29.97 (-34%) | 44.34 (-2%) | 27.72 (-39%) | 35.12 (-23%) | 51.92 (+14%) | 53.7 (+18%) |
| extract_audio (s, mean) | 0.23 (+0%) | 0.23 (+0%) | 0.25 (+9%) | 0.28 (+22%) | 0.32 (+39%) | 0.32 (+39%) | 0.25 (+9%) | 0.27 (+17%) |
| clean_audio (s, mean) | 0.88 (+0%) | 0.76 (-14%) | 0.84 (-5%) | 0.8 (-9%) | 0.9 (+2%) | 0.87 (-1%) | 0.79 (-10%) | 0.76 (-14%) |
| transcription (s, mean) | 5.94 (+0%) | 8.28 (+39%) | 18.4 (+210%) | 8.68 (+46%) | 24.9 (+319%) | 7.92 (+33%) | 6.41 (+8%) | 8.78 (+48%) |
| merge_sentences (s, mean) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| translation (s, mean) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) | 0.01 (+0%) | 31.83 (+318200%) | 32.86 (+328500%) |
| synthesis (s, mean) | 124.12 (+0%) | 128.33 (+3%) | 246.02 (+98%) | 118.04 (-5%) | 219.08 (+77%) | 90.55 (-27%) | 111.92 (-10%) | 114.29 (-8%) |
| assembly (s, mean) | 3.51 (+0%) | 3.38 (-4%) | 3.39 (-3%) | 3.39 (-3%) | 3.43 (-2%) | 3.41 (-3%) | 2.99 (-15%) | 3.19 (-9%) |
| Seconds per line | 4 (+0%) | 4.14 (+3%) | 7.94 (+99%) | 3.81 (-5%) | 7.07 (+77%) | 2.92 (-27%) | 3.29 (-18%) | 3.36 (-16%) |
| GPU sm avg (%) | 40.3 (+0%) | 38.2 (-5%) | 62.3 (+55%) | 35.6 (-12%) | 59.1 (+47%) | 43.4 (+8%) | 27.1 (-33%) | 30.4 (-25%) |
| GPU sm p95 (%) | 99 (+0%) | 99 (+0%) | 100 (+1%) | 99 (+0%) | 99 (+0%) | 99 (+0%) | 98 (-1%) | 99 (+0%) |
| CPU throttled (%) | 1.93 (+0%) | 1.71 (-11%) | 2.5 (+30%) | 1.4 (-27%) | 2.19 (+13%) | 1.95 (+1%) | 0.84 (-56%) | 0.81 (-58%) |
| Threads (max) | 423 (+0%) | 424 (+0%) | 766 (+81%) | 425 (+0%) | 603 (+43%) | 323 (-24%) | 425 (+0%) | 425 (+0%) |
| Peak memory (MB) | 2645.8 (+0%) | 2638.1 (+0%) | 2622.1 (-1%) | 2635.4 (+0%) | 2615 (-1%) | 2637.7 (+0%) | 2643.1 (+0%) | 2652.9 (+0%) |
| GPU memory peak (MB, whole GPU) | 8213 (+0%) | 8245 (+0%) | 25091 (+206%) | 8213 (+0%) | 9694 (+18%) | 9555 (+16%) | 8213 (+0%) | 8309 (+1%) |
| Quality gate flags per dub | 1 (+0%) | 2 (+100%) | 1.33 (+33%) | 5 (+400%) | 1.33 (+33%) | 1 (+0%) | 4 (+300%) | 2 (+100%) |
| Drift median (ms) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drift max (ms) | 8 (+0%) | 0 (-100%) | 370 (+4525%) | 406 (+4975%) | 389 (+4762%) | 361 (+4412%) | 0 (-100%) | 12 (+50%) |
| Cost per video minute | 0.0278 (+0%) | 0.029 (+4%) | 0.0183 (-34%) | 0.0271 (-3%) | 0.0169 (-39%) | 0.0215 (-23%) | 0.0317 (+14%) | 0.0328 (+18%) |

Names (openai): heard 44/46, kept in translation 44/44

## talk-03m → tr, voxcpm, quality gate, `--whisper_model turbo --whisper-backend auto --openai_model gpt-5.5`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @fffff46 |
|---|---|
| Wall time (s) | 159.4 (+0%) |
| Wall s per video minute | 51.92 (+0%) |
| extract_audio (s, mean) | 0.24 (+0%) |
| clean_audio (s, mean) | 0.82 (+0%) |
| transcription (s, mean) | 8.31 (+0%) |
| merge_sentences (s, mean) | 0 |
| translation (s, mean) | 33.59 (+0%) |
| synthesis (s, mean) | 109.02 (+0%) |
| assembly (s, mean) | 2.91 (+0%) |
| Seconds per line | 3.21 (+0%) |
| GPU sm avg (%) | 32.1 (+0%) |
| GPU sm p95 (%) | 99 (+0%) |
| CPU throttled (%) | 0.71 (+0%) |
| Threads (max) | 425 (+0%) |
| Peak memory (MB) | 2650.5 (+0%) |
| GPU memory peak (MB, whole GPU) | 8213 (+0%) |
| Quality gate flags per dub | 4 (+0%) |
| Drift median (ms) | 0 |
| Drift max (ms) | 0 |
| Cost per video minute | 0.0317 (+0%) |

## talk-10m → tr, chatterbox, quality gate, `--whisper_model turbo --whisper-backend auto`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @phase4-nofilter |
|---|---|
| Wall time (s) | 876.53 (+0%) |
| Wall s per video minute | 87.4 (+0%) |
| extract_audio (s, mean) | 0.56 (+0%) |
| clean_audio (s, mean) | 2.97 (+0%) |
| transcription (s, mean) | 11.72 (+0%) |
| merge_sentences (s, mean) | 0 |
| translation (s, mean) | 168.32 (+0%) |
| synthesis (s, mean) | 674.71 (+0%) |
| assembly (s, mean) | 13.52 (+0%) |
| Seconds per line | 5.62 (+0%) |
| GPU sm avg (%) | 31.3 (+0%) |
| GPU sm p95 (%) | 68 (+0%) |
| CPU throttled (%) | 1.91 (+0%) |
| Threads (max) | 323 (+0%) |
| Peak memory (MB) | 2840.4 (+0%) |
| GPU memory peak (MB, whole GPU) | 5631 (+0%) |
| Quality gate flags per dub | 9 (+0%) |
| Drift median (ms) | 0 |
| Drift max (ms) | 2858 (+0%) |
| Cost per video minute | 0.0534 (+0%) |

Names (openai): heard 96/101, kept in translation 96/96

## talk-10m → tr, chatterbox, quality gate, `--whisper_model turbo --whisper-backend auto --openai_model gpt-5.5`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @phase4 | B1 @fffff46 |
|---|---|---|
| Wall time (s) | 819.61 (+0%) | 779.26 (-5%) |
| Wall s per video minute | 81.73 (+0%) | 77.7 (-5%) |
| extract_audio (s, mean) | 0.72 (+0%) | 0.69 (-4%) |
| clean_audio (s, mean) | 2.5 (+0%) | 2.62 (+5%) |
| transcription (s, mean) | 11.39 (+0%) | 10.8 (-5%) |
| merge_sentences (s, mean) | 0 | 0 |
| translation (s, mean) | 140.6 (+0%) | 138.9 (-1%) |
| synthesis (s, mean) | 646.05 (+0%) | 607.87 (-6%) |
| assembly (s, mean) | 13.45 (+0%) | 13.9 (+3%) |
| Seconds per line | 5.57 (+0%) | 5.11 (-8%) |
| GPU sm avg (%) | 29.6 (+0%) | 30.6 (+3%) |
| GPU sm p95 (%) | 55 (+0%) | 82 (+49%) |
| CPU throttled (%) | 1.85 (+0%) | 2.14 (+16%) |
| Threads (max) | 323 (+0%) | 353 (+9%) |
| Peak memory (MB) | 2838.7 (+0%) | 2851 (+0%) |
| GPU memory peak (MB, whole GPU) | 5804 (+0%) | 5517 (-5%) |
| Quality gate flags per dub | 5 (+0%) | 6 (+20%) |
| Drift median (ms) | 0 | 0 |
| Drift max (ms) | 412 (+0%) | 567 (+38%) |
| Cost per video minute | 0.0499 (+0%) | 0.0475 (-5%) |

Names (openai): heard 96/101, kept in translation 96/96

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

## talk-10m → tr, voxcpm, quality gate, `--whisper_model turbo --whisper-backend auto`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @79308f9 | B3 @79308f9 | B1 @phase3b | B4 @phase3b | B1 @phase4-nofilter |
|---|---|---|---|---|---|
| Wall time (s) | 295.16 (+0%) | 700.72 [674.89–726.56, n=2] (+137%) | 273.1 (-7%) | 621.48 [620.57–622.38, n=2] (+111%) | 363.31 (+23%) |
| Wall s per video minute | 29.43 (+0%) | 23.29 [22.43–24.15, n=2] (-21%) | 27.23 (-7%) | 20.66 [20.63–20.69, n=2] (-30%) | 36.23 (+23%) |
| extract_audio (s, mean) | 0.56 (+0%) | 0.67 [n=2] (+20%) | 0.67 (+20%) | 0.725 [0.65–0.8, n=2] (+29%) | 0.81 (+45%) |
| clean_audio (s, mean) | 2.83 (+0%) | 2.73 [2.69–2.77, n=2] (-4%) | 2.77 (-2%) | 2.65 [2.5–2.8, n=2] (-6%) | 2.53 (-11%) |
| transcription (s, mean) | 14.33 (+0%) | 43.22 [39.75–46.68, n=2] (+202%) | 14.47 (+1%) | 40.59 [37.5–43.69, n=2] (+183%) | 13.14 (-8%) |
| merge_sentences (s, mean) | 0 | 0.005 [0–0.01, n=2] | 0 | 0 [n=2] | 0 |
| translation (s, mean) | 0.01 (+0%) | 0.01 [n=2] (+0%) | 0.01 (+0%) | 0.01 [n=2] (+0%) | 100.17 (+1001600%) |
| synthesis (s, mean) | 262.14 (+0%) | 633.98 [613.13–654.83, n=2] (+142%) | 239.86 (-8%) | 560.88 [557.05–564.7, n=2] (+114%) | 231.47 (-12%) |
| assembly (s, mean) | 10.42 (+0%) | 10.41 [10.34–10.49, n=2] (+0%) | 10.57 (+1%) | 10.41 [10.33–10.49, n=2] (+0%) | 9.83 (-6%) |
| Seconds per line | 2.32 (+0%) | 5.62 [5.43–5.8, n=2] (+142%) | 2.12 (-9%) | 4.96 [4.93–5, n=2] (+114%) | 1.95 (-16%) |
| GPU sm avg (%) | 53.6 (+0%) | 80.15 [80–80.3, n=2] (+50%) | 59.4 (+11%) | 78.8 [78.7–78.9, n=2] (+47%) | 41.8 (-22%) |
| GPU sm p95 (%) | 99 (+0%) | 100 [n=2] (+1%) | 99 (+0%) | 99.5 [99–100, n=2] (+1%) | 99 (+0%) |
| CPU throttled (%) | 1.56 (+0%) | 2.27 [2.11–2.43, n=2] (+46%) | 1.39 (-11%) | 1.56 [1.51–1.61, n=2] (+0%) | 0.53 (-66%) |
| Threads (max) | 424 (+0%) | 765.5 [765–766, n=2] (+81%) | 425 (+0%) | 606.5 [606–607, n=2] (+43%) | 425 (+0%) |
| Peak memory (MB) | 2877.2 (+0%) | 2821.55 [2779.5–2863.6, n=2] (-2%) | 2841.8 (-1%) | 2828.45 [2827.4–2829.5, n=2] (-2%) | 2879.9 (+0%) |
| GPU memory peak (MB, whole GPU) | 8213 (+0%) | 25042 [25029–25055, n=2] (+205%) | 8634 (+5%) | 9809 [9736–9882, n=2] (+19%) | 8634 (+5%) |
| Quality gate flags per dub | 7 (+0%) | 6.33 [5–7.67, n=2] (-10%) | 7 (+0%) | 7.17 [5.33–9, n=2] (+2%) | 12 (+71%) |
| Drift median (ms) | 0 | 0 [n=2] | 0 | 0 [n=2] | 0 |
| Drift max (ms) | 113 (+0%) | 375.5 [370–381, n=2] (+232%) | 64 (-43%) | 364.5 [311–418, n=2] (+223%) | 976 (+764%) |
| Cost per video minute | 0.018 (+0%) | 0.0143 [0.0137–0.0148, n=2] (-21%) | 0.0166 (-8%) | 0.0126 [n=2] (-30%) | 0.0221 (+23%) |

Names (openai): heard 96/101, kept in translation 96/96

## talk-10m → tr, voxcpm, quality gate, `--whisper_model turbo --whisper-backend auto --openai_model gpt-5.5`

CPU: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB

- NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39; CPU quota 31.125

| Metric | B1 @phase4 | B1 @fffff46 |
|---|---|---|
| Wall time (s) | 365.67 (+0%) | 392.79 (+7%) |
| Wall s per video minute | 36.46 (+0%) | 39.17 (+7%) |
| extract_audio (s, mean) | 0.7 (+0%) | 0.67 (-4%) |
| clean_audio (s, mean) | 2.41 (+0%) | 2.49 (+3%) |
| transcription (s, mean) | 14.97 (+0%) | 14.15 (-5%) |
| merge_sentences (s, mean) | 0 | 0 |
| translation (s, mean) | 92.85 (+0%) | 128.36 (+38%) |
| synthesis (s, mean) | 240.09 (+0%) | 232.7 (-3%) |
| assembly (s, mean) | 9.58 (+0%) | 9.89 (+3%) |
| Seconds per line | 2.07 (+0%) | 1.88 (-9%) |
| GPU sm avg (%) | 41.1 (+0%) | 41.8 (+2%) |
| GPU sm p95 (%) | 99 (+0%) | 99 (+0%) |
| CPU throttled (%) | 0.74 (+0%) | 0.53 (-28%) |
| Threads (max) | 425 (+0%) | 426 (+0%) |
| Peak memory (MB) | 2883 (+0%) | 2842 (-1%) |
| GPU memory peak (MB, whole GPU) | 8309 (+0%) | 8309 (+0%) |
| Quality gate flags per dub | 4 (+0%) | 11 (+175%) |
| Drift median (ms) | 0 | 0 |
| Drift max (ms) | 0 | 4221 |
| Cost per video minute | 0.0223 (+0%) | 0.0239 (+7%) |

Names (openai): heard 96/101, kept in translation 96/96
