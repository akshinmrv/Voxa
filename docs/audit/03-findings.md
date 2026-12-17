# 3. Ətraflı tapıntılar

Hər tapıntıda: ciddilik, status, dəlil (fayl:sətir), təsir, tövsiyə olunan həll və səy.
İşarələrin mənası [README](README.md#işarələr)-dədir. Tapıntılar ciddiliyə görə sıralanıb.

| ID | Ciddilik | Status | Qısa |
|---|---|---|---|
| LEG-01 | 🔴 | Təsdiqlənib | Saytda və repoda başqasının videosu (bilibili su nişanı, real insanlar) |
| AI-01 | 🟠 | Təsdiqlənib | Konsol Whisper `base` ilə işləyir, CLI `turbo` ilə |
| AI-02 | 🟠 | Təsdiqlənib | Defolt tərcüməçi ilə uzun sətirlər qısaldıla bilmir |
| AI-03 | 🟠 | Təsdiqlənib | Google tərcüməsi: kontekst yox, dil avto, gözləməsiz təkrar |
| REL-01 | 🟠 | Təsdiqlənib | Defolt yol rəsmi olmayan iki xidmətə bağlıdır |
| OPS-01 | 🟠 | Təsdiqlənib | Yüklənən videolar heç vaxt silinmir və iki dəfə saxlanılır |
| DX-01 | 🟠 | Təsdiqlənib | `requirements.txt` başqa (köhnə) PyPI paketinin adını göstərir |
| PERF-01 | 🟠 | Təsdiqlənib + xarici | CPU thread büdcəsi yoxdur |
| ARX-01 | 🟡 | Təsdiqlənib | `voxa.py` monolitdir (6 919 sətir) |
| ARX-02 | 🟡 | Təsdiqlənib | Server CLI-nin mətn loqunu regex ilə oxuyur |
| SEC-01 | 🟡 | Potensial | Tokensiz rejimdə istənilən localhost portu API-ni idarə edə bilir |
| SEC-02 | 🟡 | Təsdiqlənib | API açarları və HF token CLI arqumenti kimi qəbul olunur |
| SEC-03 | 🟡 | Təsdiqlənib | İş konfiqurasiyası serverdə tam yoxlanmır, səs nümunəsi istənilən yol ola bilər |
| SEC-04 | 🟡 | Təsdiqlənib | Asılılıq zəifliklərinin skanı yoxdur, Python lock faylı yoxdur |
| SEC-05 | 🟡 | Təsdiqlənib | Docker image root kimi işləyir |
| PERF-02 | 🟡 | Təsdiqlənib | Hər iş modeli yenidən yükləyir, paralel iş defoltu 1 |
| AI-04 | 🟡 | Təsdiqlənib | Terminologiya lüğəti (glossary) yoxdur |
| AI-06 | 🟡 | Təsdiqlənib (canlı) | Keyfiyyət yoxlaması defolt `tiny` modeli ilə işləyir, az resurslu dillərdə yalançı xəbərdarlıq verir |
| DOC-01 | 🟡 | Təsdiqlənib | ARCHITECTURE.md GigaAM-ı tanımır |
| AI-05 | ⚪ | Təsdiqlənib | Defolt LLM modelləri köhnəlib və ya bahadır |
| ARX-03 | ⚪ | Təsdiqlənib | Prosesə qlobal dəyişən vəziyyət |
| ARX-04 | ⚪ | Təsdiqlənib | 80 ədəd `except Exception` |
| ARX-05 | ⚪ | Təsdiqlənib | İş hadisələri yaddaşda limitsiz böyüyür |
| UX-01 | ⚪ | Təsdiqlənib | CLI bayraqlarının adlandırılması qarışıqdır |
| UX-02 | ⚪ | Təsdiqlənib | CLI-də hədəf dil defoltu `ru` |
| QA-01 | ⚪ | Təsdiqlənib | Konsolda komponent səviyyəsində unit test yoxdur (axe yoxlaması isə var) |

---

## 🔴 LEG-01 · Saytda və repoda üçüncü tərəfin videosu

**Status:** Təsdiqlənib (canlı)

**Dəlil**
- `web/public/demo/original.mp4` git-də izlənir (commit `91dd00f`, 2026-07-14). 5-ci saniyədən çıxarılan kadrda
  yuxarı solda Çin dilində kanal adı və **bilibili** su nişanı var. Kadrda tanınan iki real insan görünür.
- Eyni qovluqda ondan törəmə fayllar: `dub_az.mp4`, `dub_tr.mp4`, `dub_fr.mp4`, `drift_comparison.mp4`, `drift-poster.jpg`.
- `curl -I https://voxa.servoogle.com/demo/original.mp4` → `HTTP/1.1 200 OK`. Next.js `public/` qovluğunu
  olduğu kimi paylayır, yəni fayl saytda açıqdır, səhifələr ona link verməsə də.
- Tarixçədə əvvəllər README-də olan `docs/assets/voxa_drift.gif` (commit `c4a6614`-də silinib) da saytın
  ekran yazısıdır və həmin videonun kadrlarını göstərir.
- `docs/BENCHMARK.md:17,29` bu videoya istinad edir. Lokal launch kit (`docs/marketing/`, git-ə daxil deyil)
  isə onu artıq düzgün şəkildə "⛔ başqasının videosu, press kit-də yox" kimi işarələyib.

**Təsir.** Müəllif hüququ və şəxsi görüntü hüququ riski var. Videonun dublyaj olunmuş versiyaları törəmə əsər sayılır.
Şikayət gələrsə, GitHub DMCA ilə repo-nu bağlaya bilər, Vercel isə domeni. Show HN kimi ictimai təqdimatda
bu, birbaşa reputasiya riskidir.

**Həll**
1. `web/public/demo/` qovluğunu silmək, sonra öz demo ilə əvəz etmək. Layihədə artıq bir dəfə slayd + Edge səsi
   ilə öz demo video hazırlanıb (README ekran görüntüləri üçün). Eyni yolla 15–20 saniyəlik demo hazırlanır.
2. `docs/BENCHMARK.md`-dən istinadı çıxarmaq, bazanı yeni demo üzərində yenidən ölçmək.
3. Faylları git tarixçəsindən də təmizləmək (dağıdıcıdır, force-push tələb edir).

**Səy:** S (silmə) + M (yeni demo və benchmark).

**Yeniləmə (2026-12-17, istifadəçinin qərarı ilə):** fayllar HEAD-dən və bütün tarixçədən (main və 34 tag) silindi,
`docs/BENCHMARK.md` istinadı çıxarıldı. Öz demo videosunun hazırlanması və benchmark-ın yenidən ölçülməsi
hələ qalır (WP-01). Qalıq risklər [06-roadmap.md](06-roadmap.md)-dədir.

---

## 🟠 AI-01 · Konsol zəif Whisper modeli ilə transkripsiya edir

**Status:** Təsdiqlənib

**Dəlil**
- Konsol: `web/lib/job-config.ts:42` — `whisperModel: choice.whisperModel ?? "base"`.
- Server: `voxa_server.py:207` — `whisperModel: str = "base"`.
- CLI: `voxa.py:5843` — `--whisper_model` defoltu `"turbo"`.
- Ayarlarda defolt Whisper modelini seçmək mümkün deyil. `web/components/settings/` qovluğunda `whisperModel` yoxdur.
- Bu layihədə aparılmış ölçmə (FLEURS az, 150 cümlə): WER `base` **76.4%**, `turbo` 21.6%, `large-v3` 21.1%, GigaAM 6.7%.

**Təsir.** Konsolun (əsas istifadəçi yolunun) keyfiyyəti CLI-dən xeyli aşağıdır. Transkripsiya səhvi tərcüməyə,
oradan da səsə keçir. İngilis dilində `base` qəbul ediləndir, Türk dilləri və digər az resurslu dillərdə isə nəticə
istifadəyə yararsız olur. İstifadəçi səhvi Voxa-nın özündə görür, səbəbi isə defolt seçimdir.

**Həll**
- Defoltu cihazdan asılı etmək: CUDA varsa `turbo`, yalnız CPU varsa `small`. CPU-da sürət belə bir qədər azalır.
- Ayarlara "Defolt Whisper modeli" sətri əlavə etmək (`defaultTranscriber`-in yanında).
- GigaAM qurulubsa və mənbə dil onun 21 dilindəndirsə, Studio bunu təklif etsin.
- Konsol, server və CLI defoltları bir yerdən oxunsun (`/api/options` defoltu qaytarsın).

**Səy:** S–M.

---

## 🟠 AI-02 · Defolt tərcüməçi ilə uzun sətirlər qısaldılmır

**Status:** Təsdiqlənib

**Dəlil**
- `voxa.py:2943-2953` `_line_shortener` funksiyası tərcüməçi `LLM_PROVIDERS` siyahısında deyilsə `None` qaytarır.
  Google (defolt, `voxa.py:5868`) və Ollama bu siyahıda deyil.
- Vaxt planı (`voxa.py:3396-3401`): `NATURAL_SPEEDUP = 1.10`, `MAX_SPEEDUP = 1.25`, `MAX_LAG_MS = 400`.
  Qısaltma olmadıqda yeganə vasitələr sürətləndirmə və gecikmədir.

**Təsir.** Hədəf dil mənbədən uzun olanda (ingiliscədən almanca, rusca, azərbaycancaya tərcümədə tez-tez olur)
sətir 1.25× sürətlə oxunur və növbəti sətrə gecikir. Defolt yolda sinxronun keyfiyyəti LLM yolundan aşağıdır.
README isə sinxronu əsas üstünlük kimi təqdim edir.

**Həll**
- Ollama-nı da qısaldıcı kimi qoşmaq (`_shorten_for_time` lokal modellə işləyə bilər).
- Google üçün tərcümədən **əvvəl** uzunluq büdcəsini nəzərə alan yol: mənbə sətri ifadə olaraq bölmək və ya
  LLM/Ollama mövcuddursa yalnız "uzun gələn" sətirlər üçün onu çağırmaq (hibrid).
- Qısaldıla bilməyən sətirləri iş hesabatında ayrıca göstərmək.

**Səy:** M.

---

## 🟠 AI-03 · Google tərcüməsinin texniki zəiflikləri

**Status:** Təsdiqlənib

**Dəlil** (`voxa.py:2309-2346`, `translate_with_retry`)
- `GoogleTranslator(source='auto', ...)`: hər sətrin dili ayrıca avtomatik təyin olunur. Bilinən mənbə dil
  (`--source-lang` və ya Whisper-in nəticəsi) ötürülmür.
- Hər sətir ayrıca göndərilir, qonşu sətirlər kontekst kimi verilmir. LLM yolunda isə kontekst var
  (`_LLM_CONTEXT_OVERLAP = 3`, `voxa.py:2788`).
- `for attempt in range(max_retries)` dövrəsində cəhdlər arasında gözləmə (`sleep`/backoff) yoxdur.
- Hamısı uğursuz olanda orijinal mətn qaytarılır (`return text`). Sonra `_untranslated_lines` bunu tutur,
  amma iş artıq yarım tərcümə ilə davam edə bilir.

**Təsir.** Qısa sətirlərdə ("OK", ad, rəqəm) dil səhv təyin olunur. Əvəzliklər və cins uyğunluğu cümlədən cümləyə
dəyişir. Gözləməsiz təkrar rate limit-i (bu layihədə dəfələrlə müşahidə olunub) daha da pisləşdirir.

**Həll:** `source=<bilinən dil>` ötürmək; eksponensial backoff + jitter; sətirləri bloklarla (ayırıcı ilə) göndərmək;
rate limit-də qalan sətirləri fallback tərcüməçiyə ötürmək.

**Səy:** S–M.

---

## 🟠 REL-01 · Defolt yol rəsmi olmayan xidmətlərə bağlıdır

**Status:** Təsdiqlənib

**Dəlil**
- Tərcümə: `deep-translator` paketi (`pyproject.toml`, `voxa.py:103`). Bu paket Google Translate-in veb interfeysindən
  istifadə edir, rəsmi Cloud Translation API-dən yox.
- Səs: `edge-tts` (Microsoft Edge "Read aloud" xidməti). `pyproject.toml`-dakı şərh: Microsoft köhnə versiyaları
  403 ilə rədd edir, 7.3.0 "2026-cı ilin oktyabrından bəri tələb olunan" tokeni əlavə edib.
- Bu layihədə 2026-11 və 2026-12-də Google bu IP-ni dəfələrlə limitləyib ("too many requests"). Canlı testlərdə
  tərcümə əl ilə verilməli olub.

**Təsir.** "Açarsız, pulsuz" defolt yol hər an xəbərdarlıqsız sına bilər. SLA yoxdur. Kommersiya istifadəsi
xidmət şərtləri baxımından boz zonadır. Sınma anında istifadəçi Voxa-nı günahlandırır.

**Həll**
- Bu yolu sənəddə və UI-də "pulsuz / rəsmi olmayan" kimi işarələmək.
- Başlanğıcda sağlamlıq yoxlaması: Google/Edge cavab vermirsə, istifadəçiyə dərhal alternativ təklif etmək
  (Ollama, OpenAI, Piper).
- Tam lokal, rəsmi yol: tərcümə üçün Ollama və ya lisenziyası uyğun açıq model, səs üçün Piper/VoxCPM2.
  "Offline rejim" bir düymə ilə seçilsin.

**Səy:** M.

---

## 🟠 OPS-01 · Disk boşaldılmır

**Status:** Təsdiqlənib

**Dəlil**
- `voxa_server.py:1533-1547` `/api/upload` faylı `.voxa_serve/uploads/` qovluğuna yazır. Ölçü limiti yoxdur.
- `voxa_server.py:1752` iş yaradılanda fayl iş qovluğuna **kopyalanır** (`shutil.copy2`).
- `UPLOAD_DIR` üçün heç bir silmə kodu yoxdur (`grep unlink|rmtree` yalnız səs kitabxanasını və nəticələri göstərir).
- `<video>_work/` qovluqları (WAV çıxarışları, hər sətrin klipləri) CLI-də də saxlanılır. `voxa clean` əmri yoxdur.

**Təsir.** Hər yüklənən video diskdə iki dəfə qalır. 2 GB-lıq video 4 GB tutur, üstəlik iş faylları. Laptopda bir neçə
həftəlik istifadədən sonra disk dolur, səbəb istifadəçiyə görünmür. Uzaq rejimdə (`--host 0.0.0.0`) token sahibi
limitsiz yükləmə ilə diski doldura bilər.

**Həll**
- Kopyalamaq əvəzinə köçürmək (`os.replace`) və ya hardlink.
- Ayarlarda "Yaddaş" bölməsi: ölçü, köhnə işləri silmə, TTL (məsələn 30 gün).
- `voxa clean [--older-than 30d]` CLI əmri.
- `/api/upload` üçün konfiqurasiya edilə bilən limit (defolt məsələn 10 GB) və diskdə boş yer yoxlaması.

**Səy:** M.

---

## 🟠 DX-01 · `requirements.txt` başqa paketin adını göstərir

**Status:** Təsdiqlənib

**Dəlil.** `requirements.txt:5-8`: `pip install "voxa[xtts]"`, `"voxa[piper]"`, `"voxa[faster]"`, `"voxa[anthropic]"`.
`pyproject.toml`-un öz şərhi: "`voxa` on PyPI is an unrelated, abandoned package (v0.0.2, 2023)". Düzgün ad `voxa-dub`-dır.

**Təsir.** Göstərişə əməl edən istifadəçi başqasının paketini quraşdırır. Bu, ən azı çaşqınlıqdır. O paket ələ
keçirilərsə, təchizat zənciri riskinə çevrilir.

**Həll:** adları `voxa-dub[...]` etmək və CI-ya sənədlərdə `pip install "voxa[` axtaran sadə yoxlama əlavə etmək.

**Səy:** S.

---

## 🟠 PERF-01 · CPU thread büdcəsi yoxdur

**Status:** Təsdiqlənib (kodda yoxdur), təsiri xarici mənbədən

**Dəlil.** Bütün Python kodunda `torch.set_num_threads`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` yoxdur
(`grep` boş nəticə verir). Eyni prosesdə Whisper, paralel TTS (`--tts-workers 4`) və noisereduce işləyir.
Server bir neçə işi ayrı proseslərdə buraxa bilir (`CONCURRENT_JOBS_MAX = 4`, `voxa_server.py:185`).
Hər proses torch-un defoltu ilə bütün nüvələri götürür.
Xarici performans auditi (F-01) bunun ölçülmüş yavaşlamaya səbəb olduğunu göstərir.

**Təsir.** Paralel işlərdə və ya CPU rejimində nüvələr üçün rəqabət yaranır, ümumi vaxt artır.

**Həll:** `nüvələr / paralel iş sayı` qədər thread büdcəsi. İstifadəçi `OMP_NUM_THREADS`-i özü qoyubsa, ona toxunulmamalıdır.
Doctor-da göstərmək.

**Səy:** S–M.

---

## 🟡 ARX-01 · `voxa.py` monolitdir

**Status:** Təsdiqlənib

**Dəlil.** 6 919 sətir, 348 KB, 229 üst səviyyəli funksiya. `process_video` təxminən 510 sətirdir (`voxa.py:5235-5745`),
`main` təxminən 450 sətir (`voxa.py:5805-6256`). ASR, tərcümə, 7 TTS mühərriki, vaxt planı, miksləmə, doctor,
yeniləmə yoxlaması, CLI eyni fayldadır. `docs/ARCHITECTURE.md` bunu bilərəkdən seçilmiş qərar kimi təsvir edir.

**Təsir.** Yeni töhfəçinin işə başlaması çətinləşir. Merge konfliktləri bir faylda toplanır. Ayrı hissələri
kitabxana kimi istifadə etmək olmur. İmport vaxtı da artır: `voxa --help` torch, whisper və başqalarını yükləyir.

**Həll.** "Böyük partlayış" olmadan mərhələli bölmə: `voxa/` paketi (`asr.py`, `translate.py`, `tts/`, `timing.py`,
`mix.py`, `cli.py`, `doctor.py`). `voxa.py` fasad kimi qalır və köhnə importları yenidən ixrac edir.
İlk addım ən təmiz sərhədi olan `timing` (`_plan_line` artıq "pure"-dur) və `doctor` olsun.

**Səy:** XL (mərhələlərlə).

---

## 🟡 ARX-02 · Server ilə CLI arasında mətn loquna bağlı əlaqə

**Status:** Təsdiqlənib

**Dəlil**
- `voxa_server.py:172` `STEP_RE = re.compile(r"\[(\d)/7\]")`: mərhələ sayı sabit 7-dir və yalnız bir rəqəm tutur.
- `voxa_server.py:745` `done = ("✓" in line) or ("already completed" in line)`: emoji və ingiliscə mətnə bağlıdır.
- `voxa_server.py:481` `error_from_log_line` səhvi loq sətrindən çıxarır.
- CLI-də artıq `--log-format json` var (`voxa.py:6040`), server ondan istifadə etmir.

**Təsir.** Loq mətnindəki istənilən dəyişiklik (tərcümə, emoji, 8-ci mərhələ) konsolda irəliləməni səssizcə sındırır.
Səhv mesajları evristikaya əsaslanır.

**Həll.** Server `--log-format json` ilə işləsin. Struktur hadisələr (`{"event":"stage","n":3,"of":7,"state":"done"}`,
`{"event":"error","code":...}`) ayrıca sənədləşdirilmiş protokol olsun və uyğunluq testi ilə qorunsun.

**Səy:** M.

---

## 🟡 SEC-01 · Tokensiz rejimdə lokal etibar sərhədi geniş qalır

**Status:** Potensial

**Dəlil**
- `voxa_server.py:1336-1341` CORS: `allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?"`, yəni istənilən port.
- `admission()` (`voxa_server.py:1122`) tokensiz rejimdə origin loopback-dirsə dəyişiklik sorğusunu qəbul edir.
- `require_local` (`voxa_server.py:1194`) yalnız müştəri IP-sini yoxlayır.

**Təsir.** Eyni kompüterdə başqa portda işləyən veb səhifə (məsələn, zərərli npm paketi olan dev server və ya
lokal açılmış HTML) Voxa API-sinə yaza bilər: ayarları dəyişmək, mühərrik quraşdırmaq, açar yazmaq, iş başlatmaq.
DNS rebinding qoruması isə yaxşı qurulub.

**Həll.** CORS-u konsolun öz origin-inə (və dev üçün açıq bayraqla `:3000`-ə) daraltmaq. Tokensiz rejimdə də
dəyişiklik sorğuları üçün sessiya CSRF tokeni tələb etmək. Studio pəncərəsi bu tokeni avtomatik ötürə bilər.

**Səy:** M.

---

## 🟡 SEC-02 · Sirlər CLI arqumenti kimi qəbul olunur

**Status:** Təsdiqlənib

**Dəlil.** `voxa.py:5881` `--{provider}_api_key`, `voxa.py:5922` `--openai-tts-api-key`, `voxa.py:6035` `--hf-token`.
Server bunları istifadə etmir, açarları mühit dəyişəni ilə ötürür (`diarize_args` şərhi, `voxa_server.py:1268-1271`).

**Təsir.** Arqumentlər `ps`, Task Manager və shell tarixçəsində görünür. Paylaşılan maşında açar sızır.

**Həll.** Bayraqları saxlamaq, amma istifadə olunanda xəbərdarlıq vermək. `--*-api-key-file` və ya stdin variantı
əlavə etmək. Sənədlərdə yalnız `.env` və mühit dəyişənini tövsiyə etmək.

**Səy:** S.

---

## 🟡 SEC-03 · İş konfiqurasiyası serverdə tam yoxlanmır

**Status:** Təsdiqlənib

**Dəlil**
- `voxa_server.py:203-207`: `targetLang`, `translator`, `tts`, `whisperModel` sərbəst `str` sahələridir.
  `numSpeakers` və `maxSpeakers` üçün yuxarı hədd yoxdur.
- `voxa_server.py:1604-1608` `_voice_path`: kitabxana ID-si deyilsə, dəyər "olduğu kimi" fayl yolu kimi ötürülür.
- Arqumentlər `create_subprocess_exec` ilə shell-siz ötürülür, ona görə shell injection yoxdur. Bu yaxşıdır.

**Təsir.** Səhv dəyər 422 cavabı ilə dərhal yox, alt prosesdə gec və anlaşılmaz şəkildə düşür. Token rejimində
token sahibi serverdəki istənilən audio/video faylını səs nümunəsi kimi göstərə bilər (təsiri aşağıdır).

**Həll.** Sahələri `build_options()`-dəki siyahılarla yoxlamaq. `voiceSample` yalnız kitabxana ID-si qəbul etsin.
Rəqəm sahələrinə hədd (`1..20`) qoymaq.

**Səy:** S.

---

## 🟡 SEC-04 · Asılılıq riskləri izlənmir

**Status:** Təsdiqlənib

**Dəlil**
- `.github/workflows/*.yml`-də `pip-audit`, `osv-scanner`, CodeQL və ya `npm audit` yoxdur.
- Python asılılıqları yalnız aşağı hədlə verilib (`pyproject.toml`), `requirements.txt` versiyasızdır, lock faylı yoxdur.
  Veb tərəfdə `web/package-lock.json` var.
- Dependabot yalnız actions və pip üçündür (numpy/numba istisnası ilə).

**Təsir.** Eyni versiya iki gün ard-arda fərqli asılılıqlarla qurula bilər. Məlum CVE-lər görünmür.
Torch/transformers kimi böyük paketlər üçün bu real riskdir.

**Həll.** CI-a `pip-audit` və `npm audit --omit=dev` (yalnız xəbərdarlıq kimi başlamaq). Relizlər üçün `uv lock`
ilə constraints faylı və onun Docker/installer-də istifadəsi.

**Səy:** M.

---

## 🟡 SEC-05 · Docker image root kimi işləyir

**Status:** Təsdiqlənib

**Dəlil.** `Dockerfile`-da `USER` direktivi yoxdur (`EXPOSE 8000`, `ENTRYPOINT ["voxa"]`). `HEALTHCHECK` də yoxdur.

**Təsir.** Konteynerdən çıxış zəifliyi olarsa, host-a root kimi yazılan fayllar (`/data` mount) problem yaradır.
Mount olunmuş qovluqdakı fayllar host-da root sahibli qalır.

**Həll.** `useradd -u 1000 voxa` + `USER voxa`. Volume-lar üçün sənəd. `/api/health` üzərindən `HEALTHCHECK`.

**Səy:** S.

---

## 🟡 PERF-02 · Hər iş modelləri yenidən yükləyir

**Status:** Təsdiqlənib

**Dəlil.** `_run_steps` (`voxa_server.py:647`) hər iş üçün yeni `python voxa.py ...` prosesi başladır. Whisper,
XTTS və başqa modellər hər dəfə diskdən yüklənir. `CONCURRENT_JOBS_DEFAULT = 1` (`voxa_server.py:186`).
Mühərrik worker-ləri (`voxa_engines`) iş başına yaradılır.

**Təsir.** Qısa videolarda modelin yüklənməsi işin özündən uzun çəkə bilir. Bir neçə dil üçün eyni video
(konsol `targetLangs` × mənbə qədər iş yaradır) Whisper-i hər dəfə yükləyir. Transkripsiyanın özü keşdən gəlir.

**Həll.** Uzunömürlü "engine pool" prosesi (worker protokolu artıq JSON-lines-dır), model keşi və boş qalma TTL-i.
Bu, xarici performans auditinin Phase 3-ü ilə üst-üstə düşür.

**Səy:** L.

---

## 🟡 AI-04 · Terminologiya lüğəti yoxdur

**Status:** Təsdiqlənib

**Dəlil.** `glossary` sözü kodda yoxdur. Terminologiya yalnız LLM sistem promptunda xahiş kimi qeyd olunur
(`voxa.py:2759`). Google yolunda heç bir nəzarət yoxdur.

**Təsir.** Brend adları, məhsul terminləri və şəxs adları tərcümə olunur və ya hər sətirdə fərqli yazılır.
Peşəkar (korporativ, təhsil) istifadəçi üçün bu, ilk şikayət mövzusudur.

**Həll.** `--glossary file.csv` (mənbə;hədəf;qeyd): LLM-ə məcburi siyahı kimi verilir, Google yolunda isə
placeholder ilə qorunur (tərcümədən əvvəl əvəzlənir, sonra geri qaytarılır). Tərcümədən sonra yoxlama aparılır
və pozulan sətirlər hesabatda göstərilir. Konsolda layihə lüğəti.

**Səy:** M.

---

## ⚪ QA-01 · Konsolda komponent səviyyəsində unit test yoxdur

**Status:** Təsdiqlənib

**Dəlil**
- `web/package.json`-da `test` skripti, vitest və ya jest yoxdur. Komponentlər yalnız `tests/test_e2e.py`
  (Playwright + `tests/e2e/fake_voxa.py`) ilə yoxlanır.
- Əlçatanlıq isə yaxşı yoxlanır: `tests/test_e2e.py:266-295` axe-core-u 7–8 səhifədə, qaranlıq və işıqlı
  temada, WCAG 2.2 AA və best-practice qaydaları ilə işlədir və **hər** pozuntuda yıxılır. Bundan əlavə
  55 komponent faylında `aria-`/`role`, 17 yerdə `prefers-reduced-motion`, CI-da `check:contrast` və
  `check:messages` var. Bu, güclü tərəfdir.
- Python tərəfində kod örtüyü (coverage) ölçülmür.

**Təsir.** `lines-view.tsx` (815 sətir) və `composer.tsx` (808 sətir) kimi böyük komponentlərdə məntiq
reqressiyası ancaq e2e ssenarisinə düşəndə tutulur.

**Həll.** Vitest + Testing Library ilə `lib/job-config.ts` kimi təmiz məntiq üçün testlər. Python üçün
`pytest --cov` hesabatı (hədd qoymadan, yalnız görünürlük üçün).

> Düzəliş (2026-12-17): auditin ilk variantında axe yoxlamasının olmadığı yazılmışdı. Bu səhv idi və düzəldilib.

**Səy:** M.

---

## 🟡 AI-06 · Keyfiyyət yoxlamasının modeli zəifdir

**Status:** Təsdiqlənib (canlı, 2026-12-17)

**Dəlil**
- `voxa.py:5864` `--gate-model` defoltu `"tiny"`-dir. Konsol `Ayarlar → Qabaqcıl → qualityGate` açılanda yalnız
  `--quality-gate` ötürür (`voxa_server.py:1291-1292`), yəni həmişə `tiny` işləyir.
- Yeni demo klipdə (`docs/BENCHMARK.md`) eyni Azərbaycan dublyajı `base` yoxlama modeli ilə 4 sətirdən 2-ni
  "səhv" işarələdi (WER 0.59). `large-v3` ilə 0 sətir işarələndi (WER 0.14), Whisper `turbo` isə mətni demək olar
  ki, sözbəsöz yazdı. `tiny` `base`-dən də zəifdir.

**Təsir.** Az resurslu dillərdə istifadəçi düzgün dublyaj üçün "yoxla" xəbərdarlığı alır və yoxlamaya inamını itirir.
XTTS yolunda isə yalançı işarə lazımsız yenidən sintezə səbəb olur (`XTTS_REGEN_ATTEMPTS`).

**Həll.** Yoxlama modelini hədəf dilə görə seçmək: yaxşı resurslu dillər üçün `base`, digərləri üçün `small`
və ya daha böyük model. Ayarlarda göstərmək. Xəbərdarlıq mətnində hansı modelin yoxladığını yazmaq.

**Səy:** S.

---

## 🟡 DOC-01 · Arxitektura sənədi köhnəlib

**Status:** Təsdiqlənib

**Dəlil.** `docs/ARCHITECTURE.md:9` `voxa_engines/` cədvəlində "Chatterbox, VoxCPM2, Demucs" yazılıb, GigaAM yoxdur.
Faylda `gigaam` sözü ümumiyyətlə yoxdur.

**Təsir.** Yeni töhfəçi `asr` növlü mühərrikin varlığını bilmir.

**Həll.** Mühərrik növlərini (`tts`, `separation`, `asr`) və worker protokolunu sənədləşdirmək.

**Səy:** S.

---

## ⚪ AI-05 · Defolt LLM modelləri

**Status:** Təsdiqlənib

**Dəlil.** `voxa.py:142-147`: `DEFAULT_OPENAI_MODEL = "gpt-5"`, `DEFAULT_ANTHROPIC_MODEL = "claude-opus-4-8"`,
`DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini"`. `voxa.py:829`: `DEFAULT_DELIVERY_MODEL = "gpt-4o-mini"`.

**Təsir.** Subtitr tərcüməsi üçün ən bahalı səviyyəli model defolt seçilib. Digər tərəfdən köhnə modellər
gələcəkdə provayderdə bağlana bilər. Defoltlar kodun içindədir və relizsiz yenilənmir.

**Həll.** Tərcümə üçün sürət/qiymət balansı olan cari modelləri defolt etmək (Anthropic üçün Sonnet və ya Haiku
sinfi). Modelləri bir cədvəldə saxlamaq. Doctor-da "bu model provayderdə mövcuddurmu" yoxlaması.

**Səy:** S.

---

## ⚪ ARX-03 · Qlobal dəyişən vəziyyət

**Dəlil.** `voxa.py`-da 9 `global` ifadəsi, məsələn `_GOOGLE_REFUSED` (`:2280`), `_TIMING` (`:3661`),
`_EDGE_REFUSED_HINTED` (`:3955`).

**Təsir.** Bir proses = bir iş modelində problem yaratmır, amma kodu kitabxana kimi və ya engine pool-da
istifadə etməyə mane olur (PERF-02 ilə bağlıdır).

**Həll.** Bu vəziyyəti `RunContext` obyektinə köçürmək. **Səy:** M.

---

## ⚪ ARX-04 · Geniş `except Exception`

**Dəlil.** `voxa.py`-da 80 ədəd `except Exception`. Onlardan 3-ü birbaşa `pass` ilə bitir.

**Təsir.** Bəzi səhvlər səssizcə udulur, diaqnostika çətinləşir.

**Həll.** Ən azı `_LOG.debug(..., exc_info=True)` əlavə etmək, gözlənilən istisnaları daraltmaq. **Səy:** M.

---

## ⚪ ARX-05 · İş hadisələri yaddaşda limitsiz böyüyür

**Dəlil.** `voxa_server.py:492` `job.events.append(event)`. Diskə yazılanda yalnız son 2 000 saxlanılır
(`HISTORY_EVENTS`, `:315`), yaddaşdakı siyahı isə kəsilmir.

**Təsir.** Uzun işlər və çoxlu tqdm sətirləri ilə yaddaş yavaş-yavaş artır. Server uzun müddət açıq qalanda
bu daha çox hiss olunur.

**Həll.** `collections.deque(maxlen=...)` və ya ring buffer. **Səy:** S.

---

## ⚪ UX-01 · CLI bayraqlarının adları qarışıqdır

**Dəlil.** Alt xətli: `--target_lang`, `--whisper_model`, `--ollama_model`, `--llm_batch_size`, `--max_sentence_duration`.
Defisli: `--output-dir`, `--whisper-backend`, `--source-lang`, `--tts-workers`.

**Təsir.** Yadda saxlamaq çətindir, səhv yazılır.

**Həll.** Hər ikisini qəbul etmək, sənədlərdə defisli formanı göstərmək, köhnə formanı uzunmüddətli alias kimi saxlamaq.
**Səy:** S.

---

## ⚪ UX-02 · CLI-də hədəf dil defoltu `ru`

**Dəlil.** `voxa.py:5840` `--target_lang`, `default="ru"`.

**Təsir.** Dil göstərmədən işə salan istifadəçi gözləmədiyi nəticə alır.

**Həll.** Hədəf dili məcburi etmək və ya yoxdursa aydın səhv vermək. Bu davranış dəyişikliyidir və
CHANGELOG-da qeyd olunmalıdır. **Səy:** S.
