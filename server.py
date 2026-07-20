#!/usr/bin/env python3
"""
Piattaforma Web per il Controllo dei Furgoni Aziendali
=====================================================
Avvia con: python server.py
Poi apri http://localhost:8080
"""

import os
import sys
import json
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from datetime import datetime
from jinja2 import Environment, FileSystemLoader, select_autoescape
import traceback

# Local imports
from db import init_db, get_db
from auth import (
    authenticate_user, create_token, decode_token, 
    get_user_by_id, create_user, hash_password
)

# Config
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", 8080))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")

# Jinja2 setup
env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html", "xml"])
)
env.globals["now"] = datetime.now

def _fmt_int(value):
    try:
        if value is None:
            return "0"
        return "{:,}".format(int(value)).replace(",", ".")
    except Exception:
        return str(value) if value is not None else "0"

def _fmt_money(value):
    try:
        if value is None:
            return "0.00"
        return "{:.2f}".format(float(value))
    except Exception:
        return "0.00"

def _fmt_float(value, decimals=1):
    try:
        if value is None:
            return "0"
        return ("{0:." + str(decimals) + "f}").format(float(value))
    except Exception:
        return "0"

env.filters["fmt_int"] = _fmt_int
env.filters["fmt_money"] = _fmt_money
env.filters["fmt_float"] = _fmt_float

def render_template(name, **context):
    template = env.get_template(name)
    return template.render(**context)

