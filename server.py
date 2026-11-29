#!/usr/bin/env python3
"""Beta 1.0 storefront server for Marcia Semijoias (Python standard library only)."""
from __future__ import annotations
import hashlib
import hmac
import html
import json
import os
import secrets
import threading
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
PRODUCTS_FILE = DATA / "products.json"
ORDERS_FILE = DATA / "orders.json"
SETTINGS_FILE = DATA / "settings.json"
UPLOADS = ROOT / "uploads"
UPLOADS.mkdir(exist_ok=True)
PORT = int(os.environ.get("PORT", "5000"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "marcia123")
DATA_LOCK = threading.RLock()
SESSIONS: set[str] = set()


def read_json(path: Path, default):
    with DATA_LOCK:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            write_json(path, default)
            return default


def write_json(path: Path, value):
    with DATA_LOCK:
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)


def initial_products():
    products = read_json(PRODUCTS_FILE, None)
    if products is not None:
        return products
    products = [
        {"id": "argola-dourada", "name": "Argola Aurora", "category": "Brincos", "price": 89.9,
         "description": "Argolas delicadas com banho dourado e brilho atemporal.",
         "images": [], "options": [{"name": "Dourado", "image": ""}, {"name": "Prateado", "image": ""}],
         "questions": [{"label": "Qual tamanho prefere?", "type": "select", "options": ["Pequeno", "Médio", "Grande"]},
                        {"label": "Observações para o pedido", "type": "text", "options": []}]},
        {"id": "colar-luz", "name": "Colar Luz", "category": "Colares", "price": 119.9,
         "description": "Um toque de luz para acompanhar seus momentos especiais.",
         "images": [], "options": [{"name": "Dourado", "image": ""}, {"name": "Prateado", "image": ""}], "questions": []},
        {"id": "pulseira-elo", "name": "Pulseira Elo", "category": "Pulseiras", "price": 99.9,
         "description": "Elegante, versátil e perfeita para presentear.",
         "images": [], "options": [{"name": "Dourado", "image": ""}, {"name": "Prateado", "image": ""}], "questions": []},
    ]
    write_json(PRODUCTS_FILE, products)
    return products


initial_products()

