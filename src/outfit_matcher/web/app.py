"""Flask web app: wardrobe, AI photo analysis, outfit and size recommendation.

    cd src
    python -m outfit_matcher.web          # http://127.0.0.1:5000
"""

from __future__ import annotations

import csv
import io
import secrets
from datetime import date
from pathlib import Path

from flask import (
    Flask, abort, flash, g, redirect, render_template, request, send_from_directory,
    session, url_for,
)

from .. import db
from ..colors import PALETTE, is_chromatic, read_image
from ..matcher import recommend
from ..sizing import ALL_FIELDS, Measure, Reference, recommend_size
from ..wardrobe import CATEGORIES, SEASONS

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
INSTANCE = ROOT / "instance"  # git-ignored: database and uploaded photos
DEMO_USER, DEMO_PASSWORD = "demo", "demo1234"

CATEGORY_KO = {"outer": "아우터", "top": "상의", "bottom": "하의", "shoes": "신발", "accessory": "액세서리"}
SEASON_KO = {"spring": "봄", "summer": "여름", "fall": "가을", "winter": "겨울"}
FIELD_KO = {
    "length": "총장", "shoulder": "어깨", "chest": "가슴", "sleeve": "소매", "waist": "허리",
    "hip": "엉덩이", "thigh": "허벅지", "rise": "밑위", "hem": "밑단", "wrist_reach": "손목위치",
}
REF_KINDS = ["outer", "coat", "knit", "hoodie", "zipup", "sweatshirt", "tshirt", "shirt", "pants"]
SUBCATEGORIES = {
    "outer": ["coat", "mouton", "down_parka", "long_padding", "hood_zipup", "nylon_jacket"],
    "top": ["knit", "mockneck_knit", "hoodie", "sweatshirt", "longsleeve", "crop_longsleeve",
            "tshirt", "shirt", "short_shirt", "short_knit"],
    "bottom": ["jeans", "slacks", "chino", "fatigue", "cargo", "sweatpants", "easy_pants",
               "linen_pants", "shorts"],
    "shoes": ["derby", "sneakers", "boots", "loafers"],
    "accessory": ["watch", "bangle", "belt", "bag", "cap", "muffler", "neck_warmer", "ring", "necklace"],
}


def current_season(today: date | None = None) -> str:
    m = (today or date.today()).month
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(m, "fall")


