import pytest

from outfit_matcher import db
from outfit_matcher.web.app import DATA, create_app, parse_chart


@pytest.fixture()
def client(tmp_path):
    path = tmp_path / "t.db"
    con = db.connect(path)
    uid = db.create_account(con, "tester", "password123", "테스트")
    db.import_wardrobe_csv(con, uid, DATA / "wardrobe.csv")
    db.import_size_refs_csv(con, uid, DATA / "measurements.example.csv")
    con.close()
    app = create_app(path, seed=False)
    app.config["TESTING"] = True
    c = app.test_client()
    c.post("/login", data={"username": "tester", "password": "password123"})
    return c


@pytest.mark.parametrize("url", ["/wardrobe", "/add", "/recommend?season=winter", "/size", "/refs",
                                 "/settings", "/import", "/stylist?q=소개팅 O02", "/account"])
def test_pages_render(client, url):
    r = client.get(url)
    assert r.status_code == 200, url


def test_recommend_with_fixed_outer(client):
    html = client.get("/recommend?season=winter&outer=O02").get_data(as_text=True)
    assert "O02" in html


def test_size_page(client):
    chart = "사이즈,총장,어깨,가슴,소매\nM,68,56,61,57\nL,70,58,63.5,58.5"
    html = client.post("/size", data={"kind": "knit", "chart": chart}).get_data(as_text=True)
    assert "추천" in html


def test_parse_chart_tabs_and_korean_headers():
    rows = parse_chart("사이즈\t어깨\t소매\nL\t58\t60")
    assert rows[0].name == "L" and rows[0].get("shoulder") == 58


def test_shop_import_text_and_save(client):
    html = client.post("/import", data={"html": "오버핏 니트 네이비\n와이드 슬랙스 블랙"}).get_data(as_text=True)
    assert "오버핏 니트 네이비" in html
    form = {"pick": "0", "category_0": "top", "subcategory_0": "knit", "color_0": "navy",
            "name_0": "새 니트", "season_0_winter": "on"}
    r = client.post("/import/save", data=form, follow_redirects=True)
    assert "새 니트" in r.get_data(as_text=True)


def test_settings_affect_recommendation(client):
    client.post("/settings", data={"max_colors": "0", "avoid_pairs": ""})
    html = client.get("/recommend?season=winter").get_data(as_text=True)
    assert "유채색 1개" not in html and "유채색 2개" not in html


def test_users_are_separate(tmp_path):
    con = db.connect(tmp_path / "u.db")
    a = db.get_or_create_user(con, "a")
    b = db.get_or_create_user(con, "b")
    db.add_item(con, a, "top", "knit", "black", ["winter"])
    assert len(db.items(con, a)) == 1 and db.items(con, b) == []
    assert db.next_code(con, a, "top") == "T02"


def test_pages_need_login(tmp_path):
    app = create_app(tmp_path / "a.db", seed=False)
    c = app.test_client()
    r = c.get("/wardrobe")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_signup_login_logout(tmp_path):
    app = create_app(tmp_path / "s.db", seed=False)
    c = app.test_client()
    r = c.post("/signup", data={"username": "newbie", "display_name": "뉴비",
                                "password": "abcdefgh", "password2": "abcdefgh"})
    assert r.status_code == 302
    assert "뉴비" in c.get("/wardrobe").get_data(as_text=True)
    c.post("/logout")
    assert c.get("/wardrobe").status_code == 302
    bad = c.post("/login", data={"username": "newbie", "password": "wrongpass"})
    assert "맞지 않습니다" in bad.get_data(as_text=True)
    ok = c.post("/login", data={"username": "newbie", "password": "abcdefgh"})
    assert ok.status_code == 302


def test_signup_validation(tmp_path):
    con = db.connect(tmp_path / "v.db")
    db.create_account(con, "dup", "abcdefgh")
    for user, pw in [("dup", "abcdefgh"), ("a", "abcdefgh"), ("ok_name", "short")]:
        with pytest.raises(db.SignupError):
            db.create_account(con, user, pw)


def test_open_redirect_blocked(tmp_path):
    app = create_app(tmp_path / "r.db", seed=False)
    c = app.test_client()
    c.post("/signup", data={"username": "user1", "password": "abcdefgh", "password2": "abcdefgh"})
    c.post("/logout")
    r = c.post("/login?next=//evil.example", data={"username": "user1", "password": "abcdefgh"})
    assert r.headers["Location"].endswith("/wardrobe")


def test_password_is_hashed(tmp_path):
    con = db.connect(tmp_path / "h.db")
    db.create_account(con, "hashme", "plaintext1")
    stored = con.execute("SELECT password_hash FROM users").fetchone()[0]
    assert "plaintext1" not in stored
