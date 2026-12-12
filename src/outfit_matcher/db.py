"""Per-user storage in SQLite (Python built-in, nothing to install).

Every person has their own wardrobe, reference garments for sizing and
style preferences, so every table hangs off `users`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from .sizing import ALL_FIELDS, Reference, load_references
from .wardrobe import CATEGORIES, Item, load_wardrobe

PREFIX = {"outer": "O", "top": "T", "bottom": "B", "shoes": "S", "accessory": "A"}

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,      -- login id
    password_hash TEXT,                      -- NULL = cannot log in (e.g. imported data)
    display_name  TEXT
);
CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code        TEXT NOT NULL,
    category    TEXT NOT NULL CHECK (category IN ({",".join(repr(c) for c in CATEGORIES)})),
    subcategory TEXT NOT NULL,
    brand       TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL DEFAULT '',
    color       TEXT NOT NULL,
    seasons     TEXT NOT NULL,
    photo       TEXT,
    UNIQUE (user_id, code)
);
CREATE TABLE IF NOT EXISTS outfits (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    worn_on     TEXT NOT NULL,
    outer_code  TEXT,
    top_code    TEXT NOT NULL,
    bottom_code TEXT NOT NULL,
    shoes_code  TEXT NOT NULL,
    rating      INTEGER
);
CREATE TABLE IF NOT EXISTS size_refs (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    ref_name    TEXT NOT NULL,
    ribbed_cuff INTEGER NOT NULL DEFAULT 0,
    wrist_max   REAL,
    {", ".join(f"{f} REAL" for f in ALL_FIELDS)},
    UNIQUE (user_id, kind)
);
CREATE TABLE IF NOT EXISTS preferences (
    user_id     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    max_colors  INTEGER NOT NULL DEFAULT 2,
    avoid_pairs TEXT NOT NULL DEFAULT 'brown+beige'
);
"""


@dataclass
class Preferences:
    max_colors: int = 2
    avoid_pairs: tuple[frozenset[str], ...] = (frozenset({"brown", "beige"}),)


def connect(path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    cols = {r["name"] for r in con.execute("PRAGMA table_info(users)")}
    for col in ("password_hash", "display_name"):  # databases made before login existed
        if col not in cols:
            con.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")
    return con


# ---------- users ----------

def get_or_create_user(con: sqlite3.Connection, name: str) -> int:
    row = con.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    cur = con.execute("INSERT INTO users (name) VALUES (?)", (name,))
    con.execute("INSERT INTO preferences (user_id) VALUES (?)", (cur.lastrowid,))
    con.commit()
    return cur.lastrowid


def list_users(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("SELECT id, name FROM users ORDER BY name").fetchall()


USERNAME_RE = r"^[A-Za-z0-9_.-]{3,20}$"
MIN_PASSWORD = 8


class SignupError(ValueError):
    pass


def create_account(con: sqlite3.Connection, username: str, password: str,
                   display_name: str = "") -> int:
    import re

    username = username.strip()
    if not re.match(USERNAME_RE, username):
        raise SignupError("아이디는 영문·숫자·_.- 3~20자로 만들어 주세요.")
    if len(password) < MIN_PASSWORD:
        raise SignupError(f"비밀번호는 {MIN_PASSWORD}자 이상이어야 합니다.")
    if con.execute("SELECT 1 FROM users WHERE name = ?", (username,)).fetchone():
        raise SignupError("이미 있는 아이디입니다.")
    cur = con.execute(
        "INSERT INTO users (name, password_hash, display_name) VALUES (?, ?, ?)",
        (username, generate_password_hash(password), display_name.strip() or username),
    )
    con.execute("INSERT INTO preferences (user_id) VALUES (?)", (cur.lastrowid,))
    con.commit()
    return cur.lastrowid


def authenticate(con: sqlite3.Connection, username: str, password: str) -> int | None:
    row = con.execute("SELECT id, password_hash FROM users WHERE name = ?",
                      (username.strip(),)).fetchone()
    if row and row["password_hash"] and check_password_hash(row["password_hash"], password):
        return row["id"]
    return None


def set_password(con: sqlite3.Connection, user_id: int, password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise SignupError(f"비밀번호는 {MIN_PASSWORD}자 이상이어야 합니다.")
    con.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(password), user_id))
    con.commit()


# ---------- items ----------

def _to_item(row: sqlite3.Row) -> Item:
    return Item(
        id=row["code"], category=row["category"], subcategory=row["subcategory"],
        brand=row["brand"], name=row["name"], color=row["color"],
        seasons=frozenset(s for s in row["seasons"].split(";") if s),
    )


def items(con: sqlite3.Connection, user_id: int) -> list[Item]:
    rows = con.execute(
        "SELECT * FROM items WHERE user_id = ? ORDER BY category, code", (user_id,)
    ).fetchall()
    return [_to_item(r) for r in rows]


def item_photo(con: sqlite3.Connection, user_id: int, code: str) -> str | None:
    row = con.execute("SELECT photo FROM items WHERE user_id = ? AND code = ?", (user_id, code)).fetchone()
    return row["photo"] if row else None


def next_code(con: sqlite3.Connection, user_id: int, category: str) -> str:
    prefix = PREFIX[category]
    rows = con.execute(
        "SELECT code FROM items WHERE user_id = ? AND code LIKE ?", (user_id, prefix + "%")
    ).fetchall()
    nums = [int(r["code"][1:]) for r in rows if r["code"][1:].isdigit()]
    return f"{prefix}{(max(nums) + 1) if nums else 1:02d}"


def add_item(
    con: sqlite3.Connection, user_id: int, category: str, subcategory: str, color: str,
    seasons: list[str] | set[str], brand: str = "", name: str = "", code: str | None = None,
    photo: str | None = None,
) -> str:
    code = code or next_code(con, user_id, category)
    con.execute(
        "INSERT INTO items (user_id, code, category, subcategory, brand, name, color, seasons, photo)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, code, category, subcategory, brand, name, color, ";".join(sorted(seasons)), photo),
    )
    con.commit()
    return code


def delete_item(con: sqlite3.Connection, user_id: int, code: str) -> None:
    con.execute("DELETE FROM items WHERE user_id = ? AND code = ?", (user_id, code))
    con.commit()


def import_wardrobe_csv(con: sqlite3.Connection, user_id: int, path: str | Path) -> int:
    n = 0
    for it in load_wardrobe(path):
        con.execute(
            "INSERT OR REPLACE INTO items (user_id, code, category, subcategory, brand, name, color, seasons)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, it.id, it.category, it.subcategory, it.brand, it.name, it.color,
             ";".join(sorted(it.seasons))),
        )
        n += 1
    con.commit()
    return n


