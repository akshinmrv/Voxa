# 5. Tövsiyə olunan texniki və UX təkmilləşdirmələri

Hər tövsiyə bir və ya bir neçə tapıntıya bağlıdır. "Necə" hissəsi dizayn istiqamətidir, tam spesifikasiya deyil.
Spesifikasiya [07-implementation-plan.md](07-implementation-plan.md)-dədir.

## 5.1 AI və emal keyfiyyəti

### R-AI-1 · Defoltların vahid mənbəyi (AI-01, UX-02)
- `voxa.py`-da `DEFAULTS` cədvəli: `whisper_model` (cihaza görə), `translator`, `tts`.
- `/api/options` bu dəyərləri qaytarır, `web/lib/job-config.ts` sabit `"base"` əvəzinə onları oxuyur.
- Ayarlar → Tərcümə və səs bölməsinə "Whisper modeli" sətri əlavə olunur.
- Mənbə dili GigaAM-ın dillərindəndirsə və GigaAM qurulubsa, Studio bunu ipucu kimi təklif edir.

### R-AI-2 · Pulsuz yolu gücləndirmək (AI-02, AI-03)
- `translate_with_retry`: `source=args.source_lang or detected_language`, eksponensial backoff (1, 2, 4 s + jitter),
  rate limit aşkar olunanda qalan sətirləri bir dəfəyə fallback-ə ötürmək.
- Google-a sətirlər bloklarla göndərilir: 20–30 sətir unikal ayırıcı ilə birləşdirilir, cavab sonra bölünür.
  Ayırıcı itsə, həmin blok sətir-sətir göndərilir.
- `_line_shortener` Ollama-nı da qəbul edir. Bu, yerli model ilə tam pulsuz qısaltma deməkdir.

### R-AI-3 · Terminologiya lüğəti (AI-04)
- Format: CSV (`source,target,note`), CLI `--glossary`, konsolda layihə/ayar səviyyəsində redaktə.
- LLM: lüğət sistem promptuna "məcburi" siyahı kimi əlavə olunur. Tərcümədən sonra yoxlanır,
  pozulan sətirlər bir dəfə təkrar göndərilir.
- Google: terminlər `⟦0⟧` kimi placeholder-lərlə əvəzlənir, tərcümədən sonra geri qaytarılır.
- Yoxlama nəticəsi keyfiyyət hesabatına düşür (R-UX-2).

### R-AI-4 · Rəsmi olmayan xidmətlərə qarşı dayanıqlılıq (REL-01)
- `voxa doctor --online` artıq var. Konsolda iş başlamazdan əvvəl qısa yoxlama aparılır: Google/Edge cavab vermirsə,
  "Bu xidmət hazırda əlçatan deyil" mesajı və alternativ düymələri göstərilir.
- "Offline rejim" ön ayarı (G-04).
- README və UI-də pulsuz yolun rəsmi olmadığı açıq yazılır.

## 5.2 Arxitektura

### R-ARX-1 · Struktur hadisə protokolu (ARX-02)
- `--log-format json` genişlənir: `stage`, `progress`, `warning`, `error{code,message,hint}`, `result{video,srt}`.
- Server yalnız JSON sətirləri təhlil edir, insan üçün loq ayrıca sahədə saxlanılır.
- Protokol `docs/EVENTS.md`-də sənədləşdirilir. Uyğunluq testi CLI çıxışını sxemlə yoxlayır.
- Nəticə faylları glob ilə axtarılmır (`_run_steps`-dəki şərhə bax), `result` hadisəsindən oxunur.

### R-ARX-2 · `voxa.py`-ın mərhələli bölünməsi (ARX-01, ARX-03)
Sıra, riskin artmasına görə:
1. `voxa/doctor.py`, `voxa/update.py`: asılılığı azdır.
2. `voxa/timing.py`: `_plan_line`, `LinePlan` və sabitlər "pure"-dur.
3. `voxa/translate/`: Google, Ollama, LLM provayderləri.
4. `voxa/tts/`: hər mühərrik ayrıca modulda, ümumi `TTSEngine` protokolu ilə.
5. `voxa/pipeline.py`: `process_video` mərhələ funksiyalarına bölünür, `RunContext` qlobalları əvəz edir.

Hər addımda `voxa.py` köhnə adları yenidən ixrac edir və testlər dəyişmədən keçməlidir.
Ağır importlar (torch, whisper) lazım olan yerə köçürülür, beləliklə `voxa --help` sürətlənir.

