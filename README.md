# Credits & Generations

Мини-сервис учёта кредитов: пополнение баланса, списание за генерацию, возврат при ошибке провайдера.

**Стек:** Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy 2.0 (async, asyncpg), Alembic, pytest.

## Запуск

Нужен только Docker.

```bash
docker compose up --build app      # API на http://localhost:8000, Swagger: /docs
```

Миграции применяются автоматически при старте контейнера.

## Тесты

```bash
docker compose --profile test run --build --rm tests
```

Тесты работают с **настоящим PostgreSQL** (отдельная БД `credits_test` в том же контейнере), а не с SQLite: проверки на гонки имеют смысл только с реальными блокировками строк.

Запуск без Docker для приложения (Postgres всё равно нужен):

```bash
docker compose up -d db
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

Есть и короткие команды: `make up`, `make test`, `make down`.

## API

| Метод | Путь | Тело / параметры | Ответы |
|---|---|---|---|
| POST | `/topup` | `{"user_id", "payment_id", "amount"}` | 200, 409, 422 |
| POST | `/generations` | `{"user_id"}` | 201, 402, 422 |
| POST | `/generations/{id}/complete` | `{"ok": true\|false}` | 200, 404, 409, 422 |
| GET | `/balance` | `?user_id=...&limit=100&offset=0` | 200 |

```bash
curl -X POST localhost:8000/topup -H 'Content-Type: application/json' \
  -d '{"user_id": "alice", "payment_id": "pay-1", "amount": 30}'
# {"user_id":"alice","payment_id":"pay-1","balance":30,"applied":true}

curl -X POST localhost:8000/generations -H 'Content-Type: application/json' \
  -d '{"user_id": "alice"}'
# {"id":"<uuid>","user_id":"alice","status":"pending","cost":10,...}

curl -X POST localhost:8000/generations/<uuid>/complete -H 'Content-Type: application/json' \
  -d '{"ok": false}'
# {"id":"<uuid>","status":"failed",...}  — 10 кредитов вернулись

curl 'localhost:8000/balance?user_id=alice'
# {"user_id":"alice","balance":30,"operations":[{"kind":"refund","amount":10,...}, ...]}
```

### Поведение

- **`/topup`**: `amount` — целое число от 1 до 10⁹, иначе 422 (строки и дроби тоже 422). Повтор с тем же `payment_id` и теми же данными возвращает 200 с `applied: false` и не зачисляет кредиты второй раз. Тот же `payment_id` с другим `user_id` или `amount` возвращает 409.
- **`/generations`**: списывает 10 кредитов (`GENERATION_COST`) и создаёт задачу `pending`. Если кредитов не хватает, отвечает 402, и ничего не меняется.
- **`/generations/{id}/complete`**:

  | Текущий статус | `ok: true` | `ok: false` |
  |---|---|---|
  | `pending` | → `done`, 200 | → `failed` + возврат, 200 |
  | `done` | 200, без изменений | 409 |
  | `failed` | 409 | 200, без изменений и без повторного возврата |
  | нет задачи | 404 | 404 |

- **`/balance`**: текущий баланс и журнал операций (`topup`, `charge`, `refund`), новые сверху.

## Устройство

```
app/
  main.py      — FastAPI-приложение
  api.py       — HTTP-слой: валидация, маппинг ошибок в коды ответов
  services.py  — бизнес-логика, каждая операция в одной транзакции
  models.py    — таблицы users, generations, operations
  schemas.py   — Pydantic-схемы запросов и ответов
migrations/    — Alembic
tests/         — pytest против PostgreSQL, включая тесты на гонки
```

Данные хранятся в двух местах: колонка `users.balance` (текущий баланс) и журнал `operations` (каждое движение кредитов с суммой со знаком). Они обновляются в одной транзакции, поэтому баланс всегда равен сумме журнала. Защиту на уровне БД дают ограничения:

- `CHECK (balance >= 0)` — баланс не может стать отрицательным;
- `UNIQUE (payment_id)` — один платёж зачисляется один раз;
- `UNIQUE (generation_id, kind)` — на генерацию максимум одно списание и один возврат.

## Письменная часть

**Одновременные списания.** Если код делает «прочитать баланс → проверить → записать», два параллельных запроса прочитают одно значение, оба пройдут проверку, и баланс уйдёт в минус или одно списание потеряется (lost update). Поэтому проверка и списание — один атомарный запрос `UPDATE users SET balance = balance - 10 WHERE id = :id AND balance >= 10`: второй запрос ждёт блокировку строки, затем PostgreSQL заново проверяет `WHERE` на свежих данных, и при нехватке кредитов возвращается 402. Страховка на уровне БД — `CHECK (balance >= 0)`. В `complete` строка задачи блокируется через `SELECT ... FOR UPDATE`, а повторный возврат запрещён уникальным индексом `(generation_id, kind)`. Дубли `payment_id` отсекает `INSERT ... ON CONFLICT DO NOTHING`. Тест `test_parallel_charges_never_overdraw` (20 параллельных списаний при балансе на 5 → ровно 5 успешных) запускается против настоящего PostgreSQL. На наивной реализации он падает.

**Допущения.**
- `user_id` — строка до 64 символов: в теле POST, в query для GET. Аутентификации нет, `complete` вызывает доверенный провайдер.
- Пользователь создаётся при первом пополнении. Неизвестный пользователь имеет баланс 0 (`/balance` → 0, `/generations` → 402).
- Повтор `payment_id` с теми же данными → 200 и `applied: false`, с другими `user_id`/`amount` → 409.
- Возвращается стоимость, зафиксированная в задаче при списании. Зависшие `pending` по таймауту не обрабатываются.
