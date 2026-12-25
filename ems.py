"""Uy vazifalari, bildirishnomalar, o'qituvchilar haqida ma'lumot va o'qituvchi fanlari."""
import json
import os
import sqlite3
from datetime import date

from flask import abort, flash, g, redirect, render_template, request, url_for

from jadval import KUNLAR
from tarjima import _

SCHEMA = """
CREATE TABLE IF NOT EXISTS homework(
  id INTEGER PRIMARY KEY,
  teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
  fan TEXT NOT NULL, sarlavha TEXT NOT NULL, matn TEXT NOT NULL,
  muddat TEXT NOT NULL,
  sana TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS seen(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  holat TEXT NOT NULL);
"""


def tayyorlash(yol):
    """Server app.run'siz ishga tushsa ham yangi jadvallar bo'lsin."""
    if not os.path.exists(yol):
        return
    con = sqlite3.connect(yol)
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone():
            con.executescript(SCHEMA)
    finally:
        con.close()


def register(app, q, one, run, rol):
    def voqealar(u):
        """Foydalanuvchiga tegishli so'nggi voqealar (yangisi tepada)."""
        v = []

        def qosh(tur, ident, belgi, sarlavha, izoh, sana, havola):
            v.append({"tur": tur, "id": ident, "belgi": belgi, "sarlavha": sarlavha,
                      "izoh": izoh, "sana": sana, "havola": havola})

        if u["rol"] == "student":
            for r in q("SELECT * FROM homework WHERE group_id=? ORDER BY id DESC LIMIT 20", u["group_id"]):
                qosh("vazifa", r["id"], "book", _("Yangi uy vazifasi"), f'{r["fan"]}: {r["sarlavha"]}',
                     r["sana"][:10], url_for("my_homework"))
            for r in q("SELECT * FROM elonlar WHERE group_id=? ORDER BY id DESC LIMIT 20", u["group_id"]):
                qosh("elon", r["id"], "bullhorn", _("E'lon"), r["sarlavha"], r["sana"], url_for("announcements"))
            for r in q("SELECT * FROM grades WHERE student_id=? ORDER BY id DESC LIMIT 20", u["id"]):
                nom = _("Darsga kelmagan") if r["baho"] == "N" else _("Yangi baho") + ": " + r["baho"]
                qosh("baho", r["id"], "star", nom, r["fan"], r["sana"], url_for("subjects"))
            xatlar = q("""SELECT count(*) n FROM chats WHERE student_id=? AND oquvchidan=0
                          AND oqildi=0""", u["id"])[0]["n"]
        else:
            egasi = None if u["rol"] == "admin" else u["id"]
            xatlar = 0 if u["rol"] == "director" else q(
                "SELECT count(*) n FROM chats WHERE xodim_id IS ? AND oquvchidan=1 AND oqildi=0",
                egasi)[0]["n"]
        if u["rol"] == "admin":
            for r in q("SELECT * FROM messages ORDER BY id DESC LIMIT 20"):
                qosh("xat", r["id"], "envelope", _("Saytdan kelgan xabar"), r["ism"], r["sana"][:10],
                     url_for("admin", tab="messages"))
        for r in q("SELECT * FROM news ORDER BY id DESC LIMIT 10"):
            qosh("yangilik", r["id"], "newspaper", _("Yangilik"), r["sarlavha"], r["sana"],
                 url_for("news_detail", nid=r["id"]))
        v.sort(key=lambda x: (x["sana"], x["id"]), reverse=True)
        return v, xatlar

    def korilgan(uid):
        r = one("SELECT holat FROM seen WHERE user_id=?", uid)
        return json.loads(r["holat"]) if r else {}

    def hisob():
        u = g.get("user")
        if not u or u["almashtirsin"]:
            return {"bildirishnoma": 0}
        v, xatlar = voqealar(u)
        oxirgi = korilgan(u["id"])
        return {"bildirishnoma": xatlar + sum(x["id"] > oxirgi.get(x["tur"], 0) for x in v)}

    app.context_processor(hisob)

    @app.route("/bildirishnomalar")
    def notifications():
        u = g.user
        if not u:
            return redirect(url_for("login"))
        v, xatlar = voqealar(u)
        oxirgi = korilgan(u["id"])
        for x in v:
            x["yangi"] = x["id"] > oxirgi.get(x["tur"], 0)
        for x in v:
            oxirgi[x["tur"]] = max(oxirgi.get(x["tur"], 0), x["id"])
        run("INSERT OR REPLACE INTO seen VALUES(?,?)", u["id"], json.dumps(oxirgi))
        g.korildi = True
        return render_template("bildirishnoma.html", voqealar=v, xatlar=xatlar, bildirishnoma=xatlar)

    def guruhlarim():
        return q("""SELECT gr.*, (SELECT count(*) FROM users u WHERE u.group_id=gr.id) soni
                    FROM groups gr JOIN teacher_groups t ON t.group_id=gr.id
                    WHERE t.teacher_id=? ORDER BY raqam""", g.user["id"])

    @app.route("/oqituvchi/vazifalar", methods=["GET", "POST"])
    @rol("teacher")
    def homework_admin():
        groups = guruhlarim()
        if request.method == "POST":
            gid = request.form.get("guruh", type=int)
            if gid not in {x["id"] for x in groups}:
                abort(403)
            sarlavha = " ".join(request.form.get("sarlavha", "").split())
            matn = request.form.get("matn", "").strip()
            try:
                muddat = date.fromisoformat(request.form.get("muddat", ""))
            except ValueError:
                muddat = None
            if (not sarlavha or not matn or len(sarlavha) > 150 or len(matn) > 3000
                    or not muddat or muddat < date.today()):
                flash(_("Sarlavha, matn va bugundan kech bo'lmagan muddatni kiriting."), "xato")
            else:
                run("""INSERT INTO homework(teacher_id,group_id,fan,sarlavha,matn,muddat)
                       VALUES(?,?,?,?,?,?)""", g.user["id"], gid, g.user["fan"], sarlavha, matn,
                    muddat.isoformat())
                flash(_("Uy vazifasi berildi."), "ok")
            return redirect(url_for("homework_admin"))
        vazifalar = q("""SELECT h.*, gr.raqam FROM homework h JOIN groups gr ON gr.id=h.group_id
                         WHERE h.teacher_id=? ORDER BY h.id DESC LIMIT 100""", g.user["id"])
        return render_template("ustoz_vazifa.html", groups=groups, vazifalar=vazifalar,
                               bugun=date.today().isoformat())

    @app.post("/oqituvchi/vazifa/<int:vid>/ochirish")
    @rol("teacher")
    def homework_delete(vid):
        run("DELETE FROM homework WHERE id=? AND teacher_id=?", vid, g.user["id"])
        flash(_("O'chirildi."), "ok")
        return redirect(url_for("homework_admin"))

    @app.route("/oquvchi/vazifalar")
    @rol("student")
    def my_homework():
        rows = q("""SELECT h.*, u.familiya, u.ism FROM homework h JOIN users u ON u.id=h.teacher_id
                    WHERE h.group_id=? ORDER BY h.muddat, h.id""", g.user["group_id"])
        bugun = date.today().isoformat()
        return render_template("vazifalar.html",
                               faol=[r for r in rows if r["muddat"] >= bugun],
                               eski=[r for r in reversed(rows) if r["muddat"] < bugun][:30])

    @app.route("/oquvchi/oqituvchilar")
    @rol("student")
    def my_teachers():
        ustozlar = []
        for t in q("""SELECT u.id, u.ism, u.familiya, u.fan FROM users u
                      JOIN teacher_groups tg ON tg.teacher_id=u.id
                      WHERE tg.group_id=? AND u.rol='teacher' ORDER BY u.familiya, u.ism""",
                   g.user["group_id"]):
            kunlar = [r["kun"] for r in q(
                "SELECT DISTINCT kun FROM lessons WHERE group_id=? AND fan=? ORDER BY kun",
                g.user["group_id"], t["fan"])]
            ustozlar.append({"t": t, "kunlar": [KUNLAR[k - 1] for k in kunlar]})
        return render_template("oqituvchilar.html", ustozlar=ustozlar)

    @app.route("/oqituvchi/fanlar")
    @rol("teacher")
    def my_subjects():
        fan = g.user["fan"]
        guruhlar = []
        for x in guruhlarim():
            r = one("""SELECT avg(CASE WHEN gr.baho!='N' THEN CAST(gr.baho AS INTEGER) END) ort,
                       sum(gr.baho!='N') soni, sum(gr.baho='N') nb
                       FROM grades gr JOIN users u ON u.id=gr.student_id
                       WHERE u.group_id=? AND gr.fan=?""", x["id"], fan)
            dars = one("SELECT count(*) n FROM lessons WHERE group_id=? AND fan=?", x["id"], fan)["n"]
            vazifa = one("SELECT count(*) n FROM homework WHERE group_id=? AND teacher_id=?",
                         x["id"], g.user["id"])["n"]
            guruhlar.append({"g": x, "ort": round(r["ort"], 2) if r["ort"] else None,
                             "soni": r["soni"] or 0, "nb": r["nb"] or 0, "dars": dars, "vazifa": vazifa})
        return render_template("ustoz_fanlar.html", fan=fan, guruhlar=guruhlar)
