# Voxa auditi — 2026-12-17

Bu qovluq Voxa-nın tam texniki və məhsul auditidir. Yoxlanan versiya **2.2.0**, commit `9612527` (main).
Audit zamanı kodda heç nə dəyişdirilməyib.

| # | Sənəd | Nə var |
|---|---|---|
| 1 | [01-executive-summary.md](01-executive-summary.md) | Qısa nəticə, ümumi qiymət, ilk 5 addım |
| 2 | [02-strengths-weaknesses-debt.md](02-strengths-weaknesses-debt.md) | Saxlanmalı güclü tərəflər, zəifliklər, texniki borc |
| 3 | [03-findings.md](03-findings.md) | Bütün tapıntılar: dəlil, təsir, həll, ciddilik |
| 4 | [04-feature-gaps-and-opportunities.md](04-feature-gaps-and-opportunities.md) | Rəqiblərlə müqayisə, çatışmayan funksiyalar, fərqlənmə imkanları |
| 5 | [05-recommended-improvements.md](05-recommended-improvements.md) | Texniki və UX təklifləri, necə ediləcəyi ilə |
| 6 | [06-roadmap.md](06-roadmap.md) | Prioritetli yol xəritəsi (Kritik → Aşağı) |
| 7 | [07-implementation-plan.md](07-implementation-plan.md) | İş paketləri, asılılıqlar, qəbul meyarları |

## Necə aparıldı

- **Kod oxundu, sənəd yox.** Hər tapıntı fayl yolu və sətir nömrəsi ilə göstərilib (`voxa.py:2316` kimi).
  Sənədlərdə yazılanla kodda olan fərqlənəndə kod əsas götürülüb.
- **Ölçülər:** `voxa.py` 6 919 sətir / 348 KB, 229 üst səviyyəli funksiya; `voxa_server.py` 2 474 sətir;
  `voxa_studio.py` 901 sətir; konsol (`web/`) ~13 900 sətir TS/TSX; 40 test faylında 674 `def test_` funksiyası.
- **Canlı yoxlamalar:** sayt üzərində bir HTTP sorğu (`/demo/original.mp4`), demo videodan bir kadr çıxarılması,
  repo daxilində `grep`/`git` axtarışları.
- **Əvvəlki ölçmələr:** GigaAM/Whisper müqayisəsi (FLEURS az, 150 cümlə, CPU) bu layihədə 2026-12-də aparılıb,
  rəqəmlər oradan götürülüb.
- **Rəqib məlumatları** ikinci dərəcəli mənbələrdəndir (vendor bloqları, icmallar). Qiymət və dil sayları
  bir-birinə zidd ola bilər, sənəddə bu qeyd olunub.

## Nə edilmədi

- Pentest və ya fuzzing aparılmayıb. Təhlükəsizlik tapıntıları kod oxunuşuna əsaslanır.
- GPU-da yeni performans ölçməsi aparılmayıb. Performans hissəsində kodda nəyin olmadığı (məsələn, thread limiti)
  təsdiqlənib, sürət rəqəmləri isə ayrıca performans auditindən (`Voxa-audit-2026-12-08.md`, istifadəçidə) götürülüb
  və orada olduğu kimi "xarici mənbə" kimi işarələnib.
- Test dəsti bu audit üçün yenidən işlədilmədi. Son yaşıl CI: run 48986491644 (`9612527`, 13/13).

## İşarələr

**Ciddilik:** 🔴 Kritik · 🟠 Yüksək · 🟡 Orta · ⚪ Aşağı

**Status:**
- **Təsdiqlənib** — kodda və ya canlı yoxlamada görülüb.
- **Potensial** — kod buna imkan verir, amma real ziyan müşahidə olunmayıb.
- **Xarici mənbə** — başqa auditdən və ya mənbədən götürülüb, burada yenidən ölçülməyib.

**Səy:** S (≤1 gün) · M (2–5 gün) · L (1–3 həftə) · XL (>3 həftə)
