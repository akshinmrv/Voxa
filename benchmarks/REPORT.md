# Benchmark report

Made by `python benchmarks/run.py report` from `benchmarks/results/*.json`; every number is from a run. Changes are against the first scenario in each table. See README.md for the scenarios.

## talk-03m → tr, voxcpm, quality gate, `--whisper_model base`

Machine: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39

| Metric | B1 | B2 | B3 |
|---|---|---|---|
| Wall time (s) | 290.63 (+0%) | 462.44 (+59%) | 339.89 (+17%) |
| Wall s per video minute | 94.66 (+0%) | 50.21 (-47%) | 36.9 (-61%) |
| extract_audio (s, mean) | 0.24 (+0%) | 0.27 (+13%) | 0.25 (+4%) |
| clean_audio (s, mean) | 0.79 (+0%) | 0.81 (+3%) | 0.82 (+4%) |
| transcription (s, mean) | 21.12 (+0%) | 57.75 (+173%) | 15.33 (-27%) |
| merge_sentences (s, mean) | 0 | 0.03 | 0 |
| translation (s, mean) | 0 | 0 | 0 |
| synthesis (s, mean) | 260.23 (+0%) | 392.24 (+51%) | 314.07 (+21%) |
| assembly (s, mean) | 3.33 (+0%) | 3.33 (+0%) | 3.26 (-2%) |
| Seconds per line | 8.39 (+0%) | 12.65 (+51%) | 10.13 (+21%) |
| GPU sm avg (%) | 19.3 (+0%) | 45.9 (+138%) | 56.9 (+195%) |
| GPU sm p95 (%) | 99 (+0%) | 100 (+1%) | 100 (+1%) |
| CPU throttled (%) | 8.29 (+0%) | 42.93 (+418%) | 21.26 (+156%) |
| Threads (max) | 1516 (+0%) | 4548 (+200%) | 2368 (+56%) |
| Peak memory (MB) | 2525 (+0%) | 2548.4 (+1%) | 2671.2 (+6%) |
| Peak VRAM (MB) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 (+0%) |
| Quality gate flags per dub | 0 | 0 | 0 |
| Drift median (ms) | 0 | 0 | 0 |
| Drift max (ms) | 22 (+0%) | 127 (+477%) | 385 (+1650%) |
| Cost per video minute | 0.0578 (+0%) | 0.0307 (-47%) | 0.0226 (-61%) |

Names (openai): heard 43/46, kept in translation 44/44

## talk-10m → tr, voxcpm, quality gate, `--whisper_model base`

Machine: AMD EPYC 7763 64-Core Processor; GPU: NVIDIA A100-SXM4-80GB, 595.112.07, 81920 MiB; Linux-6.8.0-138-generic-x86_64-with-glibc2.39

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
| Peak VRAM (MB) | 1401.4 (+0%) | 1401.4 (+0%) | 1401.4 (+0%) |
| Quality gate flags per dub | 0 | 0 | 0 |
| Drift median (ms) | 0 | 0 | 0 |
| Drift max (ms) | 416 (+0%) | 411 (-1%) | 416 (+0%) |
| Cost per video minute | 0.0291 (+0%) | 0.0187 (-36%) | 0.016 (-45%) |

Names (openai): heard 86/101, kept in translation 87/87
