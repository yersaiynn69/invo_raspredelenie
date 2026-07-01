# InvoTaxi Router

Локальное приложение для маршрутизации социального такси InvoTaxi (Атырау).

## Установка

```bash
cd invotaxi-router
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Запуск

```bash
source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Откройте http://localhost:8000 в браузере.

## Тесты

```bash
python -m pytest tests/ -v
```

## Валидация (синтетические данные 731/71)

```bash
python scripts/validate.py
```

## Структура

- `core/` — геомодель, маршрутизация, 2-opt
- `dataio/` — парсеры Excel, санити-чек, отчёт
- `app/` — FastAPI + веб-UI
- `config.py` — настраиваемые параметры
# invo_raspredelenie
