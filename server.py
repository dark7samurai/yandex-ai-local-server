#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
server.py — локальный мини-сервер для yandex-ai-local-server.
Генерация изображений Yandex из браузерного пульта, без cmd и без CORS:
сервер слушает localhost:8765, страница index.html шлёт ему запросы.

Запуск:  run.bat   (или: python server.py)

Ключ (по порядку поиска):
  1) .env (рядом со скриптом):  YC_API_KEY=...  YC_FOLDER_ID=...
  2) переменные окружения:      YC_API_KEY / YC_FOLDER_ID
  3) файлы: yandex_api_key.txt / folder_id.txt (рядом со скриптом)

Модель: пульт может передать имя модели (после art://<folder>/) или полный URI
art://<folder>/<name>. Дефолт — актуальная aliceai-image-art-3.0.
Любая другая модель проверяется живым запросом: если API её не знает —
текст ошибки вернётся на пульт без правок кода.

Папка вывода: пульт может передать относительный путь (создаётся при
необходимости). Абсолютные пути и ".." запрещены. Дефолт — art_output.
"""

import base64
import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).parent
DEFAULT_OUT = "art_output"
URL = "https://ai.api.cloud.yandex.net/v1/images/generations"
MODEL_DEFAULT = "aliceai-image-art-3.0"
PROMPT_LIMIT = 500  # лимит промпта Yandex AI Studio Images API
PORT = 8765
TIMEOUT = 120


def _strip(v):
    return v.strip().lstrip("\ufeff").strip()


def load_env_file():
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), _strip(v))
        except Exception as e:
            print("Не удалось прочитать .env:", e)


def load_key():
    for name in ("YC_API_KEY", "YANDEX_API_KEY"):
        val = os.environ.get(name)
        if val:
            return _strip(val), name
    f = BASE_DIR / "yandex_api_key.txt"
    if f.exists():
        return _strip(f.read_bytes().decode("utf-8", errors="ignore")), "yandex_api_key.txt"
    return None, None


def load_folder():
    val = os.environ.get("YC_FOLDER_ID")
    if val:
        return _strip(val), "env"
    f = BASE_DIR / "folder_id.txt"
    if f.exists():
        return _strip(f.read_bytes().decode("utf-8", errors="ignore")), "folder_id.txt"
    return None, None


def build_model_uri(raw, folder_id):
    """Имя модели или полный URI -> URI вида art://<folder>/<name>."""
    raw = (raw or "").strip()
    if not raw:
        raw = MODEL_DEFAULT
    if raw.startswith("art://"):
        return raw
    if raw.startswith(("http://", "https://", "gpt://")) or ".." in raw or "\\" in raw:
        raise RuntimeError(f"Недопустимый идентификатор модели: {raw}")
    return f"art://{folder_id}/{raw}"


def safe_outdir(raw):
    raw = (raw or DEFAULT_OUT).strip().strip("\\/").strip()
    if not raw:
        raw = DEFAULT_OUT
    if raw.startswith(("/", "~")) or (len(raw) > 1 and raw[1] == ":") or ".." in raw:
        raise RuntimeError(f"Недопустимый путь вывода: {raw}")
    return BASE_DIR / raw


def generate_once(prompt, size, model_uri, api_key):
    payload = {
        "model": model_uri,
        "prompt": prompt,
        "size": size,
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Api-Key {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("message") or str(e)
        except Exception:
            msg = str(e)
        raise RuntimeError(f"ОШИБКА API (HTTP {e.code}): {msg}")
    except Exception as e:
        raise RuntimeError(f"СЕТЕВАЯ ОШИБКА: {e}")

    img_b64 = None
    lst = data.get("data")
    if isinstance(lst, list) and lst:
        img_b64 = lst[0].get("b64_json") or lst[0].get("image")
    if not img_b64:
        img_b64 = data.get("b64_json") or data.get("image")
    if not img_b64:
        raise RuntimeError("API вернул 200, но картинки в ответе нет")
    return img_b64


def save_image(img_b64, prompt, size, model_name, out_dir):
    img_bytes = base64.b64decode(img_b64)
    ext = ".png" if img_bytes[:4] == b"\x89PNG" else ".jpg"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    fname = out_dir / f"art_{stamp}{ext}"
    while fname.exists():
        stamp = f"{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 10000}"
        fname = out_dir / f"art_{stamp}{ext}"
    fname.write_bytes(img_bytes)
    meta = out_dir / f"art_{stamp}.txt"
    meta.write_text(
        f"промпт: {prompt}\nразмер: {size}\nмодель: {model_name}\n"
        f"дата: {time.strftime('%Y-%m-%d %H:%M:%S')}\n",
        encoding="utf-8",
    )
    return fname.name, meta.name, len(img_bytes)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(time.strftime("%H:%M:%S"), "-", fmt % args)

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            f = BASE_DIR / "index.html"
            if f.exists():
                body = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json(404, {"ok": False, "error": "index.html не найден"})
        elif self.path == "/status":
            key, ksrc = load_key()
            folder, fsrc = load_folder()
            self._json(200, {
                "ok": True,
                "has_key": bool(key),
                "key_source": ksrc,
                "has_folder": bool(folder),
                "folder_source": fsrc,
                "model": MODEL_DEFAULT,
                "output_dir": str(BASE_DIR / DEFAULT_OUT),
            })
        else:
            self._json(404, {"ok": False, "error": "неизвестный путь"})

    def do_POST(self):
        if self.path != "/generate":
            self._json(404, {"ok": False, "error": "неизвестный путь"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception as e:
            self._json(400, {"ok": False, "error": f"неверный JSON: {e}"})
            return
        prompt = (data.get("prompt") or "").strip()
        size = (data.get("size") or "1024x1024").strip()
        if not prompt:
            self._json(400, {"ok": False, "error": "Пустой промпт"})
            return
        if len(prompt) > PROMPT_LIMIT:
            self._json(400, {"ok": False, "error": f"Промпт слишком длинный ({len(prompt)} симв., лимит API {PROMPT_LIMIT})"})
            return
        key, ksrc = load_key()
        folder, fsrc = load_folder()
        if not key or not folder:
            self._json(400, {
                "ok": False,
                "error": "Нет ключа или folder_id. Создай .env (YC_API_KEY=..., YC_FOLDER_ID=...), "
                         "или файлы yandex_api_key.txt / folder_id.txt рядом с server.py",
            })
            return
        try:
            model_uri = build_model_uri(data.get("model"), folder)
            out_dir = safe_outdir(data.get("outdir"))
        except RuntimeError as e:
            self._json(400, {"ok": False, "error": str(e)})
            return
        try:
            img_b64 = generate_once(prompt, size, model_uri, key)
        except RuntimeError as e:
            self._json(502, {"ok": False, "error": str(e)})
            return
        model_name = model_uri.replace(f"art://{folder}/", "")
        fname, mname, nbytes = save_image(img_b64, prompt, size, model_name, out_dir)
        self._json(200, {"ok": True, "file": fname, "meta": mname, "bytes": nbytes,
                         "b64": img_b64, "size": size, "model": model_name,
                         "outdir": str(out_dir)})


if __name__ == "__main__":
    load_env_file()
    key, ksrc = load_key()
    folder, fsrc = load_folder()
    print("=== YandexAI local server ===")
    print(f"Ключ:      {'есть (' + (ksrc or '') + ')' if key else 'НЕТ — см. подсказку выше'}")
    print(f"Folder:    {'есть (' + (fsrc or '') + ')' if folder else 'НЕТ'}")
    print(f"Модель:    {MODEL_DEFAULT} (+ выбор в пульте)")
    print(f"Пульт:     http://localhost:8765")
    print(f"Картинки:  {BASE_DIR / DEFAULT_OUT} (папку можно менять в пульте)")
    print("Ctrl+C — стоп.")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
