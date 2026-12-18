# 7. İcra planı: asılılıqlar və qəbul meyarları

Hər iş paketi (WP) ayrıca branch-da (`audit/wp-<nn>-<ad>`) və ayrıca PR/commit ilə görülür.
Hər paketdən əvvəl qısa plan təsdiqə təqdim olunur. Push, tag və reliz yalnız açıq icazə ilə edilir.

## Asılılıq qrafiki

```
WP-01 ─────────────────────────────► WP-22
WP-03 ──► WP-07
WP-03 ──► WP-08
WP-09 ──► WP-10 ──► WP-19
WP-09 ──► WP-17 ──► WP-18
WP-09 ──► WP-24
WP-06 ──► WP-18
Asılılığı olmayanlar: WP-02, WP-04, WP-05, WP-11, WP-12, WP-13, WP-14, WP-15, WP-16, WP-20, WP-21, WP-23
```

---

## WP-01 · Demo videonun əvəzlənməsi 🔴

**Addımlar**
1. ✅ (2026-12-17) `web/public/demo/*` və `docs/assets/voxa_drift.gif` HEAD-dən və bütün tarixçədən silindi,
   `docs/BENCHMARK.md` istinadı çıxarıldı.
2. ✅ (2026-12-17) Öz demo videosu: `scripts/make_demo.py` (öz mətn, kodla çəkilən slaydlar, Gemini səsi), 19.4 s, 4 sətir.
3. ✅ Orijinal səs və az/tr/fr dublyajları Gemini 3.8 Flash TTS (`Charon` səsi) ilə edildi. Dublyajlar Voxa-nın konveyerindən
   `--openai-tts-base-url` və lokal adapter vasitəsilə keçdi, çünki Voxa-da hələ Gemini mühərriki yoxdur. Sürüşmə ≤4 ms. Sinxron müqayisə videosu yaradılmadı:
   sayt hazırda heç bir demo videoya link vermir, lazım olanda ayrıca iş kimi görülə bilər.
4. ✅ `docs/BENCHMARK.md` yeni klip üzərində `base` və `large-v3` yoxlama modelləri ilə yenidən ölçüldü.
   Russian ölçülmədi: həmin gün Edge Russian səsləri üçün sorğuları səssiz qaytardı.

**Qəbul meyarları**
- `curl -I https://voxa.servoogle.com/demo/original.mp4` yeni faylın ölçüsünü qaytarır (və ya 404 verir).
- Repoda bilibili su nişanlı və ya üçüncü tərəfə məxsus heç bir media faylı yoxdur (`git ls-files` + vizual yoxlama).
- `docs/BENCHMARK.md` yeni video ilə təkrarlanır.

---

## WP-02 · Defoltların vahid mənbəyi 🟠

**Dəyişən fayllar:** `voxa.py` (defolt cədvəli), `voxa_server.py` (`build_options`, `default_settings`, `SettingsPatch`),
`web/lib/job-config.ts`, `web/components/settings/sections.tsx`, `web/messages/*.json`.

**Qəbul meyarları**
- CUDA olan maşında konsolun yeni işi `--whisper_model turbo`, yalnız CPU olan maşında `small` ilə başlayır.
  Hər ikisi test ilə yoxlanır (cihaz saxta olaraq verilir).
- Ayarlarda seçilən model yeni Studio işində istifadə olunur (e2e).
- `JobConfigModel.whisperModel` siyahıdan kənar dəyəri 422 ilə rədd edir.
- 3 dildə tərcümə açarları `check:messages`-dan keçir.
- CHANGELOG `[Unreleased] Changed` bölməsində qeyd olunur.

**Vəziyyət (2026-12-18): görüldü, bir meyar ölçməyə görə dəyişdi.**
- Cihaza görə seçim edilmədi. 150 FLEURS az cümləsində CPU-da `small` WER 49.4% / 2509 s, `turbo` 21.6% / 2657 s,
  `base` 76.4% / 257 s verdi: `turbo` cəmi 6% yavaşdır, iki dəfədən çox dəqiqdir. Ona görə defolt hər yerdə `turbo`-dur
  (`voxa.DEFAULT_WHISPER_MODEL`), sürət istəyən Ayarlarda `base` seçir.