### R-ARX-3 · Engine pool (PERF-02)
Uzunömürlü worker prosesi Whisper və TTS modellerini yaddaşda saxlayır və bir neçə tələbə cavab verir.
Boş qalma TTL-i, yaddaş limiti və cihaz kilidi olur. Server işləri pool-a yönəldir. CLI isə köhnə qaydada,
tək proses kimi işləyə bilir.

## 5.3 Performans

### R-PERF-1 · Thread büdcəsi (PERF-01)
`threads = max(1, os.cpu_count() // aktiv_iş_sayı)`. `torch.set_num_threads` çağırılır, `OMP_NUM_THREADS` isə
yalnız qoyulmayıbsa alt proseslərə ötürülür. Doctor büdcəni göstərir.

### R-PERF-2 · Ölçmə infrastrukturu
Hər mərhələnin müddəti, pik RAM və VRAM JSON hesabata yazılır (`<video>_work/metrics.json`).
Xarici auditin Phase 0 benchmark-ı bunun üzərində qurulur.

## 5.4 Təhlükəsizlik və etibarlılıq

| Tövsiyə | Tapıntı | Qısa həll |
|---|---|---|
| R-SEC-1 | SEC-01 | CORS konsol origin-i ilə məhdudlaşır; tokensiz rejimdə dəyişiklik sorğuları üçün sessiya CSRF tokeni |
| R-SEC-2 | SEC-02 | Sirr bayraqlarında xəbərdarlıq; `--*-file` variantı |
| R-SEC-3 | SEC-03 | `Literal` və siyahı yoxlaması; `voiceSample` yalnız kitabxana ID-si |
| R-SEC-4 | SEC-04 | `pip-audit`, `npm audit`; reliz constraints faylı |
| R-SEC-5 | SEC-05 | Docker-də root olmayan istifadəçi və `HEALTHCHECK` |
| R-OPS-1 | OPS-01 | Kopya yerinə köçürmə; upload limiti; boş yer yoxlaması; "Yaddaş" ayarları; `voxa clean` |
| R-OPS-2 | ARX-05 | Yaddaşdakı hadisələr üçün `deque(maxlen)` |

## 5.5 UI/UX

### R-UX-1 · Zaman xətti redaktoru (G-02)
Mövcud `lines-view.tsx` üzərində qurulur:
- Hər sətir üçün orijinal və dublyaj intervalı yan-yana göstərilir. Sürətləndirmə rənglə işarələnir
  (≤1.10 yaşıl, ≤1.25 sarı, gecikmə qırmızı).
- Sətri sürükləmək və ya kənarlarını dartmaq olur. Yalnız həmin sətir yenidən səsləndirilir
  (`synthesized_lines.json` mexanizmi artıq var).
- "Qısalt" düyməsi LLM və ya Ollama ilə sətrin qısa variantını təklif edir.

### R-UX-2 · Keyfiyyət paneli (G-03, I-01)
İş bitəndə sinxron və WER xülasəsi, problemli sətirlərin siyahısı və hər birinə keçid göstərilir.

### R-UX-3 · Yaddaş və təmizlik (OPS-01)
Ayarlar → Sistem bölməsinə: Voxa-nın tutduğu yer, köhnə işlər, "30 gündən köhnəni sil" seçimi.

### R-UX-4 · Əlçatanlıq
- axe yoxlaması artıq var (`tests/test_e2e.py:266`, iki temada, WCAG 2.2 AA) və saxlanmalıdır. Yeni səhifələr
  (zaman xətti redaktoru və s.) onun siyahısına əlavə olunmalıdır.
- Klaviatura ilə tam axın yoxlanır: fayl seçmək, dil seçmək, başlatmaq, redaktə etmək.
- Proqres hadisələri ekran oxuyucusu üçün `aria-live` ilə elan olunur.

### R-UX-5 · CLI ergonomikası (UX-01, UX-02)
Defisli bayraqlar əsas formaya çevrilir, alt xətli formalar alias kimi qalır. `--target_lang` məcburi olur.

## 5.6 Developer təcrübəsi və sənədlər

- `requirements.txt` paket adını düzəltmək; CI-da sənəd linter-i (`voxa[` axtarışı, mövcud olmayan fayllara linklər).
- `docs/ARCHITECTURE.md`-ə mühərrik növləri və worker protokolu.
- `CONTRIBUTING`-də "ilk töhfə" yolu: hansı modul harada, testi necə işlətmək.
- Vitest ilə `web/lib/` üçün unit testlər.