class Handler(BaseHTTPRequestHandler):
    server_version = "MarciaSemijoiasBeta/1.0"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_bytes(self, body: bytes, content_type="text/html; charset=utf-8", status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cache-Control", "no-store")
        if headers:
            for key, value in headers.items(): self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, value, status=200, headers=None):
        self.send_bytes(json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8", status, headers)

    def body_json(self):
        size = int(self.headers.get("Content-Length", "0"))
        if size > 2_000_000: raise ValueError("Payload too large")
        return json.loads(self.rfile.read(size) or b"{}")

    def authed(self):
        cookie = self.headers.get("Cookie", "")
        token = next((part.strip().split("=", 1)[1] for part in cookie.split(";") if part.strip().startswith("ms_session=")), "")
        return bool(token and token in SESSIONS)

    def require_admin(self):
        if not self.authed():
            self.json_response({"error": "Autenticação necessária"}, 401)
            return False
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path == "/totem/simple":
            self.serve_simple_totem(parse_qs(parsed.query)); return
        if path == "/api/products":
            self.json_response(initial_products()); return
        if path == "/api/settings":
            settings = read_json(SETTINGS_FILE, {"maintenance": False, "siteName": "Márcia Semijoias", "announcement": "Feito para realçar sua beleza."})
            self.json_response({"maintenance": bool(settings.get("maintenance")), "siteName": settings.get("siteName"), "announcement": settings.get("announcement")}); return
        if path.startswith("/api/admin/"):
            if not self.require_admin(): return
            if path == "/api/admin/products": self.json_response(initial_products()); return
            if path == "/api/admin/orders": self.json_response(read_json(ORDERS_FILE, [])); return
            if path == "/api/admin/settings": self.json_response(read_json(SETTINGS_FILE, {"maintenance": False, "siteName": "Márcia Semijoias", "announcement": "Feito para realçar sua beleza."})); return
        if path == "/api/session": self.json_response({"authenticated": self.authed()}); return
        if path in ("/", "/index.html"):
            settings = read_json(SETTINGS_FILE, {"maintenance": False})
            filename = "services/reforma.html" if settings.get("maintenance") else "index.html"
            self.serve_file(ROOT / filename); return
        if path.startswith("/adm") and path not in ("/adm", "/adm/") and not self.authed():
            self.send_response(302)
            self.send_header("Location", "/adm")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path in ("/adm", "/adm/"):
            self.serve_file(ROOT / ("adm/dashboard.html" if self.authed() else "adm/index.html")); return
        routes = {"/adm/dashboard": "adm/dashboard.html", "/adm/dashboard/": "adm/dashboard.html", "/adm/pedidos": "adm/pedidos.html", "/adm/pedidos/": "adm/pedidos.html", "/adm/wat": "adm/wat.html", "/adm/wat/": "adm/wat.html", "/adm/wat/service": "adm/wat/service.html", "/adm/wat/service/": "adm/wat/service.html", "/adm/wat/service.html": "adm/wat/service.html", "/totem": "totem.html", "/totem/": "totem.html", "/services/reforma": "services/reforma.html", "/services/reforma/": "services/reforma.html", "/services/reforma.html": "services/reforma.html"}
        if path in routes:
            self.serve_file(ROOT / routes[path]); return
        if path.startswith("/static/") or path.startswith("/uploads/") or path in ("/icone.png",):
            self.serve_file(ROOT / path.lstrip("/")); return
        self.send_bytes(b"Not found", "text/plain; charset=utf-8", 404)

    def serve_simple_totem(self, query):
        products = initial_products()
        per_page = 4
        page_count = max(1, (len(products) + per_page - 1) // per_page)
        try: page = int(query.get("page", ["0"])[0]) % page_count
        except (TypeError, ValueError): page = 0
        selected = products[page * per_page:(page + 1) * per_page]
        rows = []
        for product in selected:
            name = html.escape(str(product.get("name", "Semijoia")))
            category = html.escape(str(product.get("category", "Semijoias")))
            description = html.escape(str(product.get("description", "")))
            try: price = "R$ " + format(float(product.get("price", 0)), ".2f").replace(".", ",")
            except (ValueError, TypeError): price = "Consulte"
            images = product.get("images") or []
            image = str(images[0]) if images else ""
            image_html = (f'<img src="{html.escape(image, quote=True)}" width="220" height="180" alt="{name}" border="0">' if image else '<font size="7" color="#b18b53">&#10022;</font>')
            rows.append(f'<td width="25%" align="center" valign="top" bgcolor="#fffefa"><table width="94%" border="0" cellpadding="8" cellspacing="0"><tr><td align="center" height="190" bgcolor="#f2eadb">{image_html}</td></tr><tr><td><font face="Georgia" size="5" color="#302b26"><b>{name}</b></font><br><font face="Arial" size="2" color="#817a70">{category}</font><p><font face="Arial" size="2" color="#6f685d">{description}</font></p><font face="Arial" size="4" color="#8c6c3d"><b>{price}</b></font></td></tr></table></td>')
        next_page = (page + 1) % page_count
        body = f'''<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">
<html><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8"><meta http-equiv="refresh" content="8;url=/totem/simple?page={next_page}"><title>Márcia Semijoias - Vitrine simples</title></head>
<body bgcolor="#f8f5ef" text="#302b26" link="#8c6c3d" vlink="#8c6c3d" alink="#b18b53" topmargin="0" leftmargin="0">
<table width="100%" border="0" cellpadding="18" cellspacing="0" bgcolor="#fffefa"><tr><td align="left"><font face="Georgia" size="6"><b>Márcia <font color="#b18b53">Semijoias</font></b></font></td><td align="right"><font face="Arial" size="3" color="#817a70">Peças escolhidas com carinho</font></td></tr></table>
<table width="100%" border="0" cellpadding="18" cellspacing="12"><tr>{''.join(rows)}</tr></table>
<table width="100%" border="0" cellpadding="14" cellspacing="0" bgcolor="#302b26"><tr><td align="left"><font face="Arial" size="2" color="#fffefa">Um brilho especial para cada momento</font></td><td align="right"><font face="Arial" size="2" color="#cfb17c">Página {page + 1} de {page_count} - atualização automática</font></td></tr></table>
</body></html>'''
        self.send_bytes(body.encode("utf-8"), "text/html; charset=utf-8")

    def serve_file(self, path: Path):
        try:
            resolved = path.resolve()
            if ROOT not in resolved.parents and resolved != ROOT: raise FileNotFoundError
            body = resolved.read_bytes()
        except (FileNotFoundError, PermissionError):
            self.send_bytes(b"Not found", "text/plain; charset=utf-8", 404); return
        ext = resolved.suffix.lower()
        types = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml"}
        self.send_bytes(body, types.get(ext, "application/octet-stream"))

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/admin/upload":
            if not self.require_admin(): return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 32 * 1024 * 1024:
                self.json_response({"error": "O envio total deve ter até 32 MB; cada imagem pode ter até 8 MB"}, 413 if length > 32 * 1024 * 1024 else 400); return
            content_type = self.headers.get("Content-Type", "")
            if not content_type.lower().startswith("multipart/form-data;"):
                self.json_response({"error": "Envie imagens como formulário multipart"}, 400); return
            raw = self.rfile.read(length)
            message = BytesParser(policy=email_policy).parsebytes(
                b"Content-Type: " + content_type.encode("ascii", "ignore") + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw
            )
            allowed = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
            saved = []
            for part in message.iter_parts():
                if part.get_content_disposition() != "form-data" or part.get_param("name", header="content-disposition") != "images": continue
                payload = part.get_payload(decode=True) or b""
                mime = part.get_content_type().lower()
                signatures = {"image/jpeg": payload.startswith(b"\xff\xd8\xff"), "image/png": payload.startswith(b"\x89PNG\r\n\x1a\n"), "image/webp": payload.startswith(b"RIFF") and payload[8:12] == b"WEBP", "image/gif": payload.startswith((b"GIF87a", b"GIF89a"))}
                if mime not in allowed or not signatures.get(mime, False):
                    self.json_response({"error": "Formato inválido. Use JPEG, PNG, WebP ou GIF."}, 400); return
                if not payload or len(payload) > 8 * 1024 * 1024:
                    self.json_response({"error": "Cada imagem deve ter até 8 MB"}, 413); return
                filename = secrets.token_hex(16) + allowed[mime]
                (UPLOADS / filename).write_bytes(payload)
                saved.append("/uploads/" + filename)
            if not saved:
                self.json_response({"error": "Selecione pelo menos uma imagem"}, 400); return
            self.json_response({"images": saved}); return
        try: data = self.body_json()
        except (ValueError, json.JSONDecodeError): self.json_response({"error": "Dados inválidos"}, 400); return
        if path == "/api/login":
            password = str(data.get("password", ""))
            if not hmac.compare_digest(password, ADMIN_PASSWORD): self.json_response({"error": "Senha incorreta"}, 401); return
            token = secrets.token_urlsafe(32); SESSIONS.add(token)
            self.json_response({"ok": True}, headers={"Set-Cookie": f"ms_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200"}); return
        if path == "/api/logout":
            if self.authed():
                cookie = self.headers.get("Cookie", "")
                token = next((part.strip().split("=", 1)[1] for part in cookie.split(";") if part.strip().startswith("ms_session=")), "")
                SESSIONS.discard(token)
            self.json_response({"ok": True}, headers={"Set-Cookie": "ms_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"}); return
        if not path.startswith("/api/admin/") or not self.require_admin(): return
        if path == "/api/admin/products":
            products = data.get("products")
            if not isinstance(products, list): self.json_response({"error": "Lista de produtos inválida"}, 400); return
            for product in products:
                if not isinstance(product, dict) or not product.get("name") or not product.get("id"):
                    self.json_response({"error": "Produto inválido"}, 400); return
                try: product["price"] = max(0, float(product.get("price", 0)))
                except (ValueError, TypeError): product["price"] = 0
            write_json(PRODUCTS_FILE, products); self.json_response({"ok": True}); return
        if path == "/api/admin/settings":
            previous = read_json(SETTINGS_FILE, {})
            settings = {"maintenance": bool(data.get("maintenance", previous.get("maintenance", False))),
                        "siteName": str(data.get("siteName", previous.get("siteName", "Márcia Semijoias")))[:100],
                        "announcement": str(data.get("announcement", previous.get("announcement", "")))[:240]}
            write_json(SETTINGS_FILE, settings); self.json_response({"ok": True, "settings": settings}); return
        self.json_response({"error": "Rota não encontrada"}, 404)

    def do_DELETE(self):
        path = unquote(urlparse(self.path).path)
        if not path.startswith("/api/admin/"): self.json_response({"error": "Rota não encontrada"}, 404); return
        if not self.require_admin(): return
        if path == "/api/admin/orders": write_json(ORDERS_FILE, []); self.json_response({"ok": True}); return
        self.json_response({"error": "Rota não encontrada"}, 404)

    def do_PUT(self):
        self.do_POST()

if __name__ == "__main__":
    print(f"Márcia Semijoias beta 1.0 em http://localhost:{PORT}")
    if ADMIN_PASSWORD == "marcia123": print("Aviso: senha beta padrão ativa. Defina ADMIN_PASSWORD antes de expor o site na rede.")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