- Ayarlarda seçilən modelin Studio-ya keçməsi e2e testlə yox, brauzerdə canlı yoxlandı.
- AI-06: `--gate-model auto` (`gate_model_for`) — yaxşı eşidilən dillər üçün `base`, qalanları üçün `small`.
- UX-02: `--target_lang` verilməyəndə xəbərdarlıq; məcburi etmək 3.0-a qalır.
- Testlər: `tests/test_defaults.py` (16).

---

## WP-03 · Pulsuz tərcümə yolunun gücləndirilməsi 🟠

**Dəyişən fayllar:** `voxa.py` (`translate_with_retry`, `parallel_translate`, `_line_shortener`).

**Qəbul meyarları**
- Mənbə dili bilinəndə Google-a `source=<kod>` ötürülür (saxta tərcüməçi ilə unit test).
- Uğursuz cəhdlər arasında artan gözləmə var (saat saxta verilir, test gözləmə ardıcıllığını yoxlayır).
- Blok tərcüməsi: 25 sətir bir sorğuda göndərilir. Ayırıcı itəndə sətir-sətir rejimə keçir (test).
- `--translator ollama` ilə `_line_shortener` `None` qaytarmır (test).
- Canlı yoxlama: 2 dəqiqəlik videoda 1.10×-dən çox sürətləndirilən sətirlərin sayı əvvəlki ilə müqayisədə hesabatda göstərilir.

**Vəziyyət (2026-12-18): kod və testlər görüldü, canlı yoxlama qismən.**
- Mənbə dili: `--source-lang` və ya transkripsiyanın eşitdiyi dil (`state.json` → `source_language`, davam etdirilən
  işdə də qalır) Google-a (`google_source`: `zh` → `zh-CN`, `he` → `iw`, tanımadığı kod → `auto`) və Ollama promptuna gedir.
- Bloklar 25 sətir yox, 4 500 simvoldur (`google_blocks`), sətir sonu ilə ayrılır; sətir sayı uyğun gəlməyəndə blok
  sətir-sətir soruşulur.
- Gözləmə 1, 2 s (+ ≤0.5 s təsadüfi); Google rədd edəndə (`TooManyRequests`) bir daha soruşulmur, gözlənilmir.
- Ollama qısaldıcıdır (`/api/chat`, `_ollama_chat`).
- `tests/test_free_translation.py` (17). Canlı: Google bu IP-ni hələ də rədd edir — blok sorğusu bir dəfə getdi və
  rədddən sonra Google bir daha soruşulmadı. Uğurlu blok tərcüməsi və Ollama qısaltması canlı yoxlanmadı (Google
  limiti, Ollama quraşdırılmayıb); 2 dəqiqəlik müqayisə buna görə qalır.

---

## WP-04 · Disk idarəsi 🟠

**Qəbul meyarları**
- Upload-dan sonra iş yaradılanda `.voxa_serve/uploads/` qovluğunda fayl qalmır, video diskdə bir nüsxədədir (test).
- Konfiqurasiya edilən limitdən böyük upload 413 qaytarır. Boş yer yetmirsə, aydın mesajla 507 qaytarılır.
- `voxa clean --older-than 30d --dry-run` silinəcəkləri göstərir. `--dry-run` olmadan yalnız Voxa-nın öz
  qovluqlarını silir (test müvəqqəti qovluqda aparılır).
- Ayarlar → Sistem bölməsində tutulan yer və "köhnəni sil" düyməsi var. Silmədən əvvəl təsdiq soruşulur.

**Vəziyyət (2026-12-18): görüldü.** Upload köçürülür (`create_job`), 24 saatdan köhnə qalıqlar startda silinir
(`prune_uploads`); `UploadGuard` Content-Length ilə 413/507 qaytarır, Content-Length olmadıqda limit axın zamanı
yoxlanır; limit Ayarlar → Performans (`maxUploadGB`, defolt 20). Fayllarla silinən dublyaj iş qovluğunu da aparır, əgər
başqa dublyaj ondan istifadə etmirsə (`remove_job`). "Yaddaş" kartı Sistem səhifəsindədir (Ayarlarda yox):
`GET /api/storage`, `POST /api/storage/clean` (`dryRun` defolt, silmədən əvvəl dialoq). `voxa clean` defolt olaraq
yalnız siyahı göstərir, `--yes` ilə silir (`--dry-run` əvəzinə). `tests/test_storage.py` (14); brauzerdə canlı yoxlandı.

