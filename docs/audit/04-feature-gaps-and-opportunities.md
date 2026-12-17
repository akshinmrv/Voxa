# 4. Funksiya boşluqları və innovasiya imkanları

## 4.1 Rəqib mənzərəsi

> Mənbələr ikinci dərəcəlidir (vendor bloqları, icmallar, 2026). Qiymətlər və dil sayları mənbələr arasında
> ziddiyyətlidir. Qərar verməzdən əvvəl rəsmi səhifələrdə yoxlanmalıdır. Ulduz sayları yoxlanmayıb.

### Kommersiya platformaları

| Platforma | Güclü tərəfi | Zəif tərəfi | Voxa-ya münasibət |
|---|---|---|---|
| **ElevenLabs Dubbing Studio** | Səs keyfiyyəti, klonlama; bir 2026 mənbəsinə görə Dubbing v2 90+ dil; Starter planı ~$6/ay | Mənbələrə görə vizual lip-sync yoxdur, audio trek qaytarır; bulud və kredit modeli | Voxa lokal və pulsuzdur, səs keyfiyyətində geri qalır |
| **HeyGen Video Translate** | Lip-sync bir axında; 175+ dil (vendorun öz iddiası) | Bahalıdır (mənbələrdə ~$24–99/ay); bulud | Voxa-da lip-sync yoxdur |
| **Rask, Dubverse, Perso** | Komanda iş axınları, redaktorlar | Bulud, abunə | Voxa-da layihə və komanda konsepsiyası yoxdur |

### Açıq mənbə alternativlər

| Layihə | Fokus | Voxa-dan üstün | Voxa-dan zəif (kodu oxunmayıb, README-ə əsasən) |
|---|---|---|---|
| **pyVideoTrans** | Tam konveyer, Windows exe, çox rollu dublyaj | Provayder sayı, subtitr alətləri | Ölçülə bilən sinxron, lisenziya şəffaflığı |
| **VideoLingo** (Apache-2.0) | "Netflix səviyyəli" subtitrlər | Subtitr seqmentləşdirməsi, terminologiya | Desktop installer |
| **KrillinAI** | Qısa formatlı məzmun, şaquli video | Sosial şəbəkə formatları | — |
| **Linly-Dubbing** | Klonlama + lip-sync | Lip-sync | Quraşdırma sadəliyi |

### Voxa-nın mövqeyi

Voxa üç sahədə ciddi şəkildə fərqlənir. Bunları gücləndirmək funksiya sayında rəqabət aparmaqdan daha səmərəlidir:

1. **Ölçülə bilən sinxron.** Round-trip WER, sinxron drift-i, benchmark sənədi. Başqa alətlər "yaxşı səslənir" deyir,
   Voxa isə rəqəm göstərə bilir.
2. **Lisenziyanı bilən mühərrik seçimi.** Hər səsin kommersiya statusu kodda və NOTICE-dədir.
3. **Az resurslu dillərdə dəqiqlik.** GigaAM, tr→az düzəlişi. Azərbaycan, Türk, Qazax, Özbək kimi dillər
   böyük platformaların zəif olduğu bazardır.

## 4.2 Funksiya boşluqları

Dəyər (D) və səy (S) 1–5 şkalasındadır. Bal = D / S.

| # | Funksiya | Kimin üçün | D | S | Bal | Qeyd |
|---|---|---|---|---|---|---|
| G-01 | **Terminologiya lüğəti** (layihə üzrə, CSV) | Korporativ, təhsil | 5 | 2 | 2.5 | AI-04 |
| G-02 | **Zaman xətti redaktoru**: dalğa forması, sətri sürükləmə, sürət/qısaltma göstəricisi | Bütün peşəkarlar | 5 | 4 | 1.25 | İndiki redaktor yalnız mətn redaktə edir |
| G-03 | **Keyfiyyət hesabatı UI-də**: hər sətir üçün WER, drift, sürətləndirmə, "yoxlanmalı" bayrağı | Hamı | 4 | 2 | 2.0 | Məlumat artıq hesablanır, yalnız göstərilmir |
| G-04 | **Offline rejim** bir düymə ilə (Whisper/GigaAM + Ollama + Piper/VoxCPM2) | Məxfilik istəyənlər | 4 | 2 | 2.0 | REL-01-in həlli ilə üst-üstə düşür |
| G-05 | **Çox trekli ixrac**: orijinal + dublyaj audio trekləri bir MP4-də, ayrıca WAV stemlər | Video redaktorları | 4 | 2 | 2.0 | Hazırda yalnız bir trekli MP4 |
| G-06 | **Lip-sync mühərriki** (könüllü, `voxa_engines` vasitəsilə) | Kreatorlar | 4 | 4 | 1.0 | MuseTalk: kod MIT, model kartına görə çəkilər kommersiya üçün açıqdır (yoxlanmalıdır), ~4 GB VRAM. LatentSync: kod Apache-2.0, çəkilərin lisenziyası ayrıca ola bilər, ~18 GB VRAM |
| G-07 | **Layihə faylı** (`.voxa` qovluğu: mənbə, tərcümə, səslər, lüğət) | Təkrar işləyənlər | 3 | 3 | 1.0 | Hazırda iş qovluğu hash-ə bağlıdır |
| G-08 | **Toplu iş (batch) UI-də**: qovluq, növbə, prioritet | Kanal sahibləri | 3 | 2 | 1.5 | CLI-də `batch_process` var |
| G-09 | **REST API sənədi + Python kitabxana API-si** | İnteqratorlar | 3 | 3 | 1.0 | FastAPI `/docs` var, amma sabit müqavilə yoxdur |
| G-10 | **Altyazı redaktoru** (sətir bölmə, oxuma sürəti CPS xəbərdarlığı) | Subtitr istifadəçiləri | 3 | 3 | 1.0 | `caption_cues` var, redaktə yoxdur |
| G-11 | **Səs emosiyası və intonasiya** per sətir (redaktorda) | Kreatorlar | 3 | 3 | 1.0 | `--detect-emotion` var, UI-də yoxdur |
| G-12 | **macOS app** | Mac istifadəçiləri | 3 | 4 | 0.75 | Mac olmadığı üçün təxirə salınıb |

