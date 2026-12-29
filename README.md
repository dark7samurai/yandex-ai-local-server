# Yandex AI Studio - Local Server

Локальный веб-пульт для генерации YandexART (`aliceai-image-art-3.0`) без cmd и без CORS:
мини-сервер на `localhost:8765` + страница-интерфейс. Ключ не попадает ни в код, ни в репозиторий.

## Запуск

1. Положи рядом с `server.py` ключ одним из способов:
   - `.env`: `YC_API_KEY=...` и `YC_FOLDER_ID=...`
   - или файлы `yandex_api_key.txt` и `folder_id.txt` (одна строка, как в yandex-ai-studio-webui)
2. Запусти `run.bat` (или `python server.py`).
3. Открой **http://localhost:8765** — пульт готов: промпт, аспект, прогоны, кнопка.

## Как это работает

- `GET /status` — пульт показывает, видит ли сервер ключ/folder.
- `POST /generate {prompt, size}` — один прогон: запрос к Images API, сохранение
  `art_output/art_YYYYMMDD_HHMMSS.jpg` + копия промпта `.txt`, ответ с base64 для предпросмотра.
- Прогоны считает страница (по запросу на прогон) — прогресс виден по каждому арту.
- Python 3.8+, только стандартная библиотека (requests не нужен).

## Безопасность

- Ключ читается сервером локально; в git не попадает (`.env`, `*_api_key.txt`, `folder_id.txt` — в .gitignore).
- Сервер слушает только 127.0.0.1 — извне недоступен.
- Прямой fetch к API из браузера невозможен: у `ai.api.cloud.yandex.net` нет CORS — поэтому и нужен локальный сервер.
