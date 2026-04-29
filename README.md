# HBYS Insurance Revenue Guard

Özel sigorta faturalarında gelir kaçağı ve red riskini fatura kesilmeden önce yakalamaya odaklanan FastAPI MVP.

## Amaç

Bu MVP, HBYS verisi üzerinde read-only çalışacak bir kontrol katmanı fikrini simüle eder:

- Yapılan işlem faturaya yansıdı mı?
- Sigorta kapsamı uygun mu?
- Poliçe/kurum limiti aşıldı mı?
- Gerekli dokümanlar var mı?
- Riskli kalemler fatura öncesi görünür mü?

## Hızlı Başlangıç

```bash
rmdir /s /q .venv
py -3.11 -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
py -m uvicorn app.main:app --reload
```

Swagger:

```text
http://127.0.0.1:8000/docs
```

## Test

`data/sample_case.json` içeriğini Swagger üzerinden `POST /validate/insurance` endpointine gönder.

## Endpointler

| Method | Endpoint | Açıklama |
|---|---|---|
| GET | `/health` | Servis sağlık kontrolü |
| POST | `/validate/insurance` | Sigorta fatura risk kontrolü |
| GET | `/reconciliation/daily` | Günlük özet |
| GET | `/flags` | Son risk flagleri |

## MVP Kuralları

1. Yapılmış işlem faturada yoksa gelir kaçağı riski üretir.
2. Sigorta kapsamında olmayan işlem varsa red riski üretir.
3. İşlem tutarı kurum/sigorta limitini aşarsa uyarı üretir.
4. Gerekli doküman eksikse kritik uyarı üretir.
5. Toplam fatura poliçe limitini aşarsa uyarı üretir.

## Geliştirme Yol Haritası

- Sigorta kurallarını DB/admin panelden yönetilebilir yapmak
- HBYS exports/import mapping ekranı eklemek
- Özel sigorta şirketi bazlı red trend analizi
- Excel rapor çıktısı
- Basit dashboard UI