class FurgoniHandler(BaseHTTPRequestHandler):
    server_version = "FurgoniPlatform/1.0"
    
    def log_message(self, format, *args):
        # Cleaner logs
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]}")
    
    def _set_headers(self, status=200, content_type="text/html; charset=utf-8", extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
    
    def _json_response(self, data, status=200):
        self._set_headers(status, "application/json; charset=utf-8")
        self.wfile.write(json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))
    
    def _html_response(self, html, status=200, cookies=None):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cookies:
            for c in cookies:
                self.send_header("Set-Cookie", c)
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))
    
    def _redirect(self, location, cookies=None):
        self.send_response(302)
        self.send_header("Location", location)
        if cookies:
            for c in cookies:
                self.send_header("Set-Cookie", c)
        self.end_headers()
    
    def _get_cookie(self, name):
        cookie_header = self.headers.get("Cookie", "")
        cookies = {}
        for part in cookie_header.split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                cookies[k.strip()] = v.strip()
        return cookies.get(name)
    
    def _get_current_user(self):
        token = self._get_cookie("token")
        if not token:
            return None
        payload = decode_token(token)
        if not payload:
            return None
        user = get_user_by_id(payload["sub"])
        return user
    
    def _require_auth(self, roles=None):
        user = self._get_current_user()
        if not user:
            self._redirect("/login")
            return None
        if roles and user["role"] not in roles:
            self._html_response(render_template("error.html", 
                user=user, 
                error="Accesso non autorizzato", 
                message="Non hai i permessi per visualizzare questa pagina."), 403)
            return None
        return user
    
    def _parse_body(self):
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            return {}
        body = self.rfile.read(content_length).decode("utf-8")
        content_type = self.headers.get("Content-Type", "")
        if "application/json" in content_type:
            return json.loads(body)
        elif "application/x-www-form-urlencoded" in content_type:
            return {k: v[0] if len(v) == 1 else v for k, v in parse_qs(body).items()}
        return {"raw": body}
    
    def _serve_static(self, path):
        # path is like /static/css/style.css
        rel_path = path[len("/static/"):]
        file_path = os.path.join(STATIC_DIR, rel_path)
        if not os.path.isfile(file_path) or ".." in rel_path:
            self._set_headers(404)
            self.wfile.write(b"Not Found")
            return
        ext = os.path.splitext(file_path)[1].lower()
        mime = {
            ".css": "text/css",
            ".js": "application/javascript",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
            ".woff2": "font/woff2",
            ".json": "application/manifest+json",
            ".webmanifest": "application/manifest+json",
        }.get(ext, "application/octet-stream")
        
        # Service Worker needs special headers
        extra = {}
        if "sw.js" in rel_path:
            extra["Service-Worker-Allowed"] = "/"
            extra["Cache-Control"] = "no-cache"
        
        self.send_response(200)
        self.send_header("Content-Type", mime)
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        with open(file_path, "rb") as f:
            self.wfile.write(f.read())
    
    # ========== ROUTING ==========
    
    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            
            if path.startswith("/static/"):
                self._serve_static(self.path)
                return
            
            # Public routes
            if path == "/login":
                user = self._get_current_user()
                if user:
                    self._redirect("/dashboard")
                    return
                html = render_template("login.html", error=query.get("error", [None])[0])
                self._html_response(html)
                return
            
            if path == "/logout":
                cookie = "token=; Path=/; HttpOnly; Max-Age=0; SameSite=Lax"
                self._redirect("/login", cookies=[cookie])
                return
            
            # Protected routes
            user = self._require_auth()
            if user is None:
                return
            
            if path == "/" or path == "/dashboard":
                self._dashboard(user)
            elif path == "/vans":
                self._vans_list(user)
            elif path == "/vans/new":
                if user["role"] != "admin":
                    self._redirect("/vans")
                    return
                html = render_template("van_form.html", user=user, van=None, action="new")
                self._html_response(html)
            elif re.match(r"^/vans/\d+$", path):
                van_id = int(path.split("/")[-1])
                self._van_detail(user, van_id)
            elif re.match(r"^/vans/\d+/edit$", path):
                if user["role"] != "admin":
                    self._redirect("/vans")
                    return
                van_id = int(path.split("/")[-2])
                self._van_edit(user, van_id)
            elif path == "/assignments":
                self._assignments_list(user)
            elif path == "/assignments/new":
                self._assignment_new(user)
            elif re.match(r"^/assignments/\d+$", path):
                ass_id = int(path.split("/")[-1])
                self._assignment_detail(user, ass_id)
            elif path == "/my":
                self._my_assignments(user)
            elif path == "/users":
                if user["role"] != "admin":
                    self._redirect("/dashboard")
                    return
                self._users_list(user)
            elif path == "/users/new":
                if user["role"] != "admin":
                    self._redirect("/dashboard")
                    return
                html = render_template("user_form.html", user=user, edit_user=None, action="new")
                self._html_response(html)
            elif path == "/maintenance":
                self._maintenance_list(user)
            elif path == "/maintenance/new":
                self._maintenance_new(user)
            elif path == "/fuel":
                self._fuel_list(user)
            elif path == "/fuel/new":
                self._fuel_new(user)
            elif path == "/reports":
                self._reports(user)
            elif path == "/api/vans":
                self._api_vans(user)
            else:
                html = render_template("error.html", user=user, error="Pagina non trovata", message="La pagina richiesta non esiste.")
                self._html_response(html, 404)
        except Exception as e:
            traceback.print_exc()
            try:
                user = self._get_current_user()
                html = render_template("error.html", user=user, error="Errore del server", message=str(e))
                self._html_response(html, 500)
            except:
                self._set_headers(500)
                self.wfile.write(f"Internal Server Error: {e}".encode())
    
    def do_POST(self):
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            body = self._parse_body()
            
            if path == "/login":
                self._handle_login(body)
                return
            
            user = self._require_auth()
            if user is None:
                return
            
            if path == "/vans/new":
                self._handle_van_create(user, body)
            elif re.match(r"^/vans/\d+/edit$", path):
                van_id = int(path.split("/")[-2])
                self._handle_van_update(user, van_id, body)
            elif re.match(r"^/vans/\d+/status$", path):
                van_id = int(path.split("/")[-2])
                self._handle_van_status(user, van_id, body)
            elif path == "/assignments/new":
                self._handle_assignment_create(user, body)
            elif re.match(r"^/assignments/\d+/start$", path):
                ass_id = int(path.split("/")[-2])
                self._handle_assignment_start(user, ass_id, body)
            elif re.match(r"^/assignments/\d+/complete$", path):
                ass_id = int(path.split("/")[-2])
                self._handle_assignment_complete(user, ass_id, body)
            elif re.match(r"^/assignments/\d+/cancel$", path):
                ass_id = int(path.split("/")[-2])
                self._handle_assignment_cancel(user, ass_id)
            elif path == "/users/new":
                self._handle_user_create(user, body)
            elif path == "/maintenance/new":
                self._handle_maintenance_create(user, body)
            elif path == "/fuel/new":
                self._handle_fuel_create(user, body)
            else:
                self._json_response({"error": "Not found"}, 404)
        except Exception as e:
            traceback.print_exc()
            self._json_response({"error": str(e)}, 500)
    
    # ========== HANDLERS ==========
    
    def _handle_login(self, body):
        email = body.get("email", "").strip()
        password = body.get("password", "")
        user = authenticate_user(email, password)
        if user:
            token = create_token(user["id"], user["email"], user["role"], user["full_name"])
            cookie = f"token={token}; Path=/; HttpOnly; Max-Age={24*3600}; SameSite=Lax"
            self._redirect("/dashboard", cookies=[cookie])
        else:
            self._redirect("/login?error=Credenziali+non+valide")
    
    def _dashboard(self, user):
        with get_db() as conn:
            c = conn.cursor()
            # Stats
            c.execute("SELECT status, COUNT(*) as cnt FROM vans GROUP BY status")
            vans_by_status = {r["status"]: r["cnt"] for r in c.fetchall()}
            
            c.execute("SELECT COUNT(*) as cnt FROM vans")
            total_vans = c.fetchone()["cnt"]
            
            c.execute("SELECT COUNT(*) as cnt FROM assignments WHERE status IN ('prenotato', 'attivo')")
            active_assignments = c.fetchone()["cnt"]
            
            c.execute("""
                SELECT a.*, v.targa, v.marca, v.modello, u.full_name 
                FROM assignments a 
                JOIN vans v ON a.van_id = v.id 
                JOIN users u ON a.user_id = u.id
                WHERE a.status IN ('prenotato', 'attivo')
                ORDER BY a.data_inizio DESC LIMIT 10
            """)
            recent_assignments = [dict(r) for r in c.fetchall()]
            
            c.execute("""
                SELECT v.*, 
                    (SELECT full_name FROM users u JOIN assignments a ON a.user_id = u.id 
                     WHERE a.van_id = v.id AND a.status = 'attivo' LIMIT 1) as current_driver
                FROM vans v ORDER BY v.targa
            """)
            all_vans = [dict(r) for r in c.fetchall()]
            
            # My active
            c.execute("""
                SELECT a.*, v.targa, v.marca, v.modello 
                FROM assignments a JOIN vans v ON a.van_id = v.id
                WHERE a.user_id = ? AND a.status IN ('prenotato', 'attivo')
                ORDER BY a.data_inizio
            """, (user["id"],))
            my_active = [dict(r) for r in c.fetchall()]
        
        html = render_template("dashboard.html", 
            user=user,
            total_vans=total_vans,
            vans_by_status=vans_by_status,
            active_assignments=active_assignments,
            recent_assignments=recent_assignments,
            all_vans=all_vans,
            my_active=my_active
        )
        self._html_response(html)
    
    def _vans_list(self, user):
        with get_db() as conn:
            c = conn.cursor()
            status_filter = None
            # from query
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            status_filter = qs.get("status", [None])[0]
            
            if status_filter:
                c.execute("""
                    SELECT v.*, 
                        (SELECT u.full_name FROM assignments a JOIN users u ON a.user_id=u.id 
                         WHERE a.van_id=v.id AND a.status='attivo' LIMIT 1) as driver
                    FROM vans v WHERE status = ? ORDER BY targa
                """, (status_filter,))
            else:
                c.execute("""
                    SELECT v.*, 
                        (SELECT u.full_name FROM assignments a JOIN users u ON a.user_id=u.id 
                         WHERE a.van_id=v.id AND a.status='attivo' LIMIT 1) as driver
                    FROM vans v ORDER BY targa
                """)
            vans = [dict(r) for r in c.fetchall()]
        
        html = render_template("vans.html", user=user, vans=vans, status_filter=status_filter)
        self._html_response(html)
    
    def _van_detail(self, user, van_id):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT * FROM vans WHERE id = ?", (van_id,))
            van = c.fetchone()
            if not van:
                self._redirect("/vans")
                return
            van = dict(van)
            
            c.execute("""
                SELECT a.*, u.full_name FROM assignments a 
                JOIN users u ON a.user_id = u.id
                WHERE a.van_id = ? ORDER BY a.data_inizio DESC LIMIT 20
            """, (van_id,))
            assignments = [dict(r) for r in c.fetchall()]
            
            c.execute("SELECT * FROM maintenance WHERE van_id = ? ORDER BY data DESC LIMIT 10", (van_id,))
            maintenances = [dict(r) for r in c.fetchall()]
            
            c.execute("""
                SELECT f.*, u.full_name FROM fuel_logs f 
                LEFT JOIN users u ON f.user_id = u.id
                WHERE f.van_id = ? ORDER BY f.data DESC LIMIT 10
            """, (van_id,))
            fuels = [dict(r) for r in c.fetchall()]
        
        html = render_template("van_detail.html", user=user, van=van, 
                               assignments=assignments, maintenances=maintenances, fuels=fuels)
        self._html_response(html)
    
    def _van_edit(self, user, van_id):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT * FROM vans WHERE id = ?", (van_id,))
            van = c.fetchone()
            if not van:
                self._redirect("/vans")
                return
        html = render_template("van_form.html", user=user, van=dict(van), action="edit")
        self._html_response(html)
    
    def _handle_van_create(self, user, body):
        if user["role"] != "admin":
            self._redirect("/vans")
            return
        try:
            with get_db() as conn:
                c = conn.cursor()
                c.execute("""
                    INSERT INTO vans (targa, marca, modello, anno, colore, km_attuali, status, note, data_acquisto)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    body.get("targa", "").upper().strip(),
                    body.get("marca", "").strip(),
                    body.get("modello", "").strip(),
                    int(body["anno"]) if body.get("anno") else None,
                    body.get("colore", "").strip(),
                    int(body.get("km_attuali") or 0),
                    body.get("status", "disponibile"),
                    body.get("note", "").strip(),
                    body.get("data_acquisto") or None
                ))
            self._redirect("/vans")
        except Exception as e:
            html = render_template("van_form.html", user=user, van=body, action="new", error=str(e))
            self._html_response(html)
    
    def _handle_van_update(self, user, van_id, body):
        if user["role"] != "admin":
            self._redirect("/vans")
            return
        try:
            with get_db() as conn:
                c = conn.cursor()
                c.execute("""
                    UPDATE vans SET targa=?, marca=?, modello=?, anno=?, colore=?, 
                    km_attuali=?, status=?, note=?, data_acquisto=?, updated_at=datetime('now')
                    WHERE id=?
                """, (
                    body.get("targa", "").upper().strip(),
                    body.get("marca", "").strip(),
                    body.get("modello", "").strip(),
                    int(body["anno"]) if body.get("anno") else None,
                    body.get("colore", "").strip(),
                    int(body.get("km_attuali") or 0),
                    body.get("status", "disponibile"),
                    body.get("note", "").strip(),
                    body.get("data_acquisto") or None,
                    van_id
                ))
            self._redirect(f"/vans/{van_id}")
        except Exception as e:
            self._redirect(f"/vans/{van_id}/edit")
    
    def _handle_van_status(self, user, van_id, body):
        if user["role"] != "admin":
            self._json_response({"error": "Non autorizzato"}, 403)
            return
        status = body.get("status")
        if status not in ("disponibile", "in_uso", "manutenzione", "fuori_servizio"):
            self._json_response({"error": "Status non valido"}, 400)
            return
        with get_db() as conn:
            c = conn.cursor()
            c.execute("UPDATE vans SET status=?, updated_at=datetime('now') WHERE id=?", (status, van_id))
        self._json_response({"ok": True, "status": status})
    
    def _assignments_list(self, user):
        with get_db() as conn:
            c = conn.cursor()
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            status_f = qs.get("status", [None])[0]
            
            sql = """
                SELECT a.*, v.targa, v.marca, v.modello, u.full_name as driver_name
                FROM assignments a 
                JOIN vans v ON a.van_id = v.id 
                JOIN users u ON a.user_id = u.id
            """
            params = []
            if status_f:
                sql += " WHERE a.status = ?"
                params.append(status_f)
            sql += " ORDER BY a.data_inizio DESC LIMIT 100"
            c.execute(sql, params)
            assignments = [dict(r) for r in c.fetchall()]
        
        html = render_template("assignments.html", user=user, assignments=assignments, status_filter=status_f)
        self._html_response(html)
    
    def _assignment_new(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT id, targa, marca, modello, status FROM vans WHERE status IN ('disponibile', 'in_uso') ORDER BY targa")
            vans = [dict(r) for r in c.fetchall()]
            c.execute("SELECT id, full_name, email FROM users WHERE is_active=1 ORDER BY full_name")
            users = [dict(r) for r in c.fetchall()]
        
        html = render_template("assignment_form.html", user=user, vans=vans, users_list=users, assignment=None)
        self._html_response(html)
    
    def _handle_assignment_create(self, user, body):
        try:
            van_id = int(body["van_id"])
            # If employee, can only assign to self unless admin
            assign_user_id = user["id"]
            if user["role"] == "admin" and body.get("user_id"):
                assign_user_id = int(body["user_id"])
            
            data_inizio = body.get("data_inizio") or datetime.now().strftime("%Y-%m-%dT%H:%M")
            data_fine = body.get("data_fine") or None
            scopo = body.get("scopo", "").strip()
            destinazione = body.get("destinazione", "").strip()
            note = body.get("note", "").strip()
            km_partenza = int(body["km_partenza"]) if body.get("km_partenza") else None
            
            with get_db() as conn:
                c = conn.cursor()
                # Check van available-ish
                c.execute("SELECT status, km_attuali FROM vans WHERE id=?", (van_id,))
                van = c.fetchone()
                if not van:
                    raise Exception("Furgone non trovato")
                
                if km_partenza is None:
                    km_partenza = van["km_attuali"]
                
                c.execute("""
                    INSERT INTO assignments (van_id, user_id, data_inizio, data_fine, km_partenza, scopo, destinazione, note, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'prenotato')
                """, (van_id, assign_user_id, data_inizio, data_fine, km_partenza, scopo, destinazione, note))
            
            self._redirect("/assignments")
        except Exception as e:
            with get_db() as conn:
                c = conn.cursor()
                c.execute("SELECT id, targa, marca, modello, status FROM vans ORDER BY targa")
                vans = [dict(r) for r in c.fetchall()]
                c.execute("SELECT id, full_name, email FROM users WHERE is_active=1 ORDER BY full_name")
                users = [dict(r) for r in c.fetchall()]
            html = render_template("assignment_form.html", user=user, vans=vans, users_list=users, 
                                   assignment=body, error=str(e))
            self._html_response(html)
    
    def _assignment_detail(self, user, ass_id):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("""
                SELECT a.*, v.targa, v.marca, v.modello, v.km_attuali as van_km, v.status as van_status,
                       u.full_name as driver_name, u.email as driver_email
                FROM assignments a 
                JOIN vans v ON a.van_id = v.id 
                JOIN users u ON a.user_id = u.id
                WHERE a.id = ?
            """, (ass_id,))
            ass = c.fetchone()
            if not ass:
                self._redirect("/assignments")
                return
            ass = dict(ass)
        
        # Only owner or admin
        if user["role"] != "admin" and ass["user_id"] != user["id"]:
            self._redirect("/assignments")
            return
        
        html = render_template("assignment_detail.html", user=user, assignment=ass)
        self._html_response(html)
    
    def _handle_assignment_start(self, user, ass_id, body):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT * FROM assignments WHERE id=?", (ass_id,))
            ass = c.fetchone()
            if not ass:
                self._redirect("/assignments")
                return
            if user["role"] != "admin" and ass["user_id"] != user["id"]:
                self._redirect("/assignments")
                return
            if ass["status"] != "prenotato":
                self._redirect(f"/assignments/{ass_id}")
                return
            
            km = int(body.get("km_partenza") or ass["km_partenza"] or 0)
            c.execute("""
                UPDATE assignments SET status='attivo', km_partenza=?, data_inizio=datetime('now'), updated_at=datetime('now')
                WHERE id=?
            """, (km, ass_id))
            c.execute("UPDATE vans SET status='in_uso', updated_at=datetime('now') WHERE id=?", (ass["van_id"],))
        self._redirect(f"/assignments/{ass_id}")
    
    def _handle_assignment_complete(self, user, ass_id, body):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT * FROM assignments WHERE id=?", (ass_id,))
            ass = c.fetchone()
            if not ass:
                self._redirect("/assignments")
                return
            if user["role"] != "admin" and ass["user_id"] != user["id"]:
                self._redirect("/assignments")
                return
            if ass["status"] != "attivo":
                self._redirect(f"/assignments/{ass_id}")
                return
            
            km_arrivo = int(body.get("km_arrivo") or 0)
            note = body.get("note", "").strip()
            
            c.execute("""
                UPDATE assignments SET status='completato', km_arrivo=?, data_fine=datetime('now'), 
                note=COALESCE(note,'') || ?, updated_at=datetime('now')
                WHERE id=?
            """, (km_arrivo, f"\n[Completato] {note}" if note else "", ass_id))
            
            # Update van km and status
            c.execute("UPDATE vans SET km_attuali=?, status='disponibile', updated_at=datetime('now') WHERE id=?", 
                      (km_arrivo, ass["van_id"]))
        self._redirect(f"/assignments/{ass_id}")
    
    def _handle_assignment_cancel(self, user, ass_id):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT * FROM assignments WHERE id=?", (ass_id,))
            ass = c.fetchone()
            if not ass:
                self._redirect("/assignments")
                return
            if user["role"] != "admin" and ass["user_id"] != user["id"]:
                self._redirect("/assignments")
                return
            if ass["status"] not in ("prenotato", "attivo"):
                self._redirect(f"/assignments/{ass_id}")
                return
            
            c.execute("UPDATE assignments SET status='cancellato', updated_at=datetime('now') WHERE id=?", (ass_id,))
            if ass["status"] == "attivo":
                c.execute("UPDATE vans SET status='disponibile', updated_at=datetime('now') WHERE id=?", (ass["van_id"],))
        self._redirect("/assignments")
    
    def _my_assignments(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("""
                SELECT a.*, v.targa, v.marca, v.modello 
                FROM assignments a JOIN vans v ON a.van_id = v.id
                WHERE a.user_id = ? 
                ORDER BY a.data_inizio DESC LIMIT 50
            """, (user["id"],))
            assignments = [dict(r) for r in c.fetchall()]
        html = render_template("my_assignments.html", user=user, assignments=assignments)
        self._html_response(html)
    
    def _users_list(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT id, email, full_name, role, phone, is_active, created_at, last_login FROM users ORDER BY full_name")
            users = [dict(r) for r in c.fetchall()]
        html = render_template("users.html", user=user, users=users)
        self._html_response(html)
    
    def _handle_user_create(self, user, body):
        if user["role"] != "admin":
            self._redirect("/dashboard")
            return
        email = body.get("email", "").strip()
        password = body.get("password", "")
        full_name = body.get("full_name", "").strip()
        role = body.get("role", "employee")
        phone = body.get("phone", "").strip()
        
        if not email or not password or not full_name:
            html = render_template("user_form.html", user=user, edit_user=body, action="new", 
                                   error="Tutti i campi obbligatori devono essere compilati")
            self._html_response(html)
            return
        
        if len(password) < 6:
            html = render_template("user_form.html", user=user, edit_user=body, action="new", 
                                   error="La password deve avere almeno 6 caratteri")
            self._html_response(html)
            return
        
        uid = create_user(email, password, full_name, role, phone)
        if uid:
            self._redirect("/users")
        else:
            html = render_template("user_form.html", user=user, edit_user=body, action="new", 
                                   error="Email già registrata o errore")
            self._html_response(html)
    
    def _maintenance_list(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("""
                SELECT m.*, v.targa, v.marca, v.modello, u.full_name as created_by_name
                FROM maintenance m 
                JOIN vans v ON m.van_id = v.id
                LEFT JOIN users u ON m.created_by = u.id
                ORDER BY m.data DESC LIMIT 50
            """)
            items = [dict(r) for r in c.fetchall()]
        html = render_template("maintenance.html", user=user, items=items)
        self._html_response(html)
    
    def _maintenance_new(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT id, targa, marca, modello FROM vans ORDER BY targa")
            vans = [dict(r) for r in c.fetchall()]
        html = render_template("maintenance_form.html", user=user, vans=vans)
        self._html_response(html)
    
    def _handle_maintenance_create(self, user, body):
        try:
            with get_db() as conn:
                c = conn.cursor()
                van_id = int(body["van_id"])
                c.execute("""
                    INSERT INTO maintenance (van_id, data, tipo, descrizione, costo, km, officina, created_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    van_id,
                    body.get("data") or datetime.now().strftime("%Y-%m-%d"),
                    body.get("tipo", "altro"),
                    body.get("descrizione", "").strip(),
                    float(body.get("costo") or 0),
                    int(body["km"]) if body.get("km") else None,
                    body.get("officina", "").strip(),
                    user["id"]
                ))
                # Optionally set van to manutenzione
                if body.get("set_status") == "1":
                    c.execute("UPDATE vans SET status='manutenzione', updated_at=datetime('now') WHERE id=?", (van_id,))
            self._redirect("/maintenance")
        except Exception as e:
            with get_db() as conn:
                c = conn.cursor()
                c.execute("SELECT id, targa, marca, modello FROM vans ORDER BY targa")
                vans = [dict(r) for r in c.fetchall()]
            html = render_template("maintenance_form.html", user=user, vans=vans, error=str(e), form=body)
            self._html_response(html)
    
    def _fuel_list(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("""
                SELECT f.*, v.targa, v.marca, v.modello, u.full_name
                FROM fuel_logs f 
                JOIN vans v ON f.van_id = v.id
                LEFT JOIN users u ON f.user_id = u.id
                ORDER BY f.data DESC LIMIT 50
            """)
            items = [dict(r) for r in c.fetchall()]
        html = render_template("fuel.html", user=user, items=items)
        self._html_response(html)
    
    def _fuel_new(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT id, targa, marca, modello FROM vans ORDER BY targa")
            vans = [dict(r) for r in c.fetchall()]
        html = render_template("fuel_form.html", user=user, vans=vans)
        self._html_response(html)
    
    def _handle_fuel_create(self, user, body):
        try:
            with get_db() as conn:
                c = conn.cursor()
                c.execute("""
                    INSERT INTO fuel_logs (van_id, user_id, data, litri, costo, km, tipo_carburante, note)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    int(body["van_id"]),
                    user["id"],
                    body.get("data") or datetime.now().strftime("%Y-%m-%d"),
                    float(body["litri"]),
                    float(body.get("costo") or 0),
                    int(body["km"]) if body.get("km") else None,
                    body.get("tipo_carburante", "diesel"),
                    body.get("note", "").strip()
                ))
            self._redirect("/fuel")
        except Exception as e:
            with get_db() as conn:
                c = conn.cursor()
                c.execute("SELECT id, targa, marca, modello FROM vans ORDER BY targa")
                vans = [dict(r) for r in c.fetchall()]
            html = render_template("fuel_form.html", user=user, vans=vans, error=str(e), form=body)
            self._html_response(html)
    
    def _reports(self, user):
        with get_db() as conn:
            c = conn.cursor()
            # Km totali per van
            c.execute("""
                SELECT v.targa, v.marca, v.modello, v.km_attuali,
                    COALESCE(SUM(a.km_arrivo - a.km_partenza), 0) as km_viaggi
                FROM vans v
                LEFT JOIN assignments a ON a.van_id = v.id AND a.status='completato' AND a.km_arrivo IS NOT NULL
                GROUP BY v.id ORDER BY v.targa
            """)
            km_stats = [dict(r) for r in c.fetchall()]
            
            # Fuel total
            c.execute("""
                SELECT v.targa, SUM(f.litri) as tot_litri, SUM(f.costo) as tot_costo, COUNT(*) as rifornimenti
                FROM fuel_logs f JOIN vans v ON f.van_id = v.id
                GROUP BY v.id ORDER BY tot_litri DESC
            """)
            fuel_stats = [dict(r) for r in c.fetchall()]
            
            # Assignments by user
            c.execute("""
                SELECT u.full_name, COUNT(*) as tot, 
                    SUM(CASE WHEN a.status='completato' THEN 1 ELSE 0 END) as completati
                FROM users u 
                LEFT JOIN assignments a ON a.user_id = u.id
                GROUP BY u.id ORDER BY tot DESC
            """)
            user_stats = [dict(r) for r in c.fetchall()]
            
            # Maintenance costs
            c.execute("""
                SELECT v.targa, SUM(m.costo) as tot_costo, COUNT(*) as interventi
                FROM maintenance m JOIN vans v ON m.van_id = v.id
                GROUP BY v.id ORDER BY tot_costo DESC
            """)
            maint_stats = [dict(r) for r in c.fetchall()]
        
        html = render_template("reports.html", user=user, km_stats=km_stats, 
                               fuel_stats=fuel_stats, user_stats=user_stats, maint_stats=maint_stats)
        self._html_response(html)
    
    def _api_vans(self, user):
        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT id, targa, marca, modello, status, km_attuali FROM vans ORDER BY targa")
            vans = [dict(r) for r in c.fetchall()]
        self._json_response(vans)


def main():
    print("=" * 60)
    print("  PIATTAFORMA CONTROLLO FURGONI AZIENDALI")
    print("=" * 60)
    init_db()
    print(f"\n  Server in ascolto su http://localhost:{PORT}")
    print(f"  Oppure http://127.0.0.1:{PORT}")
    print("\n  Credenziali di default:")
    print("    Email:    admin@azienda.it")
    print("    Password: admin123")
    print("\n  Premi Ctrl+C per fermare il server")
    print("=" * 60)
    
    server = HTTPServer((HOST, PORT), FurgoniHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n\nServer fermato.")
        server.server_close()

if __name__ == "__main__":
    main()