# ---------- outfits ----------

def log_outfit(con, user_id: int, worn_on: str, outer: str | None, top: str, bottom: str,
               shoes: str, rating: int | None = None) -> None:
    con.execute(
        "INSERT INTO outfits (user_id, worn_on, outer_code, top_code, bottom_code, shoes_code, rating)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, worn_on, outer, top, bottom, shoes, rating),
    )
    con.commit()


def recent_outfits(con, user_id: int, limit: int = 10) -> list[sqlite3.Row]:
    return con.execute(
        "SELECT * FROM outfits WHERE user_id = ? ORDER BY worn_on DESC, id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()


# ---------- size references ----------

def size_refs(con: sqlite3.Connection, user_id: int) -> dict[str, Reference]:
    out = {}
    for r in con.execute("SELECT * FROM size_refs WHERE user_id = ? ORDER BY kind", (user_id,)):
        out[r["kind"]] = Reference(
            name=r["ref_name"], values={f: r[f] for f in ALL_FIELDS}, kind=r["kind"],
            ribbed_cuff=bool(r["ribbed_cuff"]), wrist_max=r["wrist_max"],
        )
    return out


def set_size_ref(con: sqlite3.Connection, user_id: int, ref: Reference) -> None:
    cols = ["user_id", "kind", "ref_name", "ribbed_cuff", "wrist_max", *ALL_FIELDS]
    vals = [user_id, ref.kind, ref.name, int(ref.ribbed_cuff), ref.wrist_max,
            *(ref.values.get(f) for f in ALL_FIELDS)]
    con.execute(
        f"INSERT OR REPLACE INTO size_refs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        vals,
    )
    con.commit()


def import_size_refs_csv(con: sqlite3.Connection, user_id: int, path: str | Path) -> int:
    refs = load_references(path)
    for ref in refs.values():
        set_size_ref(con, user_id, ref)
    return len(refs)


# ---------- preferences ----------

def preferences(con: sqlite3.Connection, user_id: int) -> Preferences:
    r = con.execute("SELECT * FROM preferences WHERE user_id = ?", (user_id,)).fetchone()
    if not r:
        return Preferences()
    pairs = tuple(
        frozenset(p.split("+")) for p in r["avoid_pairs"].split(";") if "+" in p
    )
    return Preferences(max_colors=r["max_colors"], avoid_pairs=pairs)


def set_preferences(con: sqlite3.Connection, user_id: int, prefs: Preferences) -> None:
    pairs = ";".join("+".join(sorted(p)) for p in prefs.avoid_pairs)
    con.execute(
        "INSERT OR REPLACE INTO preferences (user_id, max_colors, avoid_pairs) VALUES (?, ?, ?)",
        (user_id, prefs.max_colors, pairs),
    )
    con.commit()
