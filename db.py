import sqlite3
import os
import tempfile
from contextlib import contextmanager

# Prefer local data/ folder; fall back to /tmp if filesystem is problematic
_BASE = os.path.dirname(os.path.abspath(__file__))
_LOCAL = os.path.join(_BASE, "data", "furgoni.db")
_TMP = os.path.join(tempfile.gettempdir(), "furgoni_platform.db")

def _resolve_db_path():
    # Try local first
    try:
        os.makedirs(os.path.dirname(_LOCAL), exist_ok=True)
        # quick write test
        test = _LOCAL + ".writetest"
        with open(test, "w") as f:
            f.write("ok")
        os.remove(test)
        return _LOCAL
    except Exception:
        return _TMP

DB_PATH = _resolve_db_path()

def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)  # autocommit off via BEGIN
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA temp_store = MEMORY")
    except Exception:
        pass
    return conn

@contextmanager
def get_db():
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass

def init_db():
    global DB_PATH
    DB_PATH = _resolve_db_path()
    os.makedirs(os.path.dirname(DB_PATH) if os.path.dirname(DB_PATH) else ".", exist_ok=True)

    conn = get_connection()
    try:
        conn.execute("BEGIN")
        c = conn.cursor()

        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'employee' CHECK(role IN ('admin', 'employee')),
                phone TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                last_login TEXT
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS vans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                targa TEXT UNIQUE NOT NULL,
                marca TEXT NOT NULL,
                modello TEXT NOT NULL,
                anno INTEGER,
                colore TEXT,
                km_attuali INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'disponibile'
                    CHECK(status IN ('disponibile', 'in_uso', 'manutenzione', 'fuori_servizio')),
                note TEXT,
                data_acquisto TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                van_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                data_inizio TEXT NOT NULL,
                data_fine TEXT,
                km_partenza INTEGER,
                km_arrivo INTEGER,
                scopo TEXT,
                destinazione TEXT,
                status TEXT NOT NULL DEFAULT 'prenotato'
                    CHECK(status IN ('prenotato', 'attivo', 'completato', 'cancellato')),
                note TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (van_id) REFERENCES vans(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS maintenance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                van_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                tipo TEXT NOT NULL,
                descrizione TEXT NOT NULL,
                costo REAL DEFAULT 0,
                km INTEGER,
                officina TEXT,
                created_by INTEGER,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (van_id) REFERENCES vans(id) ON DELETE CASCADE,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS fuel_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                van_id INTEGER NOT NULL,
                user_id INTEGER,
                data TEXT NOT NULL,
                litri REAL NOT NULL,
                costo REAL,
                km INTEGER,
                tipo_carburante TEXT DEFAULT 'diesel',
                note TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (van_id) REFERENCES vans(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        c.execute("SELECT id FROM users WHERE email = ?", ("admin@azienda.it",))
        if not c.fetchone():
            import hashlib, secrets
            salt = secrets.token_hex(16)
            pwd_hash = hashlib.pbkdf2_hmac('sha256', b'admin123', salt.encode(), 100000).hex()
            c.execute("""
                INSERT INTO users (email, password_hash, salt, full_name, role, phone)
                VALUES (?, ?, ?, ?, ?, ?)
            """, ("admin@azienda.it", pwd_hash, salt, "Amministratore", "admin", "+39 000 0000000"))

        c.execute("SELECT COUNT(*) as cnt FROM vans")
        row = c.fetchone()
        cnt = row["cnt"] if row else 0
        if cnt == 0:
            sample_vans = [
                ("AB123CD", "Fiat", "Ducato", 2022, "Bianco", 45000, "disponibile"),
                ("EF456GH", "Iveco", "Daily", 2021, "Grigio", 78000, "disponibile"),
                ("IJ789KL", "Mercedes", "Sprinter", 2023, "Blu", 22000, "in_uso"),
                ("MN012OP", "Renault", "Master", 2020, "Bianco", 95000, "manutenzione"),
                ("QR345ST", "Volkswagen", "Crafter", 2022, "Nero", 31000, "disponibile"),
            ]
            for targa, marca, modello, anno, colore, km, status in sample_vans:
                c.execute("""
                    INSERT INTO vans (targa, marca, modello, anno, colore, km_attuali, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (targa, marca, modello, anno, colore, km, status))

        conn.execute("COMMIT")
        print("Database inizializzato correttamente. ({})".format(DB_PATH))
    except Exception as e:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        # Last resort: use pure /tmp
        if DB_PATH != _TMP:
            print("Fallback DB su /tmp a causa di: {}".format(e))
            DB_PATH = _TMP
            try:
                conn.close()
            except Exception:
                pass
            return init_db()
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass

if __name__ == "__main__":
    init_db()