---

## WP-05 · Sənəd düzəlişləri 🟠

**Qəbul meyarları**
- `requirements.txt`-də `voxa-dub[...]` yazılır.
- CI-da `scripts/check_docs.py` işləyir: `pip install "voxa[` və mövcud olmayan lokal fayl linkləri tapılanda job yıxılır.
- `docs/ARCHITECTURE.md` mühərrik növlərini (`tts`, `separation`, `asr`) və worker protokolunu təsvir edir.

**Vəziyyət (2026-12-18): görüldü.** `scripts/check_docs.py` ilk işə salınanda `voxa.py`-da da 4 istifadəçi mesajı tapdı
(XTTS, Anthropic, faster-whisper quraşdırma ipucları) — auditdə yalnız `requirements.txt` qeyd olunmuşdu; hamısı
düzəldi. CHANGELOG ad yoxlamasından çıxarılıb (keçmiş xətaları təsvir edir), `docs/audit/` tamamilə (dəlil kimi
sitat gətirir). `tests/test_check_docs.py` (3), CI lint job-unda addım.

---

## WP-06 · Thread büdcəsi və metrikalar 🟠

**Qəbul meyarları**
- `OMP_NUM_THREADS` qoyulubsa, dəyəri dəyişmir (test).
- Qoyulmayıbsa, `torch.get_num_threads()` hesablanan büdcəyə bərabər olur (test).
- Hər iş `<video>_work/metrics.json` yazır: mərhələlərin müddəti, pik RSS, mümkünsə pik VRAM.
- `voxa doctor` thread büdcəsini göstərir.
- Xarici auditin Phase 0 baza ölçməsi bu metrikalarla aparıla bilir.

**Vəziyyət (2026-12-18): görüldü.** `thread_budget`/`apply_thread_budget` (nüvələr ÷ `VOXA_PARALLEL_JOBS`, server
`maxConcurrentJobs`-dan ötürür; `--threads`; `OMP_NUM_THREADS`/`MKL_NUM_THREADS` yalnız qoyulmayıbsa yazılır),
`RunMetrics` → `metrics.json` (mərhələlər `[n/7]` sətirlərindən, `skipped` işarəsi, RTF, pik RAM — Windows-da
`GetProcessMemoryInfo`, başqa yerdə `resource` — pik VRAM, cihaz, thread). `voxa doctor` "Threads" sətri.
`tests/test_threads_metrics.py` (15). Canlı: 19.4 s demo, CPU, small: 4 thread 37.5 s / 12 thread 29.7 s transkripsiya,
pik 1.9 GB; təkrar işdə 6 mərhələ `skipped`, cəmi 1.4 s. Qeyd: mühərrik worker-lərinin (ayrı proseslər) yaddaşı
`peak_memory_mb`-a daxil deyil.

---

## WP-07 · Xidmət sağlamlığı və offline rejim 🟠

**Qəbul meyarları**
- Google və ya Edge əlçatan olmayanda konsol iş başlamazdan əvvəl xəbərdarlıq və alternativ seçimlər göstərir (e2e, saxta server ilə).
- "Offline" ön ayarı seçiləndə iş şəbəkəyə çıxmadan işləyir: test şəbəkə bloklanmış halda keçir (`conftest`-də PyPI artıq bloklanır, eyni üsul).
- README×3-də pulsuz yolun rəsmi olmadığı yazılır.

