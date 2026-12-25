"""Texnikum elektron kundaligi. Ishga tushirish: python app.py"""
import calendar
import os
import re
import secrets
import sqlite3
import time
from datetime import date
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import jadval
import kabinet
import oqituvchi
import admin_panel
import direktor
import ems
from tarjima import TILLAR, _, til

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("KUNDALIK_DB", os.path.join(BASE, "kundalik.db"))
OYLAR = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
         "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
KUNLAR = ["Du", "Se", "Cho", "Pa", "Ju", "Sha", "Ya"]
BELGILAR = ("2", "3", "4", "5", "N")  # N = darsga kelmadi
YONALISHLAR = ["Raqamli texnologiyalar", "3D dizayn", "Elektrik", "Svarchik",
               "Tikuvchi", "Kassir", "Avto"]

# Aloqa sahifasidagi ma'lumotlar - o'zingiznikiga almashtiring
ALOQA = {"telefon": "+998 XX XXX XX XX", "pochta": "info@example.uz",
         "manzil": "Toshkent viloyati, Chinoz tumani, 2-sonli texnikum"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, parol TEXT NOT NULL,
  rol TEXT NOT NULL CHECK(rol IN ('admin','teacher','student','director')),
  ism TEXT NOT NULL, familiya TEXT NOT NULL, fan TEXT,
  group_id INTEGER REFERENCES groups(id),
  almashtirsin INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS groups(
  id INTEGER PRIMARY KEY, raqam TEXT UNIQUE NOT NULL, yonalish TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS directions(
  id INTEGER PRIMARY KEY, nom TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS teacher_groups(
  teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
  PRIMARY KEY(teacher_id, group_id));
CREATE TABLE IF NOT EXISTS grades(
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  fan TEXT NOT NULL, sana TEXT NOT NULL, baho TEXT NOT NULL,
  UNIQUE(student_id, fan, sana));
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, ism TEXT NOT NULL, telefon TEXT NOT NULL,
  pochta TEXT, matn TEXT NOT NULL,
  sana TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS news(
  id INTEGER PRIMARY KEY,
  sarlavha TEXT NOT NULL,
  matn TEXT NOT NULL,
  sana TEXT NOT NULL DEFAULT (date('now')),
  muallif_id INTEGER REFERENCES users(id) ON DELETE SET NULL);
"""


def _secret_key():
    path = os.path.join(BASE, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__)
app.config.update(SECRET_KEY=_secret_key(), SESSION_COOKIE_SAMESITE="Lax",
                  MAX_FORM_MEMORY_SIZE=2_000_000, MAX_FORM_PARTS=5000,
                  MAX_CONTENT_LENGTH=6 * 1024 * 1024)
RASM_PAPKA = os.path.join(BASE, "static", "uploads")
# profil rasmlari static ichida emas: ularni faqat egasi ko'ra oladi
AVATAR_PAPKA = os.path.join(BASE, "avatars")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    if "db" in g:
        g.db.close()


def q(sql, *args):
    return db().execute(sql, args).fetchall()


def one(sql, *args):
    return db().execute(sql, args).fetchone()


def run(sql, *args):
    cur = db().execute(sql, args)
    db().commit()
    return cur


def yangi_parol():
    alifbo = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alifbo) for _ in range(8))


def yangi_login(prefix):
    while True:
        login = f"{prefix}{secrets.randbelow(90000) + 10000}"
        if not one("SELECT 1 FROM users WHERE login=?", login):
            return login


def init_db():
    """Bazani yaratadi. Birinchi marta admin parolini konsolga chiqaradi."""
    with app.app_context():
        db().executescript(SCHEMA)
        db().executescript(jadval.SCHEMA)
        db().executescript(kabinet.SCHEMA)
        db().executescript(oqituvchi.SCHEMA)
        db().executescript(admin_panel.SCHEMA)
        db().executescript(ems.SCHEMA)
        if not any(r["name"] == "faol" for r in q("PRAGMA table_info(users)")):
            run("ALTER TABLE users ADD COLUMN faol INTEGER NOT NULL DEFAULT 1")
        # eski bazaga rasm ustuni qo'shiladi
        if not any(r["name"] == "rasm" for r in q("PRAGMA table_info(news)")):
            run("ALTER TABLE news ADD COLUMN rasm TEXT")
        # eski bazadagi guruhlarning yo'nalishlari ro'yxatga qo'shiladi
        run("INSERT OR IGNORE INTO directions(nom) SELECT yonalish FROM groups")
        if not any(r["name"] == "rasm" for r in q("PRAGMA table_info(users)")):
            run("ALTER TABLE users ADD COLUMN rasm TEXT")
        if not any(r["name"] == "tugilgan" for r in q("PRAGMA table_info(users)")):
            run("ALTER TABLE users ADD COLUMN tugilgan TEXT")
        if not one("PRAGMA user_version")[0]:  # faqat bir marta qo'shiladi
            for nom in YONALISHLAR:
                run("INSERT OR IGNORE INTO directions(nom) VALUES(?)", nom)
            run("PRAGMA user_version = 1")
        direktor.rol_qoshish(DB_PATH)
        if not one("SELECT 1 FROM users WHERE rol='admin'"):
            parol = yangi_parol()
            run("INSERT INTO users(login,parol,rol,ism,familiya) VALUES(?,?,?,?,?)",
                "admin", generate_password_hash(parol), "admin", "Bosh", "Admin")
            print("\n" + "=" * 44 +
                  f"\n  ADMIN LOGIN: admin\n  ADMIN PAROL: {parol}\n" +
                  "  Yozib oling! U faqat bir marta chiqadi.\n" + "=" * 44 + "\n",
                  flush=True)


# ---------- Xavfsizlik ----------
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals.update(csrf_token=csrf_token, _=_, tillar=TILLAR)


@app.context_processor
def til_context():
    return {"lang": til()}


@app.route("/til/<any(uz,ru,en):kod>")
def set_lang(kod):
    keyin = request.args.get("next", "/")
    # faqat shu saytning ichiga qaytaramiz
    if not keyin.startswith("/") or keyin.startswith("//") or "\\" in keyin:
        keyin = "/"
    javob = redirect(keyin.rstrip("?"))
    javob.set_cookie("til", kod, max_age=365 * 24 * 3600, samesite="Lax")
    return javob


@app.before_request
def before():
    if request.method == "POST":
        token = request.form.get("csrf", "")
        if not token or not secrets.compare_digest(token.encode(), session.get("csrf", "").encode()):
            abort(400)
    g.user = None
    if "uid" in session:
        user = one("SELECT * FROM users WHERE id=?", session["uid"])
        # parol o'zgarsa, eski sessiyalar bekor bo'ladi
        if user and user["faol"] and session.get("ph") == user["parol"][-16:]:
            g.user = user
        else:
            session.clear()
    if (g.user and g.user["almashtirsin"]
            and request.endpoint not in ("parol", "logout", "static", "set_lang")):
        return redirect(url_for("parol"))


def rol(*nomlar):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not g.user:
                return redirect(url_for("login"))
            if g.user["rol"] not in nomlar:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


XATOLAR = {}  # (ip, login) -> [urinishlar soni, vaqt]


ROLE_LABELS = {
    "admin": "Administrator",
    "teacher": "O'qituvchi",
    "student": "O'quvchi",
    "director": "Direktor",
}


@app.route("/")
def home_page():
    if g.user:
        home = {"admin": "admin", "teacher": "teacher", "student": "student", "director": "director"}
        return redirect(url_for(home[g.user["rol"]]))
    news_list = q("SELECT * FROM news ORDER BY sana DESC, id DESC LIMIT 3")
    directions = q("""SELECT d.*, (SELECT count(*) FROM groups gr
                            WHERE gr.yonalish=d.nom) soni FROM directions d ORDER BY nom""")
    return render_template("home.html", news_list=news_list, directions=directions)


YUBORILGAN = {}  # ip -> yuborilgan vaqtlar


def sana_matn(iso):
    """2026-10-21 -> 21-oktabr, 2026 (tanlangan tilda)."""
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    oy = _(OYLAR[d.month - 1])
    if til() == "uz":
        return f"{d.day}-{oy.lower()}, {d.year}"
    if til() == "ru":
        oy = oy.lower()
        oy = oy[:-1] + "я" if oy[-1] in "ьй" else oy + "а"
    return f"{d.day} {oy} {d.year}"


app.jinja_env.globals["sana_matn"] = sana_matn


def rasm_ochirish(papka, nom):
    if nom:
        try:
            os.remove(os.path.join(papka, nom))
        except FileNotFoundError:
            pass


def rasm_saqlash(fayl, papka=None):
    """Rasmni tekshirib saqlaydi. Rasm bo'lmasa None qaytaradi."""
    bosh = fayl.stream.read(12)
    fayl.stream.seek(0)
    if bosh.startswith(b"\xff\xd8\xff"):
        tur = "jpg"
    elif bosh.startswith(b"\x89PNG\r\n"):
        tur = "png"
    elif bosh[:4] == b"RIFF" and bosh[8:12] == b"WEBP":
        tur = "webp"
    else:
        return None
    papka = papka or RASM_PAPKA
    os.makedirs(papka, exist_ok=True)
    nom = f"{secrets.token_hex(12)}.{tur}"
    fayl.save(os.path.join(papka, nom))
    return nom


@app.errorhandler(413)
def juda_katta(_e):
    flash(_("Rasm juda katta. 5 MB dan kichik rasm tanlang."), "xato")
    return redirect(request.path if request.endpoint != "news_add" else url_for("admin", tab="news"))


@app.route("/yangiliklar")
def news_page():
    return render_template("yangiliklar.html", news_list=q("SELECT * FROM news ORDER BY sana DESC, id DESC"))


@app.route("/yangiliklar/<int:nid>")
def news_detail(nid):
    yangilik = one("SELECT * FROM news WHERE id=?", nid)
    if not yangilik:
        abort(404)
    boshqa = q("SELECT * FROM news WHERE id!=? ORDER BY sana DESC, id DESC LIMIT 3", nid)
    return render_template("yangilik.html", n=yangilik, news_list=boshqa)


@app.route("/aloqa", methods=["GET", "POST"])
def contact():
    forma = {k: request.form.get(k, "").strip() for k in ("ism", "telefon", "pochta", "matn")}
    if request.method == "POST":
        hozir = time.time()
        vaqtlar = [v for v in YUBORILGAN.get(request.remote_addr, []) if hozir - v < 600]
        if len(vaqtlar) >= 3:
            flash(_("Juda ko'p xabar. Birozdan so'ng qayta urinib ko'ring."), "xato")
        elif not forma["ism"] or not forma["telefon"] or not forma["matn"]:
            flash(_("Ism, telefon va xabar matnini kiriting."), "xato")
        elif (len(forma["ism"]) > 80 or len(forma["telefon"]) > 30
              or len(forma["pochta"]) > 120 or len(forma["matn"]) > 2000):
            flash(_("Matn juda uzun."), "xato")
        else:
            run("INSERT INTO messages(ism,telefon,pochta,matn) VALUES(?,?,?,?)",
                forma["ism"], forma["telefon"], forma["pochta"], forma["matn"])
            YUBORILGAN[request.remote_addr] = vaqtlar + [hozir]
            flash(_("Xabaringiz yuborildi. Rahmat!"), "ok")
            return redirect(url_for("contact"))
    return render_template("aloqa.html", aloqa=admin_panel.aloqa_malumot(q, ALOQA), forma=forma)


@app.route("/kirish", methods=["GET", "POST"])
def login():
    if g.user:
        home = {"admin": "admin", "teacher": "teacher", "student": "student", "director": "director"}
        return redirect(url_for(home[g.user["rol"]]))
    tanlangan_rol = request.args.get("rol", "").strip().lower()
    if tanlangan_rol not in ROLE_LABELS:
        tanlangan_rol = ""
    if request.method == "POST":
        rol_talab = request.form.get("rol", "").strip().lower()
        if rol_talab not in ROLE_LABELS:
            rol_talab = ""
        tanlangan_rol = rol_talab
        name = request.form.get("login", "").strip().lower()
        key = (request.remote_addr, name)
        soni, vaqt = XATOLAR.get(key, (0, 0))
        if soni >= 5 and time.time() - vaqt < 300:
            flash(_("Juda ko'p urinish. 5 daqiqadan so'ng qayta urinib ko'ring."), "xato")
        else:
            user = one("SELECT * FROM users WHERE login=?", name)
            if user and check_password_hash(user["parol"], request.form.get("parol", "")):
                if not user["faol"]:
                    flash(_("Hisobingiz bloklangan. Administratorga murojaat qiling."), "xato")
                elif rol_talab and user["rol"] != rol_talab:
                    flash(_("Bu login {r} bo'limiga tegishli. Iltimos, {r} bo'limini tanlang.")
                          .format(r=_(ROLE_LABELS[user["rol"]])), "xato")
                else:
                    XATOLAR.pop(key, None)
                    session.clear()
                    session["uid"], session["ph"] = user["id"], user["parol"][-16:]
                    return redirect(url_for("login"))
            else:
                XATOLAR[key] = (1 if time.time() - vaqt >= 300 else soni + 1, time.time())
                flash(_("Login yoki parol noto'g'ri."), "xato")
    return render_template("login.html", tanlangan_rol=tanlangan_rol, role_labels=ROLE_LABELS)


@app.post("/chiqish")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/parol", methods=["GET", "POST"])
def parol():
    if not g.user:
        return redirect(url_for("login"))
    if request.method == "POST":
        eski = request.form.get("eski", "")
        yangi = request.form.get("yangi", "")
        if not check_password_hash(g.user["parol"], eski):
            flash(_("Joriy parol noto'g'ri."), "xato")
        elif len(yangi) < 6 or yangi == eski:
            flash(_("Yangi parol kamida 6 belgi va eskisidan farqli bo'lsin."), "xato")
        elif yangi != request.form.get("takror"):
            flash(_("Parollar bir xil emas."), "xato")
        else:
            h = generate_password_hash(yangi)
            run("UPDATE users SET parol=?, almashtirsin=0 WHERE id=?", h, g.user["id"])
            session["ph"] = h[-16:]
            flash(_("Parol o'zgartirildi."), "ok")
            return redirect(url_for("login"))
    return render_template("parol.html")


# ---------- Profil (o'qituvchi va o'quvchi) ----------
@app.route("/profil", methods=["GET", "POST"])
def profile():
    if not g.user:
        return redirect(url_for("login"))
    if g.user["rol"] not in ("teacher", "student"):
        abort(403)
    uid = g.user["id"]
    if request.method == "POST":
        amal = request.form.get("amal")
        if amal == "rasm":
            fayl = request.files.get("rasm")
            nom = rasm_saqlash(fayl, AVATAR_PAPKA) if fayl and fayl.filename else None
            if not nom:
                flash(_("Faqat JPG, PNG yoki WEBP rasm yuklang."), "xato")
            else:
                run("UPDATE users SET rasm=? WHERE id=?", nom, uid)
                rasm_ochirish(AVATAR_PAPKA, g.user["rasm"])
                flash(_("Rasm saqlandi."), "ok")
        elif amal == "rasm_ochirish":
            run("UPDATE users SET rasm=NULL WHERE id=?", uid)
            rasm_ochirish(AVATAR_PAPKA, g.user["rasm"])
            flash(_("Rasm o'chirildi."), "ok")
        elif amal == "sana":
            sana = request.form.get("tugilgan", "").strip()
            try:
                togri = not sana or date(1920, 1, 1) <= date.fromisoformat(sana) <= date.today()
            except ValueError:
                togri = False
            if not togri:
                flash(_("Tug'ilgan sana noto'g'ri."), "xato")
            else:
                run("UPDATE users SET tugilgan=? WHERE id=?", sana or None, uid)
                flash(_("Saqlandi."), "ok")
        elif not check_password_hash(g.user["parol"], request.form.get("eski", "")):
            flash(_("Joriy parol noto'g'ri."), "xato")
        elif amal == "login":
            yangi = request.form.get("login", "").strip().lower()
            if not re.fullmatch(r"[a-z0-9_.]{4,20}", yangi):
                flash(_("Login 4-20 belgi: lotin harflari, raqam, nuqta yoki _."), "xato")
            elif one("SELECT 1 FROM users WHERE login=? AND id!=?", yangi, uid):
                flash(_("Bu login band. Boshqasini tanlang."), "xato")
            else:
                run("UPDATE users SET login=? WHERE id=?", yangi, uid)
                flash(_("Login o'zgartirildi."), "ok")
        elif amal == "parol":
            yangi = request.form.get("yangi", "")
            if len(yangi) < 6 or yangi == request.form.get("eski"):
                flash(_("Yangi parol kamida 6 belgi va eskisidan farqli bo'lsin."), "xato")
            elif yangi != request.form.get("takror"):
                flash(_("Parollar bir xil emas."), "xato")
            else:
                h = generate_password_hash(yangi)
                run("UPDATE users SET parol=? WHERE id=?", h, uid)
                session["ph"] = h[-16:]
                flash(_("Parol o'zgartirildi."), "ok")
        return redirect(url_for("profile"))
    if g.user["rol"] == "student":
        guruhlar = q("SELECT * FROM groups WHERE id=?", g.user["group_id"])
    else:
        guruhlar = q("""SELECT gr.* FROM groups gr JOIN teacher_groups t ON t.group_id=gr.id
                        WHERE t.teacher_id=? ORDER BY raqam""", uid)
    return render_template("profil.html", guruhlar=guruhlar,
                           bugun=date.today().isoformat())


@app.route("/profil/rasm")
def avatar():
    if not g.user or not g.user["rasm"]:
        abort(404)
    return send_from_directory(AVATAR_PAPKA, g.user["rasm"], max_age=0)


# ---------- Admin ----------
@app.route("/admin")
@rol("admin", "director")
def admin():
    # direktor faqat o'quvchi va o'qituvchilar ro'yxatini boshqaradi
    if g.user["rol"] == "director" and request.args.get("tab") not in ("students", "teachers"):
        abort(403)
    if not request.args:
        return bosh_panel()
    qidiruv = request.args.get("q", "").strip()
    gid = request.args.get("guruh", type=int)
    students = q("""SELECT u.*, gr.raqam, gr.yonalish FROM users u
                    JOIN groups gr ON gr.id=u.group_id WHERE u.rol='student'
                    ORDER BY gr.raqam, u.familiya, u.ism""")
    if gid:
        students = [s for s in students if s["group_id"] == gid]
    if qidiruv:
        k = qidiruv.lower()
        students = [s for s in students
                    if k in f'{s["familiya"]} {s["ism"]} {s["login"]}'.lower()]
    teachers = q("""SELECT u.*, (SELECT group_concat(gr.raqam, ', ') FROM teacher_groups t
                    JOIN groups gr ON gr.id=t.group_id WHERE t.teacher_id=u.id) guruhlar
                    FROM users u WHERE rol='teacher' ORDER BY familiya, ism""")
    groups = q("""SELECT gr.*, (SELECT count(*) FROM users u WHERE u.group_id=gr.id) soni
                  FROM groups gr ORDER BY raqam""")
    directions = q("""SELECT d.*, (SELECT count(*) FROM groups gr
                            WHERE gr.yonalish=d.nom) soni FROM directions d ORDER BY nom""")
    news_list = q("SELECT * FROM news ORDER BY id DESC")
    messages = q("SELECT * FROM messages ORDER BY id DESC")
    panel_stats = {
        "students": len(students),
        "teachers": len(teachers),
        "groups": len(groups),
        "directions": len(directions),
        "news": len(news_list),
    }
    return render_template("admin.html", students=students, teachers=teachers,
                           groups=groups, qidiruv=qidiruv, gid=gid,
                           directions=directions, news_list=news_list,
                           panel_stats=panel_stats, messages=messages,
                           tab=request.args.get("tab", "students"))


@app.post("/admin/yangilik")
@rol("admin")
def news_add():
    sarlavha = " ".join(request.form.get("sarlavha", "").split())
    matn = request.form.get("matn", "").strip()
    sana = request.form.get("sana", "").strip() or date.today().isoformat()
    fayl = request.files.get("rasm")
    rasm = None
    if not sarlavha or not matn:
        flash(_("Yangilik sarlavhasi va matnini kiriting."), "xato")
    elif fayl and fayl.filename and not (rasm := rasm_saqlash(fayl)):
        flash(_("Faqat JPG, PNG yoki WEBP rasm yuklang."), "xato")
    else:
        run("INSERT INTO news(sarlavha, matn, sana, muallif_id, rasm) VALUES(?,?,?,?,?)",
            sarlavha, matn, sana, g.user["id"], rasm)
        flash(_("Yangilik qo'shildi."), "ok")
    return redirect(url_for("admin", tab="news"))


@app.post("/admin/yangilik/<int:nid>/ochirish")
@rol("admin")
def news_delete(nid):
    eski = one("SELECT rasm FROM news WHERE id=?", nid)
    run("DELETE FROM news WHERE id=?", nid)
    if eski and eski["rasm"]:
        try:
            os.remove(os.path.join(RASM_PAPKA, eski["rasm"]))
        except FileNotFoundError:
            pass
    flash(_("Yangilik o'chirildi."), "ok")
    return redirect(url_for("admin", tab="news"))


@app.post("/admin/xabar/<int:mid>/ochirish")
@rol("admin")
def message_delete(mid):
    run("DELETE FROM messages WHERE id=?", mid)
    flash(_("O'chirildi."), "ok")
    return redirect(url_for("admin", tab="messages"))


@app.post("/admin/yonalish")
@rol("admin")
def direction_add():
    nom = " ".join(request.form.get("nom", "").split())
    if not nom:
        flash(_("Yo'nalish nomini kiriting."), "xato")
    elif any(r["nom"].lower() == nom.lower() for r in q("SELECT nom FROM directions")):
        flash(_("Bunday yo'nalish allaqachon bor."), "xato")
    else:
        run("INSERT INTO directions(nom) VALUES(?)", nom)
        flash(_("Yo'nalish qo'shildi: {n}").format(n=nom), "ok")
    return redirect(url_for("admin", tab="directions"))


@app.post("/admin/yonalish/<int:did>/ochirish")
@rol("admin")
def direction_delete(did):
    if one("""SELECT 1 FROM groups gr JOIN directions d ON d.nom=gr.yonalish
              WHERE d.id=?""", did):
        flash(_("Bu yo'nalishda guruhlar bor, o'chirib bo'lmaydi."), "xato")
    else:
        run("DELETE FROM directions WHERE id=?", did)
        flash(_("Yo'nalish o'chirildi."), "ok")
    return redirect(url_for("admin", tab="directions"))


@app.post("/admin/guruh")
@rol("admin")
def group_add():
    raqam = request.form.get("raqam", "").strip()
    yonalish = request.form.get("yonalish", "").strip()
    if not raqam or not yonalish:
        flash(_("Guruh raqamini kiriting va yo'nalishni tanlang."), "xato")
    elif not one("SELECT 1 FROM directions WHERE nom=?", yonalish):
        flash(_("Yo'nalishni ro'yxatdan tanlang."), "xato")
    elif one("SELECT 1 FROM groups WHERE raqam=?", raqam):
        flash(_("Bunday guruh allaqachon bor."), "xato")
    else:
        run("INSERT INTO groups(raqam,yonalish) VALUES(?,?)", raqam, yonalish)
        flash(_("{n}-guruh qo'shildi.").format(n=raqam), "ok")
    return redirect(url_for("admin", tab="groups"))


@app.post("/admin/guruh/<int:gid>/ochirish")
@rol("admin")
def group_delete(gid):
    if one("SELECT 1 FROM users WHERE group_id=?", gid):
        flash(_("Guruhda o'quvchilar bor. Avval ularni ko'chiring yoki o'chiring."), "xato")
    else:
        run("DELETE FROM groups WHERE id=?", gid)
        flash(_("Guruh o'chirildi."), "ok")
    return redirect(url_for("admin", tab="groups"))


@app.route("/admin/<any(student,teacher):turi>/yangi", methods=["GET", "POST"])
@app.route("/admin/<any(student,teacher):turi>/<int:uid>", methods=["GET", "POST"])
@rol("admin", "director")
def user_form(turi, uid=None):
    user = one("SELECT * FROM users WHERE id=? AND rol=?", uid, turi) if uid else None
    if uid and not user:
        abort(404)
    groups = q("SELECT * FROM groups ORDER BY raqam")
    tanlangan = [r["group_id"] for r in
                 q("SELECT group_id FROM teacher_groups WHERE teacher_id=?", uid)]
    tab = turi + "s"
    if request.method == "POST":
        ism = request.form.get("ism", "").strip()
        familiya = request.form.get("familiya", "").strip()
        fan = request.form.get("fan", "").strip() if turi == "teacher" else None
        ids = {r["id"] for r in groups}
        gids = [i for i in request.form.getlist("guruh", type=int) if i in ids]
        group_id = gids[0] if turi == "student" and gids else None
        if not ism or not familiya or not gids or (turi == "teacher" and not fan):
            flash(_("Barcha maydonlarni to'ldiring va guruhni tanlang."), "xato")
        else:
            if user:
                run("UPDATE users SET ism=?, familiya=?, fan=?, group_id=? WHERE id=?",
                    ism, familiya, fan, group_id, uid)
                flash(_("Saqlandi."), "ok")
            else:
                login_, p = yangi_login("t" if turi == "teacher" else "s"), yangi_parol()
                uid = run("""INSERT INTO users(login,parol,rol,ism,familiya,fan,group_id)
                             VALUES(?,?,?,?,?,?,?)""", login_, generate_password_hash(p),
                          turi, ism, familiya, fan, group_id).lastrowid
                flash(_("{f} {i} qo'shildi. Login: {l}  Parol: {p}  (yozib oling, parol qayta ko'rsatilmaydi)")
                      .format(f=familiya, i=ism, l=login_, p=p), "muhim")
            if turi == "teacher":
                run("DELETE FROM teacher_groups WHERE teacher_id=?", uid)
                for i in gids:
                    run("INSERT INTO teacher_groups VALUES(?,?)", uid, i)
            return redirect(url_for("admin", tab=tab))
    if user and turi == "student":
        tanlangan = [user["group_id"]]
    return render_template("user_form.html", turi=turi, user=user, groups=groups,
                           tanlangan=tanlangan, tab=tab)


@app.post("/admin/user/<int:uid>/<any(parol,ochirish):amal>")
@rol("admin", "director")
def user_action(uid, amal):
    user = one("SELECT * FROM users WHERE id=? AND rol IN ('teacher','student')", uid)
    if not user:
        abort(404)
    if amal == "parol":
        p = yangi_parol()
        run("UPDATE users SET parol=?, almashtirsin=1 WHERE id=?",
            generate_password_hash(p), uid)
        flash(_("{f} {i}. Login: {l}  Yangi parol: {p}").format(
            f=user["familiya"], i=user["ism"], l=user["login"], p=p), "muhim")
    else:
        run("DELETE FROM users WHERE id=?", uid)
        rasm_ochirish(AVATAR_PAPKA, user["rasm"])
        flash(_("O'chirildi."), "ok")
    return redirect(url_for("admin", tab=user["rol"] + "s"))


# ---------- Jurnal (o'qituvchi) ----------
def oy_tanlash():
    bugun = date.today()
    try:
        yil, oy = map(int, request.args.get("oy", "").split("-"))
        date(yil, oy, 1)
        if not 2000 <= yil <= 2100:
            raise ValueError
    except ValueError:
        yil, oy = bugun.year, bugun.month
    oldingi = (yil - (oy == 1), 12 if oy == 1 else oy - 1)
    keyingi = (yil + (oy == 12), 1 if oy == 12 else oy + 1)
    return {"yil": yil, "oy": oy, "nom": f"{_(OYLAR[oy - 1])} {yil}",
            "key": f"{yil}-{oy:02d}",
            "oldingi": "%d-%02d" % oldingi, "keyingi": "%d-%02d" % keyingi}


def ortacha(baholar):
    sonlar = [int(b) for b in baholar if b != "N"]
    return round(sum(sonlar) / len(sonlar), 2) if sonlar else None


@app.route("/oqituvchi/baholar")
@rol("teacher")
def grade_groups():
    groups = q("""SELECT gr.*, (SELECT count(*) FROM users u WHERE u.group_id=gr.id) soni
                  FROM groups gr JOIN teacher_groups t ON t.group_id=gr.id
                  WHERE t.teacher_id=? ORDER BY raqam""", g.user["id"])
    return render_template("teacher.html", groups=groups)


@app.route("/oqituvchi/jurnal/<int:gid>", methods=["GET", "POST"])
@rol("teacher")
def journal(gid):
    group = one("""SELECT gr.* FROM groups gr JOIN teacher_groups t ON t.group_id=gr.id
                   WHERE gr.id=? AND t.teacher_id=?""", gid, g.user["id"])
    if not group:
        abort(403)
    fan, oy, bugun = g.user["fan"], oy_tanlash(), date.today()
    oxirgi = calendar.monthrange(oy["yil"], oy["oy"])[1]
    students = q("SELECT * FROM users WHERE group_id=? ORDER BY familiya, ism", gid)
    kunlar = []
    for d in range(1, oxirgi + 1):
        sana = date(oy["yil"], oy["oy"], d)
        if sana.weekday() != 6:  # yakshanba yo'q
            kunlar.append({"d": d, "iso": sana.isoformat(), "hafta": _(KUNLAR[sana.weekday()]),
                           "kelajak": sana > bugun, "bugun": sana == bugun})

    if request.method == "POST":
        ruxsat = {k["iso"] for k in kunlar if not k["kelajak"]}
        oquvchilar = {s["id"] for s in students}
        soni = xato = 0
        for nom, qiymat in request.form.items():
            if not nom.startswith("b_"):
                continue
            try:
                _prefiks, sid, sana = nom.split("_")
                sid = int(sid)
            except ValueError:
                continue
            if sid not in oquvchilar or sana not in ruxsat:
                continue
            b = qiymat.strip().upper()
            eski = one("SELECT baho FROM grades WHERE student_id=? AND fan=? AND sana=?",
                       sid, fan, sana)
            if b == (eski["baho"] if eski else ""):
                continue
            if not b:
                db().execute("DELETE FROM grades WHERE student_id=? AND fan=? AND sana=?",
                             (sid, fan, sana))
            elif b in BELGILAR:
                db().execute("""INSERT INTO grades(student_id,teacher_id,fan,sana,baho)
                    VALUES(?,?,?,?,?) ON CONFLICT(student_id,fan,sana)
                    DO UPDATE SET baho=excluded.baho, teacher_id=excluded.teacher_id""",
                             (sid, g.user["id"], fan, sana, b))
            else:
                xato += 1
                continue
            soni += 1
        db().commit()
        flash(_("Saqlandi: {n} ta o'zgarish.").format(n=soni), "ok")
        if xato:
            flash(_("{n} ta katak saqlanmadi. Faqat 2, 3, 4, 5 yoki N yoziladi.").format(n=xato), "xato")
        return redirect(url_for("journal", gid=gid, oy=oy["key"]))

    baholar = {}
    for r in q("""SELECT gr.* FROM grades gr JOIN users u ON u.id=gr.student_id
                  WHERE u.group_id=? AND gr.fan=? AND gr.sana LIKE ?""",
               gid, fan, oy["key"] + "%"):
        baholar.setdefault(r["student_id"], {})[r["sana"]] = r["baho"]
    ort = {s["id"]: ortacha(baholar.get(s["id"], {}).values()) for s in students}
    return render_template("journal.html", group=group, students=students, kunlar=kunlar,
                           baholar=baholar, ort=ort, oy=oy)


# ---------- O'quvchi ----------
@app.route("/oquvchi/fanlar")
@rol("student")
def subjects():
    oy = oy_tanlash()
    group = one("SELECT * FROM groups WHERE id=?", g.user["group_id"])
    rows = q("SELECT * FROM grades WHERE student_id=? AND sana LIKE ? ORDER BY sana",
             g.user["id"], oy["key"] + "%")
    oqituvchilar = {}
    for t in q("""SELECT u.* FROM users u JOIN teacher_groups t ON t.teacher_id=u.id
                  WHERE t.group_id=? ORDER BY fan""", g.user["group_id"]):
        oqituvchilar.setdefault(t["fan"], []).append(f'{t["familiya"]} {t["ism"]}')
    fanlar = []
    for fan in sorted(set(oqituvchilar) | {r["fan"] for r in rows}):
        b = [r for r in rows if r["fan"] == fan]
        fanlar.append({"nom": fan, "oqituvchi": ", ".join(oqituvchilar.get(fan, [])),
                       "baholar": [(r["baho"], int(r["sana"][8:])) for r in b],
                       "ort": ortacha(r["baho"] for r in b)})
    return render_template("student.html", group=group, fanlar=fanlar, oy=oy,
                           umumiy=ortacha(r["baho"] for r in rows),
                           soni=sum(r["baho"] != "N" for r in rows),
                           nb=sum(r["baho"] == "N" for r in rows))


jadval.register(app, q, one, db, rol)
kabinet.register(app, q, one, run, rol, ortacha)
oqituvchi.register(app, q, one, db, run, rol, ortacha)
direktor.register(app, q, one, rol, ortacha)
ems.register(app, q, one, run, rol)
ems.tayyorlash(DB_PATH)
bosh_panel = admin_panel.register(app, q, one, db, run, rol, ortacha, yangi_login, yangi_parol, ALOQA)


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    print(f"Sayt manzili: http://127.0.0.1:{port}", flush=True)
    try:
        from waitress import serve
        serve(app, host="0.0.0.0", port=port)
    except ImportError:
        app.run(host="0.0.0.0", port=port)