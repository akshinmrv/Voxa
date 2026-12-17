# 2. Güclü tərəflər, zəifliklər və texniki borc

## 2.1 Saxlanmalı güclü tərəflər

Bunlar refaktorinq zamanı təsadüfən sındırılmamalıdır.

| Güclü tərəf | Dəlil | Niyə vacibdir |
|---|---|---|
| Mərhələlərə bölünmüş, davam etdirilə bilən konveyer | `_PIPELINE_STAGES` (`voxa.py:1216`), `stage_signature`/`reusable_stages` (`voxa.py:1278-1328`), `StateManager` | Kəsilən iş qaldığı yerdən davam edir; parametr dəyişəndə yalnız lazımi mərhələlər təkrarlanır |
| Məzmuna görə açarlanan iş qovluğu | `create_job`: upload SHA-256 və URL hash (`voxa_server.py:1721-1761`) | Eyni videonun ikinci dili transkripsiyanı keşdən götürür |
| Təmiz, test olunan vaxt planı | `_plan_line` "pure" (`voxa.py:3424`); `tests/test_timing.py` (548 sətir), `tests/test_golden.py` | Sinxronun əsas məntiqi reqressiyaya qarşı qorunur |
| Sinxronun və nitqin ölçülməsi | `score_speech`, `--quality-gate`, `_log_sync_drift` (`voxa.py:4446-4510`), `docs/BENCHMARK.md` | Rəqiblərin çoxunda olmayan, ölçülə bilən keyfiyyət iddiası |
| LLM tərcüməsində kontekst və uzunluq büdcəsi | `DEFAULT_LLM_BATCH_SIZE = 25`, `_LLM_CONTEXT_OVERLAP = 3`, `_line_budgets`, `_shorten_for_time` | Peşəkar səviyyəli tərcümə yolunun əsası |
| Mühərriklərin izolyasiyası | `voxa_engines/` (uv venv + JSON-lines worker), `tests/test_engines.py` | Chatterbox, VoxCPM2, GigaAM kimi bir-biri ilə toqquşan asılılıqlar əsas mühiti sındırmır |
| Təhlükəsizlik bazası | `secrets.compare_digest` (`voxa_server.py:1060`), DNS rebinding qoruması (`admission`), `HideToken` loq filtri, `httponly` + `SameSite=Strict` cookie, açarlar `.env`-də | Lokal veb serverlər üçün nadir görünən diqqət |
| Lisenziya şəffaflığı | `NOTICE.md`, `PIPER_LICENCE_USE` (`voxa.py:213`), qeyri-kommersiya səslər üçün xəbərdarlıq | Kommersiya istifadəçisi üçün etibar yaradır |
| Reliz mühəndisliyi | `ci.yml` (13 job), `release.yml` (10 job), `scripts/check_release_tag.py`, PyPI provenance, installer CI-da qurulub silinir | Səhv tag-ın yayımlanmasının qarşısını alıb (tarixçədə iki dəfə) |
| Beynəlxalqlaşma və əlçatanlıq | `web/messages/{en,az,tr}.json`, `scripts/check-messages.mjs` (742 açar), `check:contrast`, axe-core e2e-də hər səhifədə iki temada (`tests/test_e2e.py:266`) | UI üç dildə tam, əlçatanlıq CI-da qorunur |
| Diaqnostika | `voxa doctor` (`voxa.py:6569`), quraşdırma növünə görə yeniləmə ipucu | Dəstək yükünü azaldır |
| Dil üzrə dəqiqlik | GigaAM mühərriki, `WHISPER_MISHEARS = {"tr": "az"}` (`voxa.py:4229`) | Azərbaycan dilində WER 21%-dən 6.7%-ə düşüb |

## 2.2 Zəifliklər

| Zəiflik | Tapıntı | Təsir sahəsi |
|---|---|---|
| Başqasının videosu saytda və repoda | LEG-01 | Hüquq, reputasiya |
| Konsol defoltları CLI-dən zəifdir | AI-01 | Keyfiyyət |
| Pulsuz yolda qısaltma, kontekst, backoff yoxdur | AI-02, AI-03 | Sinxron, tərcümə keyfiyyəti |
| Rəsmi olmayan xidmətlərə bağlılıq | REL-01 | Etibarlılıq, hüquq |
| Disk idarəsi yoxdur | OPS-01 | Etibarlılıq |
| Lokal sərhəd CORS-da geniş qalır | SEC-01 | Təhlükəsizlik |
| Lip-sync, glossary, zaman xətti redaktoru yoxdur | AI-04, [04](04-feature-gaps-and-opportunities.md) | Rəqabət |

## 2.3 Texniki borc reyestri

| Borc | Harada | "Faiz" (davamlı xərc) | Ödəmə yolu |
|---|---|---|---|
| Monolit `voxa.py` (6 919 sətir, 229 funksiya) | ARX-01 | Hər yeni funksiya eyni fayla düşür; merge konfliktləri; `voxa --help` torch və whisper-i yükləyir (`voxa.py:85-90`, `_try_import`) | Paketə mərhələli bölmə, fasad saxlanılır |
| Loq mətni = protokol | ARX-02 | Loq mətnini dəyişmək UI-ni sındırır | `--log-format json` hadisə protokolu |
| Qlobal vəziyyət (9 `global`) | ARX-03 | Engine pool və kitabxana istifadəsinə mane olur | `RunContext` |
| 80 geniş `except Exception` | ARX-04 | Gizli səhvlər | Daraltmaq və loqa yazmaq |
| CLI və konsol defoltları ayrı yerlərdədir | AI-01, UX-02 | Davranış fərqi | Defoltları bir mənbədə saxlamaq (`/api/options`) |
| Python lock faylı yoxdur | SEC-04 | Təkrarlanmayan buildlər | `uv lock` + constraints |
| Konsol komponentləri 800+ sətir | QA-01 | Test edilməsi çətindir | Məntiqi `lib/`-ə çıxarmaq və unit testlər yazmaq |
| Sənəd sürüşməsi | DX-01, DOC-01 | Yanlış göstəriş | CI-da sənəd yoxlamaları |

## 2.4 Borc olmayan, bilərəkdən seçilmiş qərarlar

Bunlar ilk baxışda zəiflik kimi görünə bilər, amma əsaslandırılıb:

- **Server hər işi ayrıca `voxa` prosesi kimi işlədir.** UI CLI-nin edə bilmədiyi heç nəyi edə bilmir, iki tərəf
  bir-birindən ayrılmır (`docs/ARCHITECTURE.md`). Bu saxlanmalıdır. Dəyişməli olan əlaqənin formatıdır (ARX-02),
  prinsipin özü yox.
- **Paralel iş defoltu 1.** Lokal GPU/CPU-da yaddaşı qoruyur. Problem yalnız thread büdcəsinin olmamasıdır (PERF-01).
- **Qeyri-kommersiya səslər siyahıda qalır.** Xəbərdarlıqla göstərilir. Bu, gizlətməkdən daha dürüst yanaşmadır.
