# 6. Prioritetli yol xəritəsi

Prioritet dörd ölçüyə görə qoyulub: **təsir** (neçə istifadəçiyə, nə qədər), **təcililik** (risk gözləyəndə böyüyürmü),
**səy** və **asılılıq**. Tarixlər təxminidir və tək developer sürətinə görə hesablanıb.

## 🔴 Kritik: dərhal (1-ci həftə)

| İş | Tapıntı | Səy | Niyə indi |
|---|---|---|---|
| WP-01 Üçüncü tərəfin demo videosunu çıxarmaq, öz demo ilə əvəz etmək, BENCHMARK-ı yeniləmək | LEG-01 | S + M | Fayl saytda açıq idi; hər gün risk davam edirdi |

**Vəziyyət (2026-12-17):** silmə, tarixçənin təmizlənməsi, öz demo videosu (`scripts/make_demo.py`) və yeni benchmark edildi.

**Bizim nəzarətimizdən kənar qalıq risklər:**
- GitHub köhnə commit-ləri SHA ilə hələ göstərə bilər (keş, bağlanmış PR-ların `refs/pull/*` ref-ləri).
  Tam silmək üçün GitHub Support-a "sensitive data removal" müraciəti lazımdır.
- 4 fork köhnə tarixçəni saxlayır.
- Vercel-in köhnə deployment URL-ləri faylı hələ də paylaya bilər. Onları Vercel panelindən silmək lazımdır.

## 🟠 Yüksək: 2.3.0 relizi (2–4 həftə)

Məqsəd: defolt yol "ilk dəfədən yaxşı nəticə" versin.

| İş | Tapıntı | Səy | Asılılıq |
|---|---|---|---|
| WP-02 ✅ Defoltların vahid mənbəyi (`turbo` hər yerdə — ölçmə cihaza görə seçimi lazımsız etdi), ayarlarda Whisper modeli, dilə görə yoxlama modeli | AI-01, AI-06, UX-02 | S–M | — |
| WP-03 ✅ Google: mənbə dil, backoff, blok tərcümə; Ollama ilə qısaltma (canlı yoxlama qismən) | AI-02, AI-03 | M | — |
| WP-04 ✅ Disk: köçürmə, upload limiti, boş yer yoxlaması, `voxa clean`, Yaddaş kartı | OPS-01 | M | — |
| WP-05 ✅ Sənəd düzəlişləri: `requirements.txt` (+ `voxa.py`-da 4 quraşdırma mesajı), ARCHITECTURE, CI-da sənəd yoxlaması | DX-01, DOC-01 | S | — |
| WP-06 ✅ Thread büdcəsi + mərhələ metrikaları (`metrics.json`) | PERF-01, R-PERF-2 | S–M | Xarici auditin Phase 0/1-i ilə birləşdirilə bilər |
| WP-07 ✅ Pulsuz xidmətlər üçün sağlamlıq yoxlaması və "Offline rejim" ön ayarı | REL-01, G-04 | M | WP-03 |

## 🟡 Orta: 2.4.0–2.5.0 (1–3 ay)

Məqsəd: peşəkar istifadəçi üçün etibar və nəzarət.

| İş | Tapıntı | Səy | Asılılıq |
|---|---|---|---|
| WP-08 Terminologiya lüğəti (CLI + konsol) | AI-04, G-01 | M | WP-03 (Google placeholder) |
| WP-09 Struktur hadisə protokolu (`--log-format json` serverdə) | ARX-02 | M | — |
| WP-10 Keyfiyyət paneli və sinxron hesabatı | G-03, I-01 | M | WP-09 |
| WP-11 Təhlükəsizlik paketi: CORS/CSRF, konfiqurasiya yoxlaması, sirr bayraqları, Docker istifadəçisi | SEC-01, 02, 03, 05 | M | — |
| WP-12 Asılılıq gigiyenası: `pip-audit`, `npm audit`, reliz constraints | SEC-04 | M | — |
| WP-13 Konsol testləri: Vitest (axe artıq var) | QA-01 | M | — |
| WP-14 Çox trekli ixrac (orijinal + dublyaj, stemlər) | G-05 | S–M | — |
| WP-15 Defolt LLM modellərinin yenilənməsi + doctor model yoxlaması | AI-05 | S | — |
| WP-16 Yaddaşdakı hadisə limiti, geniş `except`-lərin loqlanması | ARX-04, ARX-05 | S–M | — |

## ⚪ Aşağı və strateji: 3–6 ay

| İş | Tapıntı | Səy | Asılılıq |
|---|---|---|---|
| WP-17 `voxa.py`-ın paketə bölünməsi (5 mərhələ) | ARX-01, ARX-03 | XL | WP-09 bitmiş olmalıdır |
| WP-18 Engine pool (uzunömürlü modellər) | PERF-02 | L | WP-17 mərhələ 4, WP-06 |
| WP-19 Zaman xətti redaktoru | G-02, R-UX-1 | L | WP-10 |
| WP-20 Lip-sync mühərriki (könüllü, MuseTalk namizəddir, lisenziya yoxlanmalıdır) | G-06 | L | `voxa_engines`, GPU testi |
| WP-21 "Kommersiya üçün təhlükəsiz" rejimi və lisenziya hesabatı | I-02 | M | — |
| WP-22 Türk və Qafqaz dilləri benchmark-ı, saytda dərc | I-03 | M | WP-01 (öz demo/dataset) |
| WP-23 CLI bayraqlarının adlandırılması (alias ilə) | UX-01 | S | — |
| WP-24 Layihə faylı, batch UI, REST API sənədi | G-07, G-08, G-09 | L | WP-09 |

## Vizual xülasə

```
Həftə:   1    2    3    4    5    6    7    8    9   10   11   12  ...  24
Kritik  [01]
Yüksək       [02][03---][04---][05][06--][07---]          → 2.3.0
Orta                         [08----][09----][10---][11---][12-][13-] → 2.4/2.5
                                                [14][15][16]
Strateji                                          [17 ----------------------]
                                                              [18 ---------]
                                                         [19 ---------]
                                                                   [20 ----]
```

## Uğur göstəriciləri

| Göstərici | İndi | 2.3.0-dan sonra hədəf | Necə ölçülür |
|---|---|---|---|
| Konsol defoltu ilə az mənbə WER (FLEURS 150) | 76.4% (`base`) | ≤22% (Whisper) / ≤7% (GigaAM) | `scripts/benchmark.py` |
| Sürəti 1.10×-dən çox artırılan sətirlərin payı (defolt yol) | ölçülməyib | ölçülür, sonra 30% azaldılır | `metrics.json` |
| Yüklənmiş video başına disk | 2× video + iş faylları | 1× video + iş faylları | test |
| Rəsmi olmayan xidmət sınanda istifadəçinin alternativə keçməsi | əl ilə | 1 klik | e2e test |
| Konsolda axe pozuntuları | 0 (CI artıq yoxlayır) | 0, yeni səhifələr də daxil | `tests/test_e2e.py` |