## 4.3 İnnovasiya imkanları (fərqləndirici)

### I-01 · "Sinxron zəmanəti" hesabatı
Hər dublyajdan sonra qısa, paylaşıla bilən hesabat: orta və maksimum drift, sürətləndirilən sətirlərin faizi,
round-trip WER, qısaldılan sətirlər. Konsolda nişan kimi göstərilir ("98% sətir ±150 ms daxilində").
Bu, Voxa-nın marketinq iddiasını yoxlanıla bilən faktla əvəz edir.
**Əsas:** `score_speech`, `_log_sync_drift`, `LinePlan.lag_ms` artıq mövcuddur.

### I-02 · "Kommersiya üçün təhlükəsiz" rejimi
Ayarlarda bir açar. Yandırılanda qeyri-kommersiya çəkiləri olan mühərriklər (XTTS CPML, bəzi Piper səsləri,
Demucs çəkisi "unknown") seçimdən çıxır. Hər nəticə üçün lisenziya xülasəsi yaradılır.
Bu, açıq mənbə rəqiblərin heç birində yoxdur (yoxlanmalıdır).
**Əsas:** `PIPER_LICENCE_USE`, `Engine.licence`/`commercial` sahələri.

### I-03 · Türk və Qafqaz dilləri üzrə benchmark
FLEURS üzərində az/tr/kk/uz/ka üçün ictimai benchmark. Whisper, GigaAM, Google və LLM tərcüməsi müqayisə olunur.
Nəticələr README-də və saytda dərc olunur. Bu, Voxa-ya niş bazarda "ən yaxşı nəticə" mövqeyi verir.

### I-04 · Tərcümədə iki keçidli yanaşma: əvvəl məna, sonra vaxt
Hazırda qısaltma yalnız LLM ilə və uyğunlaşdırmadan sonra işləyir. Təklif: hər sətir üçün uzunluq büdcəsi
əvvəlcədən hesablanır (`_line_budgets` var), tərcümə bir dəfə büdcə ilə edilir. Yalnız hədddən çıxan sətirlər
ikinci keçidə düşür. Bu, LLM xərcini azaldır və sinxronu yaxşılaşdırır.

### I-05 · Səs kitabxanasında "səs kartı"
Hər səs üçün dil, lisenziya, mühərrik, nümunə və keyfiyyət balı (round-trip WER) göstərilir. İstifadəçi səsi
dinləmədən də obyektiv seçim edə bilir.

## 4.4 Bilərəkdən tövsiyə edilməyənlər

- **Bulud SaaS versiyası:** bu, məhsulun "lokal, məxfi" mövqeyini zəiflədir, xərc və hüquqi öhdəlik yaradır.
- **Hər yeni TTS modelini əsas paketə qatmaq:** `voxa_engines` modeli saxlanmalıdır, əsas asılılıqlar böyüməməlidir.
- **Defolt olaraq lip-sync:** GPU tələbi yüksəkdir. Yalnız könüllü mühərrik kimi əlavə olunmalıdır.

## Mənbələr

- [Free open-source video dubbing software 2026 (videodubbing.com)](https://videodubbing.com/blog/post/best-open-source-video-dubbing-tools-2026/)
- [pyVideoTrans README](https://raw.githubusercontent.com/jianchang512/pyvideotrans/HEAD/README.md)
- [KrillinAI](https://github.com/krillinai/KrillinAI)
- [ElevenLabs Dubbing vs HeyGen Video Translation (magichour.ai)](https://magichour.ai/blog/elevenlabs-dubbing-vs-heygen-video-translation)
- [AI dubbing pricing 2026 (perso.ai)](https://perso.ai/blog/ai-dubbing-pricing-2026-cost-breakdown-for-every-major-tool)
- [Best AI dubbing tools 2026 (dupple.com)](https://dupple.com/learn/best-ai-dubbing-tools)
- [MuseTalk (GitHub)](https://github.com/TMElyralab/MuseTalk) və [model kartı](https://huggingface.co/tmelyralab/musetalk)
- [LatentSync çəki lisenziyası müzakirəsi (Hugging Face)](https://huggingface.co/chunyu-li/LatentSync/discussions/2)
- [Open-source lip sync licenses 2026 (creativeainews.com)](https://www.creativeainews.com/articles/open-source-lip-sync-licenses-commercial-use-2026/)
