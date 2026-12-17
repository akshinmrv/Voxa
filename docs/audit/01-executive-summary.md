# 1. Qısa icmal və ümumi qiymət

## Bir abzasda

Voxa güclü mühəndislik bazası olan, yetkin açıq mənbə dublyaj alətidir. Konveyer mərhələlərə bölünüb və hər mərhələdən
sonra nəticə saxlanılır, vaxtlama məntiqi təmiz funksiyalarla yazılıb və testlərlə qorunur. Mühərriklər ayrı
mühitlərdə işləyir, reliz prosesi isə nümunəvi səviyyədədir: hər relizdə PyPI, GHCR, Windows installer və
CI-da 10 addımlı yoxlama var. Ən böyük risklər kodun içində yox, **defoltlarda və məhsulun kənarlarındadır**.
Saytda başqasının videosu açıq paylanırdı (audit gedişində silindi). Konsol CLI-dən xeyli zəif Whisper modeli ilə işləyir. Pulsuz defolt
yol rəsmi olmayan iki xidmətə bağlıdır və bu xidmətlər uzun sətirləri qısalda bilmir. Disk heç vaxt təmizlənmir.
Bunların əksəriyyəti 1–2 həftəlik işlə düzələr. Uzunmüddətli borc `voxa.py` monolitidir. Server ilə CLI arasındakı
əlaqə də mətn loqunun oxunmasına əsaslanır.

## Qiymətləndirmə (10 ballıq şkala)

| Sahə | Bal | Əsas səbəb |
|---|---|---|
| Arxitektura | 6.5 | Mərhələ/keş dizaynı əladır; monolit fayl və loq-regex əlaqəsi borcdur |
| Əsas funksionallıq | 7.5 | Review, preview, diarize, separation, altyazı, səs kitabxanası var |
| AI keyfiyyəti (defolt yol) | 5.5 | Konsolda Whisper `base`; Google yolunda qısaltma və kontekst yoxdur |
| AI keyfiyyəti (ən yaxşı konfiqurasiya) | 8 | LLM batch + kontekst, qısaltma, round-trip WER, GigaAM |
| UI/UX | 7.5 | 3 dil, Studio pəncərəsi, kontrast yoxlaması; zaman xətti redaktoru yoxdur |
| Performans | 6 | Thread büdcəsi yoxdur, hər iş modeli yenidən yükləyir |
| Təhlükəsizlik | 7 | Token, DNS rebinding qoruması, sirlər `.env`-də; CORS geniş, upload limiti yoxdur |
| Developer təcrübəsi | 8 | Installer, doctor, Docker, ətraflı sənədlər; bir neçə köhnəlmiş sənəd |
| Hüquqi və lisenziya | 5 | NOTICE nümunəvidir, amma demo video ciddi riskdir |
| **Ümumi** | **6.8** | İstehsala yaxın; kritik bir problem və bir neçə yüksək prioritetli defolt problemi var |

Bal subyektiv qiymətdir. Onun əsası [03-findings.md](03-findings.md)-dəki dəlillərdir.

## Rəqiblərə görə yer

- **Kommersiya (ElevenLabs, HeyGen, Rask):** Voxa dodaq sinxronunda (lip-sync) və hazır səs keyfiyyətində geri qalır.
  Məxfilik, lokal işləmə, qiymət və şəffaflıqda isə öndədir.
- **Açıq mənbə (pyVideoTrans, VideoLingo, KrillinAI, Linly-Dubbing):** Voxa üç sahədə fərqlənir: ölçülə bilən sinxron
  (round-trip WER, drift hesabatı), lisenziya şəffaflığı (hər səsin kommersiya statusu) və desktop installer.
  Funksiya sayında (lip-sync, subtitr redaktoru, provayder sayı) bəzilərindən geri qalır.

Ətraflı müqayisə: [04-feature-gaps-and-opportunities.md](04-feature-gaps-and-opportunities.md).

## Dərhal edilməli 5 iş

| # | İş | Tapıntı | Səy |
|---|---|---|---|
| 1 | Başqasının demo videosunu sayt və repodan çıxarmaq (✅ 2026-12-17, tarixçə də təmizləndi), öz demo ilə əvəz etmək | LEG-01 | S + M |
| 2 | Konsolun Whisper defoltunu cihaza görə `turbo`/`small` etmək, ayarlara əlavə etmək | AI-01 | S–M |
| 3 | Yüklənən faylı kopyalamaq əvəzinə köçürmək; yaddaş təmizləmə əlavə etmək | OPS-01 | M |
| 4 | `requirements.txt`-də paket adını `voxa-dub` etmək | DX-01 | S |
| 5 | Google yolunda backoff və mənbə dil; Ollama ilə qısaltma | AI-02, AI-03 | M |

## Xarici performans auditi ilə əlaqə

Ayrıca performans auditi (`Voxa-audit-2026-12-08.md`, Phase 0–6, təsdiqiniz gözlənilir) bu sənədlə ziddiyyət təşkil etmir.
Onun F-01 (thread), F-02/F-03 (engine pool), F-05 (glossary) tapıntıları burada PERF-01, PERF-02 və AI-04 kimi
təsdiqlənib. Yol xəritəsi onun fazalarını dəyişmir, onları ümumi prioritet sırasına yerləşdirir.
