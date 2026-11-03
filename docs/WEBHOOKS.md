# Webhook событий звонков

Портал: Система → События → «Webhook звонков». Станция отправляет POST с JSON на заданный адрес
в начале звонка (`call.started`), при ответе (`call.answered`) и в конце (`call.ended`).

Заголовки: `Content-Type: application/json`, `X-Nodus-Event` — имя события, `X-Nodus-Signature` —
`sha256=<HMAC-SHA256 тела по секрету>` (если секрет задан). Получатель отвечает кодом 2xx; при
сбое станция повторяет отправку до 5 раз в течение часа.

Тело:

```json
{
  "event": "call.ended",
  "at": "2026-10-09T17:30:00+00:00",
  "station": "Салаватстекло",
  "call": {
    "id": 1234, "uniqueid": "1760000000.12", "direction": "inbound",
    "caller": "79000000000", "caller_name": null, "callee": "1001",
    "started_at": "...", "answered_at": "...", "answered_by": "1001",
    "disposition": "answered", "duration": 65, "billsec": 60, "trunk_id": 1
  }
}
```

`direction`: internal, inbound, outbound. `disposition`: in_progress, answered, no_answer, busy,
failed, rejected. Событие `call.answered` приходит от телефона, который принял вызов (прямой набор
добавочного, группа вызова); ответы внутри очереди в него не входят — для очередей есть отчёты.

Проверка подписи (Python):

```python
import hashlib, hmac
ok = hmac.compare_digest(
    "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(),
    request.headers["X-Nodus-Signature"])
```