def create_app(db_path: str | Path | None = None, seed: bool = True) -> Flask:
    app = Flask(__name__)
    INSTANCE.mkdir(exist_ok=True)
    key_file = INSTANCE / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    app.secret_key = key_file.read_text().strip()
    app.config["DB_PATH"] = str(db_path or INSTANCE / "outfit.db")
    app.config["UPLOADS"] = INSTANCE / "uploads"
    app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    if seed:  # demo account so the site is not empty on first run
        con = db.connect(app.config["DB_PATH"])
        if not db.list_users(con):
            uid = db.create_account(con, DEMO_USER, DEMO_PASSWORD, "예시 사용자")
            db.import_wardrobe_csv(con, uid, DATA / "wardrobe.csv")
            db.import_size_refs_csv(con, uid, DATA / "measurements.example.csv")
        con.close()

    @app.before_request
    def open_db():
        g.con = db.connect(app.config["DB_PATH"])
        g.user = None
        uid = session.get("user_id")
        if uid:
            row = g.con.execute(
                "SELECT id, name, COALESCE(display_name, name) AS display FROM users WHERE id = ?", (uid,)
            ).fetchone()
            g.user = row
            if row is None:
                session.clear()

    @app.teardown_request
    def close_db(_exc):
        con = g.pop("con", None)
        if con:
            con.close()

    @app.context_processor
    def helpers():
        return dict(PALETTE=PALETTE, CATEGORY_KO=CATEGORY_KO, SEASON_KO=SEASON_KO,
                    FIELD_KO=FIELD_KO, is_chromatic=is_chromatic)

    def need_user():
        if not g.user:
            abort(redirect(url_for("login", next=request.path)))
        return g.user["id"]

    def _start_session(uid: int):
        session.clear()
        session["user_id"] = uid
        session.permanent = True

    # ---------- accounts ----------

    @app.route("/")
    def home():
        return redirect(url_for("wardrobe" if g.user else "login"))

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        error = None
        if request.method == "POST":
            f = request.form
            if f.get("password") != f.get("password2"):
                error = "비밀번호 확인이 다릅니다."
            else:
                try:
                    uid = db.create_account(g.con, f.get("username", ""), f.get("password", ""),
                                            f.get("display_name", ""))
                    _start_session(uid)
                    flash("가입했습니다. 옷을 추가해 보세요.")
                    return redirect(url_for("wardrobe"))
                except db.SignupError as e:
                    error = str(e)
        return render_template("signup.html", error=error, form=request.form)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            uid = db.authenticate(g.con, request.form.get("username", ""), request.form.get("password", ""))
            if uid:
                _start_session(uid)
                nxt = request.args.get("next", "")
                safe = nxt.startswith("/") and not nxt.startswith("//")
                return redirect(nxt if safe else url_for("wardrobe"))
            error = "아이디 또는 비밀번호가 맞지 않습니다."
        return render_template("login.html", error=error, demo=(DEMO_USER, DEMO_PASSWORD))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/account", methods=["GET", "POST"])
    def account():
        uid = need_user()
        error = None
        if request.method == "POST":
            f = request.form
            if not db.authenticate(g.con, g.user["name"], f.get("current", "")):
                error = "현재 비밀번호가 맞지 않습니다."
            elif f.get("password") != f.get("password2"):
                error = "새 비밀번호 확인이 다릅니다."
            else:
                try:
                    db.set_password(g.con, uid, f.get("password", ""))
                    flash("비밀번호를 바꿨습니다.")
                    return redirect(url_for("account"))
                except db.SignupError as e:
                    error = str(e)
        return render_template("account.html", error=error)

    # ---------- wardrobe ----------

    @app.route("/wardrobe")
    def wardrobe():
        uid = need_user()
        items = db.items(g.con, uid)
        photos = {it.id: db.item_photo(g.con, uid, it.id) for it in items}
        groups = {c: [it for it in items if it.category == c] for c in CATEGORIES}
        return render_template("wardrobe.html", groups=groups, photos=photos)

    @app.post("/wardrobe/<code>/delete")
    def delete_item(code):
        uid = need_user()
        db.delete_item(g.con, uid, code)
        flash(f"{code} 삭제했습니다.")
        return redirect(url_for("wardrobe"))

    @app.route("/photo/<int:uid>/<path:name>")
    def photo(uid, name):
        if not g.user or g.user["id"] != uid:
            abort(403)
        return send_from_directory(app.config["UPLOADS"] / str(uid), name)

    @app.route("/add", methods=["GET", "POST"])
    def add():
        uid = need_user()
        guess, photo_name = None, None

        if request.method == "POST" and "photo" in request.files and request.files["photo"].filename:
            f = request.files["photo"]
            folder = app.config["UPLOADS"] / str(uid)
            folder.mkdir(parents=True, exist_ok=True)
            ext = Path(f.filename).suffix.lower() or ".jpg"
            if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                flash("jpg, png, webp 사진만 올릴 수 있습니다.")
                return redirect(url_for("add"))
            photo_name = f"{secrets.token_hex(8)}{ext}"
            path = folder / photo_name
            f.save(path)
            guess = analyze_photo(path)

        elif request.method == "POST":
            form = request.form
            seasons = [s for s in SEASONS if form.get(f"season_{s}")]
            if form.get("category") not in CATEGORIES or form.get("color") not in PALETTE or not seasons:
                flash("종류, 색, 계절을 확인해 주세요.")
                return redirect(url_for("add"))
            code = db.add_item(
                g.con, uid, form["category"], form.get("subcategory", ""), form["color"], seasons,
                brand=form.get("brand", "").strip(), name=form.get("name", "").strip(),
                photo=form.get("photo_name") or None,
            )
            flash(f"{code} 추가했습니다.")
            return redirect(url_for("wardrobe"))

        return render_template("add.html", guess=guess, photo_name=photo_name,
                               categories=CATEGORIES, subcategories=SUBCATEGORIES,
                               seasons=SEASONS, default_season=current_season())

    # ---------- outfits ----------

    @app.route("/recommend")
    def recommend_page():
        uid = need_user()
        items = db.items(g.con, uid)
        prefs = db.preferences(g.con, uid)
        season = request.args.get("season") or current_season()
        fixed = {k: request.args.get(k) or None for k in ("outer", "top", "bottom")}
        recent = {(r["top_code"], r["bottom_code"]) for r in db.recent_outfits(g.con, uid, 7)}
        try:
            outfits = recommend(items, season, outer_id=fixed["outer"], top_id=fixed["top"],
                                bottom_id=fixed["bottom"], limit=6, max_colors=prefs.max_colors,
                                weak_pairs=set(prefs.avoid_pairs), recent=recent)
        except KeyError:
            outfits = []
        photos = {it.id: db.item_photo(g.con, uid, it.id) for it in items}
        by_cat = {c: [it for it in items if it.category == c and season in it.seasons] for c in CATEGORIES}
        return render_template("recommend.html", outfits=outfits, season=season, seasons=SEASONS,
                               fixed=fixed, by_cat=by_cat, photos=photos,
                               history=db.recent_outfits(g.con, uid, 5))

    @app.post("/wear")
    def wear():
        uid = need_user()
        f = request.form
        db.log_outfit(g.con, uid, date.today().isoformat(), f.get("outer") or None,
                      f["top"], f["bottom"], f["shoes"])
        flash("오늘 입은 옷으로 기록했습니다. 한동안 같은 조합은 순위가 내려갑니다.")
        return redirect(url_for("recommend_page", season=f.get("season")))

    # ---------- AI stylist (LLM) ----------

    @app.route("/stylist")
    def stylist():
        uid = need_user()
        q = request.args.get("q", "").strip()
        answer = None
        if q:
            from ..stylist import ask

            prefs = db.preferences(g.con, uid)
            answer = ask(q, db.items(g.con, uid), current_season(), use_llm=False,
                         max_colors=prefs.max_colors, weak_pairs=set(prefs.avoid_pairs))
        items = db.items(g.con, uid)
        photos = {it.id: db.item_photo(g.con, uid, it.id) for it in items}
        return render_template("stylist.html", q=q, answer=answer, photos=photos,
                               season=answer.request.season if answer else current_season())

    @app.post("/stylist/explain")
    def stylist_explain():
        """Slow part (LLM on CPU, ~1 min). Called from the page with fetch()."""
        uid = need_user()
        from ..stylist import ask

        prefs = db.preferences(g.con, uid)
        a = ask(request.form.get("q", ""), db.items(g.con, uid), current_season(), use_llm=True,
                max_colors=prefs.max_colors, weak_pairs=set(prefs.avoid_pairs))
        return {"chosen": a.chosen, "message": a.message, "engine": a.engine}

    # ---------- shop import ----------

    @app.route("/import", methods=["GET", "POST"])
    def shop_import():
        uid = need_user()
        if request.method == "GET":
            return render_template("import.html", cands=None, categories=CATEGORIES,
                                   subcategories=SUBCATEGORIES, seasons=SEASONS)
        from ..shop_import import download_image, extract

        html = request.form.get("html", "")
        if len(html) > 8_000_000:
            flash("붙여 넣은 내용이 너무 큽니다 (8MB 이하).")
            return redirect(url_for("shop_import"))
        cands = extract(html, request.form.get("base_url", "").strip())
        use_photo = bool(request.form.get("use_photo"))
        folder = app.config["UPLOADS"] / str(uid)
        rows = []
        for c in cands[:40]:
            photo_name, engine = None, "키워드"
            if use_photo and c.image:
                folder.mkdir(parents=True, exist_ok=True)
                photo_name = f"{secrets.token_hex(8)}.jpg"
                if download_image(c.image, folder / photo_name):
                    if not c.color or not c.category:
                        guess = analyze_photo(folder / photo_name)
                        c.color = c.color or guess.get("color")
                        if not c.category and guess.get("category"):
                            c.category, c.subcategory = guess["category"], guess["subcategory"]
                        engine = "키워드 + " + guess.get("engine", "사진")
                else:
                    photo_name = None
            rows.append({"c": c, "photo": photo_name, "engine": engine})
        if not rows:
            flash("옷으로 보이는 상품을 찾지 못했습니다. 장바구니·주문내역 페이지 전체 소스를 붙여 넣어 보세요.")
        return render_template("import.html", cands=rows, categories=CATEGORIES,
                               subcategories=SUBCATEGORIES, seasons=SEASONS)

    @app.post("/import/save")
    def shop_import_save():
        uid = need_user()
        f = request.form
        added = []
        for i in f.getlist("pick"):
            cat, color = f.get(f"category_{i}"), f.get(f"color_{i}")
            seasons = [s for s in SEASONS if f.get(f"season_{i}_{s}")]
            if cat not in CATEGORIES or color not in PALETTE or not seasons:
                continue
            added.append(db.add_item(
                g.con, uid, cat, f.get(f"subcategory_{i}", ""), color, seasons,
                brand=f.get(f"brand_{i}", "").strip(), name=f.get(f"name_{i}", "").strip(),
                photo=f.get(f"photo_{i}") or None,
            ))
        flash(f"{len(added)}개 추가했습니다: {', '.join(added)}" if added else "추가한 옷이 없습니다.")
        return redirect(url_for("wardrobe"))

    # ---------- sizes ----------

    @app.route("/size", methods=["GET", "POST"])
    def size():
        uid = need_user()
        refs = db.size_refs(g.con, uid)
        results, kind, chart_text, error = None, request.form.get("kind"), request.form.get("chart", ""), None
        if request.method == "POST":
            try:
                chart = parse_chart(chart_text)
                if kind not in refs:
                    raise ValueError("기준 옷이 없습니다. '기준 옷' 메뉴에서 먼저 등록하세요.")
                results = recommend_size(chart, refs[kind])
            except ValueError as e:
                error = str(e)
        return render_template("size.html", refs=refs, results=results, kind=kind,
                               chart=chart_text, error=error)

    @app.route("/refs", methods=["GET", "POST"])
    def refs_page():
        uid = need_user()
        if request.method == "POST":
            f = request.form
            kind = f.get("kind")
            if kind not in REF_KINDS:
                abort(400)
            values = {k: _float(f.get(k)) for k in ALL_FIELDS}
            db.set_size_ref(g.con, uid, Reference(
                name=f.get("ref_name", "").strip() or kind, values=values, kind=kind,
                ribbed_cuff=bool(f.get("ribbed_cuff")), wrist_max=_float(f.get("wrist_max")),
            ))
            flash(f"기준 옷({kind})을 저장했습니다.")
            return redirect(url_for("refs_page"))
        return render_template("refs.html", refs=db.size_refs(g.con, uid), kinds=REF_KINDS,
                               fields=ALL_FIELDS)

    # ---------- preferences ----------

    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        uid = need_user()
        if request.method == "POST":
            pairs = tuple(
                frozenset(p.strip().split("+")) for p in request.form.get("avoid_pairs", "").split(",")
                if "+" in p
            )
            db.set_preferences(g.con, uid, db.Preferences(
                max_colors=max(0, min(4, int(request.form.get("max_colors", 2)))), avoid_pairs=pairs,
            ))
            flash("취향을 저장했습니다.")
            return redirect(url_for("settings"))
        prefs = db.preferences(g.con, uid)
        pairs = ", ".join("+".join(sorted(p)) for p in prefs.avoid_pairs)
        return render_template("settings.html", prefs=prefs, pairs=pairs)

    return app