**Vəziyyət (2026-12-18): görüldü.** `service_check` (Google: hədəf dilə qısa tərcümə, ingilis hədəfdə ispancadan;
Edge: həmin dildə qısa sintez — səs siyahısı yox, çünki Edge siyahını verib sintezi rədd edə bilir), `GET /api/services`
(5 dəq keş), Studio xəbərdarlığı (bloklamır). `--offline` (`offline_problems`: şəbəkə mühərrikləri, URL, diskdə olmayan
Whisper/Piper modeli; `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, `VOXA_NO_UPDATE_CHECK`), Studio "Offline" açarı
(Ollama + Piper; çatışmayanı deyir). `tests/test_offline.py` (16). Canlı: bütün şəbəkə işləməyən proksiyə yönləndirilmiş
halda Chatterbox ilə alman dublyajı `--offline` ilə 7.8 dəq-də bitdi. Studio-da real Google rəddi göstərildi. README-də
"Commercial use" cədvəli pulsuz yolun rəsmi olmadığını artıq deyir (`Unclear: both use unofficial endpoints`).
Tapıntılar: (1) bu kompüterin qlobal Python-unda Piper sınıqdır (onnxruntime 1.17 + NumPy 2), Voxa xətası deyil;
(2) Piper uğursuz olanda mesaj "Check the engine's API key / endpoint" deyir — lokal mühərrik üçün yanlış ipucu;
(3) `requests` lokal Ollama sorğularını da `HTTP_PROXY`-dən keçirir — korporativ proksidə problem ola bilər.

---

## WP-08 · Terminologiya lüğəti 🟡

**Qəbul meyarları**
- `--glossary terms.csv` ilə LLM tərcüməsində terminlər qorunur. Saxta LLM terminləri pozanda sətir bir dəfə təkrar göndərilir (test).
- Google yolunda placeholder-lər geri qaytarılır. Placeholder itəndə sətir hesabatda "yoxlanmalı" kimi işarələnir (test).
- Konsolda lüğət redaktə olunur və işə ötürülür (e2e).
- Mərhələ imzası (`stage_signature`) lüğətin hash-ini daxil edir: lüğət dəyişəndə tərcümə yenidən aparılır (test).

---

## WP-09 · Struktur hadisə protokolu 🟡

**Qəbul meyarları**
- `docs/EVENTS.md` sxemi sənədləşdirir. `tests/test_events.py` CLI-nin JSON çıxışını sxemlə yoxlayır.
- Server mərhələni, səhvi və nəticə faylını yalnız JSON hadisələrindən oxuyur. `STEP_RE` və emoji yoxlaması silinir.
- Köhnə loq mətnini dəyişmək (məsələn, "✓"-ni silmək) konsol testlərini yıxmır.
- 8 mərhələli konveyer UI tərəfindən düzgün göstərilir (test).

---

## WP-10 · Keyfiyyət paneli 🟡

**Qəbul meyarları**
- İş bitəndə `quality` hadisəsi göndərilir: drift p50/p95/max, sürətləndirilən sətirlərin payı, qısaldılan sətirlər, (gate açıqdırsa) WER.
- Konsol xülasəni və problemli sətirlərin siyahısını göstərir. Klik redaktorda həmin sətri açır (e2e).

---

## WP-11 · Təhlükəsizlik paketi 🟡

**Qəbul meyarları**
- Başqa localhost portundan gələn dəyişiklik sorğusu tokensiz rejimdə 403 alır (test).
- Konsol və Studio əvvəlki kimi işləyir (e2e).
- `JobConfigModel` siyahıdan kənar `translator`, `tts` və `targetLang` dəyərlərini, eləcə də kitabxanada olmayan `voiceSample`-ı rədd edir (test).
- `--hf-token` istifadə olunanda xəbərdarlıq yazılır, `--hf-token-file` işləyir.
- Docker konteyneri UID 1000 ilə işləyir. `docker run ... voxa doctor` keçir. `HEALTHCHECK` sağlam vəziyyət göstərir.

---

## WP-12 · Asılılıq gigiyenası 🟡

**Qəbul meyarları**
- CI-da `pip-audit` və `npm audit --omit=dev` işləyir. Əvvəlcə yalnız hesabat verir, kritik tapıntıda job yıxılır.
- Relizdə `constraints.txt` (uv lock-dan) yaradılır, Docker və installer onu istifadə edir.
- Eyni tag-dan iki build eyni paket versiyalarını verir.

---

## WP-13 · Konsol testləri 🟡

**Qəbul meyarları**
- `npm test` (Vitest) CI-da işləyir. `lib/job-config.ts` və `lib/api.ts` üçün testlər var.
- Mövcud axe testi (`tests/test_e2e.py:266`) dəyişmədən keçir.

---

## WP-14 · Çox trekli ixrac 🟡

**Qəbul meyarları**
- `--keep-original-track` ilə MP4-də iki audio trek olur, dil teqləri ISO 639-2 formatında yazılır (ffprobe testi).
- `--export-stems` səs, fon və dublyaj WAV fayllarını yazır.
- Konsolda hər iki seçim var.

---

## WP-15, WP-16, WP-23 · Kiçik işlər ⚪

- **WP-15:** defolt LLM modelləri bir cədvəldə saxlanılır. `voxa doctor --online` modelin mövcudluğunu yoxlayır.
  Qəbul: provayder saxta cavab verəndə doctor xəbərdarlıq edir.
- **WP-16:** `job.events` `deque(maxlen=HISTORY_EVENTS)` olur. `except Exception: pass` blokları loq yazır.
  Qəbul: 10 000 hadisədən sonra yaddaşda 2 000 qalır (test).
- **WP-23:** hər bayrağın həm `_`, həm `-` forması qəbul olunur, `--help` defisli formanı göstərir.
  Qəbul: köhnə yazılışla bütün mövcud testlər keçir.

---

## WP-17 · `voxa.py`-ın bölünməsi ⚪ (strateji)

**Qaydalar**
- Hər mərhələ ayrıca PR-dır və davranış dəyişikliyi yoxdur.
- `import voxa; voxa.<köhnə ad>` işləməyə davam edir (`tests/test_packaging.py`-a fasad testi əlavə olunur).
- Wheel-də yeni paket qovluqları var (`scripts/check_wheel_console.py` genişlənir).

**Qəbul meyarları (hər mərhələ üçün)**
- Bütün testlər dəyişmədən keçir. Golden test nəticələri bayt-bayt eynidir.
- `voxa --help` torch yükləmədən açılır (son mərhələdə), vaxt əvvəlki ilə müqayisədə ölçülür.

---

## WP-18 · Engine pool ⚪

**Qəbul meyarları**
- Eyni videonun 3 dilə dublyajında Whisper bir dəfə yüklənir (loq/metrikada görünür).
- Boş qalma TTL-indən sonra modellər yaddaşdan çıxır (test).
- Pool çökəndə iş aydın səhvlə bitir və pool yenidən başlayır.
- Xarici auditin Phase 3 meyarları ilə uyğunlaşdırılır.

---

## WP-19 · Zaman xətti redaktoru ⚪

**Qəbul meyarları**
- Dalğa forması və sətir blokları 60 dəqiqəlik videoda donmadan göstərilir (virtualizasiya, `@tanstack/react-virtual` artıq asılılıqdadır).
- Sətri sürüşdürmək yalnız həmin sətri yenidən səsləndirir (`synthesized_lines.json`).
- Klaviatura ilə tam idarə olunur, axe 0 kritik pozuntu verir.

---

## WP-20 · Lip-sync mühərriki ⚪

**Ön şərt:** MuseTalk-ın kod və çəki lisenziyası, eləcə də onun asılılıqlarının (üz aşkarlama və s.) lisenziyası
yoxlanmalı və NOTICE-ə yazılmalıdır.

**Qəbul meyarları**
- `voxa engines install musetalk` ayrıca mühitdə qurulur. Əsas mühitə heç bir asılılıq düşmür (test).
- `--lipsync` yalnız quraşdırılanda görünür. GPU yoxdursa, aydın xəbərdarlıq verilir.
- 30 saniyəlik testdə nəticə videosu orijinal FPS və ölçüdə olur.

---

## WP-21, WP-22, WP-24 · Məhsul işləri ⚪

- **WP-21 Kommersiya üçün təhlükəsiz rejim:** yandırılanda qeyri-kommersiya mühərrikləri seçilə bilmir (test),
  nəticə ilə yanaşı `licences.txt` yaradılır.
- **WP-22 Benchmark:** az/tr/kk/uz/ka, Whisper turbo / GigaAM / Google / LLM. Təkrarlana bilən skript və saytda cədvəl.
- **WP-24 Layihə faylı, batch UI, API:** ayrıca dizayn sənədi tələb edir. Bu audit onu yalnız istiqamət kimi qeyd edir.

---

## Ümumi qaydalar (bütün paketlər üçün)

- Hər paketdə: `ruff check .`, tam `pytest`, `npm run lint`, `tsc`, `check:messages`, `check:contrast` və `next build` keçməlidir.
- İstifadəçiyə görünən hər dəyişiklik 3 dildə olmalıdır.
- CHANGELOG `[Unreleased]` bölməsi yenilənir.
- UI-yə təsir edən dəyişiklik brauzerdə canlı yoxlanır.
- Commit, push və tag yalnız icazə ilə edilir. Tag yalnız reliz commit-i push edilib CI yaşıl olandan sonra qoyulur.