def _float(v: str | None) -> float | None:
    v = (v or "").strip()
    return float(v) if v else None


def parse_chart(text: str) -> list[Measure]:
    """Pasted size chart: header line + one line per size, comma or tab separated.

    Header may use English (size,shoulder,...) or Korean (사이즈,어깨,...).
    """
    ko = {v: k for k, v in FIELD_KO.items()} | {"사이즈": "size"}
    text = text.strip()
    if not text:
        raise ValueError("사이즈표를 붙여 넣어 주세요.")
    delim = "\t" if "\t" in text.splitlines()[0] else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    header = [ko.get(h.strip(), h.strip().lower()) for h in rows[0]]
    if "size" not in header:
        raise ValueError("첫 줄에 size(사이즈) 열이 필요합니다.")
    out = []
    for row in rows[1:]:
        if not any(c.strip() for c in row):
            continue
        rec = dict(zip(header, (c.strip() for c in row)))
        try:
            out.append(Measure(rec["size"], {k: _float(rec.get(k)) for k in ALL_FIELDS}))
        except ValueError:
            raise ValueError(f"숫자가 아닌 값이 있습니다: {row}") from None
    if not out:
        raise ValueError("사이즈 줄이 없습니다.")
    return out


def analyze_photo(path: Path) -> dict:
    """AI guess for the add form. Falls back to OpenCV only if CLIP is unavailable."""
    from ..colors import dominant_colors, nearest_color

    img = read_image(path)
    if img is None:
        return {"error": "사진을 읽을 수 없습니다."}
    try:
        from ..analyze import analyze

        r = analyze(path, img)
        p = r.prediction
        return {
            "category": p.category, "subcategory": p.subcategory, "color": r.color,
            "category_score": p.category_score, "subcategory_score": p.subcategory_score,
            "colors": r.color_scores[:3], "engine": "CLIP + OpenCV",
        }
    except Exception as e:  # model download failed, no torch, ...
        color = nearest_color(dominant_colors(img)[0][0])
        return {"color": color, "colors": [(color, 1.0)], "engine": "OpenCV",
                "error": f"AI 모델을 쓸 수 없어 색만 추정했습니다 ({type(e).__name__})."}
