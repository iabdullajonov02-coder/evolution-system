"""Administrator paneli: nazorat, fanlar, foydalanuvchilar, sozlamalar."""
import io
import os
import sqlite3
import tempfile
from datetime import date

from flask import abort, flash, g, redirect, render_template, request, send_file, url_for
from werkzeug.security import generate_password_hash

from tarjima import _

SCHEMA = """
CREATE TABLE IF NOT EXISTS subjects(id INTEGER PRIMARY KEY, nom TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS settings(kalit TEXT PRIMARY KEY, qiymat TEXT NOT NULL);
"""


def aloqa_malumot(q, standart):
    """Aloqa ma'lumotlari: sozlamalarda kiritilgani ustun turadi."""
    natija = dict(standart)
    natija.update({r["kalit"]: r["qiymat"] for r in q("SELECT * FROM settings") if r["kalit"] in standart})
    return natija


def register(app, q, one, db, run, rol, ortacha, yangi_login, yangi_parol, standart_aloqa):
    app.jinja_env.globals["fan_royxati"] = lambda: [r["nom"] for r in q("SELECT nom FROM subjects ORDER BY nom")]

    def dashboard():
        bugun = date.today()
        oy = bugun.isoformat()[:7]
        sana = {r["rol"]: r["n"] for r in q("SELECT rol, count(*) n FROM users GROUP BY rol")}
        guruhlar = []
        for x in q("SELECT * FROM groups ORDER BY raqam"):
            rows = q("""SELECT gr.baho, gr.sana FROM grades gr JOIN users u ON u.id=gr.student_id
                        WHERE u.group_id=?""", x["id"])
            guruhlar.append((x["raqam"], ortacha(r["baho"] for r in rows),
                             sum(r["baho"] == "N" and r["sana"].startswith(oy) for r in rows)))
        nomlar = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
                  "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
        faoliyat = []
        for i in range(5, -1, -1):
            y, m = divmod(bugun.year * 12 + bugun.month - 1 - i, 12)
            n = one("SELECT count(*) n FROM grades WHERE substr(sana,1,7)=?", f"{y}-{m + 1:02d}")["n"]
            faoliyat.append((_(nomlar[m]), n))
        return render_template(
            "admin_bosh.html", faoliyat=faoliyat, sana=sana, guruhlar=guruhlar,
            guruh_soni=len(guruhlar), eng_nb=max([x[2] for x in guruhlar] + [1]),
            songgi=q("""SELECT gr.*, u.familiya, u.ism FROM grades gr JOIN users u ON u.id=gr.student_id
                        ORDER BY gr.id DESC LIMIT 6"""),
            darslar=q("""SELECT l.*, t.boshi, t.oxiri, gr.raqam FROM lessons l
                         JOIN lesson_times t ON t.juft=l.juft JOIN groups gr ON gr.id=l.group_id
                         WHERE l.kun=? AND l.fan!='' ORDER BY l.juft, gr.raqam""", bugun.isoweekday()),
            xatlar=q("SELECT * FROM messages ORDER BY id DESC LIMIT 4"))

    @app.route("/admin/nazorat")
    @rol("admin")
    def control():
        groups = q("SELECT * FROM groups ORDER BY raqam")
        gid = request.args.get("guruh", type=int) or (groups[0]["id"] if groups else None)
        oy = request.args.get("oy", "") or date.today().isoformat()[:7]
        try:
            date.fromisoformat(oy + "-01")
        except ValueError:
            oy = date.today().isoformat()[:7]
        rows = q("""SELECT gr.* FROM grades gr JOIN users u ON u.id=gr.student_id
                    WHERE u.group_id=? AND substr(gr.sana,1,7)=?""", gid, oy)
        natija = []
        for s in q("SELECT * FROM users WHERE group_id=? ORDER BY familiya, ism", gid):
            b = [r["baho"] for r in rows if r["student_id"] == s["id"]]
            natija.append((s, ortacha(b), sum(x != "N" for x in b), b.count("N")))
        ustozlar = [(t, sum(r["fan"] == t["fan"] for r in rows)) for t in q(
            """SELECT u.* FROM users u JOIN teacher_groups t ON t.teacher_id=u.id
               WHERE t.group_id=? ORDER BY fan""", gid)]
        return render_template("admin_nazorat.html", groups=groups, gid=gid, oy=oy,
                               natija=natija, ustozlar=ustozlar)

    @app.route("/admin/fanlar", methods=["GET", "POST"])
    @rol("admin")
    def subjects_admin():
        run("""INSERT OR IGNORE INTO subjects(nom)
               SELECT fan FROM users WHERE fan IS NOT NULL AND fan!=''
               UNION SELECT fan FROM lessons WHERE fan!=''""")

        def band(nom):
            return any(one(f"SELECT 1 FROM {t} WHERE fan=?", nom) for t in ("users", "lessons", "grades"))

        if request.method == "POST":
            amal = request.form.get("amal")
            nom = " ".join(request.form.get("nom", "").split())[:150]
            eski = one("SELECT * FROM subjects WHERE id=?", request.form.get("id", type=int))
            bor = any(r["nom"].lower() == nom.lower() and not (eski and r["id"] == eski["id"])
                      for r in q("SELECT * FROM subjects"))
            if amal == "ochirish" and eski:
                if band(eski["nom"]):
                    flash(_("Bu fan ishlatilmoqda, o'chirib bo'lmaydi."), "xato")
                else:
                    run("DELETE FROM subjects WHERE id=?", eski["id"])
                    flash(_("O'chirildi."), "ok")
            elif not nom or bor or (eski and nom != eski["nom"] and band(nom)):
                flash(_("Fan nomi bo'sh yoki bunday fan bor."), "xato")
            elif amal == "nomlash" and eski:
                for t in ("users", "lessons", "grades"):
                    db().execute(f"UPDATE {t} SET fan=? WHERE fan=?", (nom, eski["nom"]))
                db().execute("UPDATE subjects SET nom=? WHERE id=?", (nom, eski["id"]))
                db().commit()
                flash(_("Saqlandi."), "ok")
            elif amal == "qoshish":
                run("INSERT INTO subjects(nom) VALUES(?)", nom)
                flash(_("Saqlandi."), "ok")
            return redirect(url_for("subjects_admin"))
        fanlar = q("""SELECT s.*, (SELECT count(*) FROM users u WHERE u.fan=s.nom) ustoz,
                      (SELECT count(*) FROM lessons l WHERE l.fan=s.nom) dars FROM subjects s ORDER BY nom""")
        return render_template("admin_fanlar.html", fanlar=fanlar,
                               groups=q("SELECT * FROM groups ORDER BY raqam"))

    @app.route("/admin/foydalanuvchilar", methods=["GET", "POST"])
    @rol("admin")
    def users_admin():
        if request.method == "POST":
            amal = request.form.get("amal")
            if amal == "yangi_admin":
                ism = request.form.get("ism", "").strip()[:80]
                familiya = request.form.get("familiya", "").strip()[:80]
                if not ism or not familiya:
                    flash(_("Barcha maydonlarni to'ldiring va guruhni tanlang."), "xato")
                else:
                    yangi_rol = "director" if request.form.get("rol") == "director" else "admin"
                    login_, p = yangi_login("d" if yangi_rol == "director" else "a"), yangi_parol()
                    run("INSERT INTO users(login,parol,rol,ism,familiya) VALUES(?,?,?,?,?)",
                        login_, generate_password_hash(p), yangi_rol, ism, familiya)
                    flash(_("{f} {i} qo'shildi. Login: {l}  Parol: {p}  (yozib oling, parol qayta ko'rsatilmaydi)")
                          .format(f=familiya, i=ism, l=login_, p=p), "muhim")
            else:
                u = one("SELECT * FROM users WHERE id=?", request.form.get("id", type=int))
                if not u or u["id"] == g.user["id"]:
                    abort(400)  # o'zini bloklash yoki o'chirish mumkin emas
                if amal == "blok":
                    run("UPDATE users SET faol=1-faol WHERE id=?", u["id"])
                    flash(_("Saqlandi."), "ok")
                elif amal == "parol":
                    p = yangi_parol()
                    run("UPDATE users SET parol=?, almashtirsin=1 WHERE id=?", generate_password_hash(p), u["id"])
                    flash(_("{f} {i}. Login: {l}  Yangi parol: {p}").format(
                        f=u["familiya"], i=u["ism"], l=u["login"], p=p), "muhim")
                elif amal == "admin_ochirish" and u["rol"] in ("admin", "director"):
                    run("DELETE FROM users WHERE id=?", u["id"])
                    flash(_("O'chirildi."), "ok")
            return redirect(url_for("users_admin"))
        users = q("SELECT * FROM users ORDER BY rol, familiya, ism")
        return render_template("admin_users.html", users=users)

    @app.route("/admin/sozlamalar", methods=["GET", "POST"])
    @rol("admin")
    def settings_admin():
        if request.method == "POST":
            for kalit in standart_aloqa:
                qiymat = " ".join(request.form.get(kalit, "").split())[:200]
                if qiymat:
                    run("INSERT OR REPLACE INTO settings VALUES(?,?)", kalit, qiymat)
                else:
                    run("DELETE FROM settings WHERE kalit=?", kalit)
            flash(_("Saqlandi."), "ok")
            return redirect(url_for("settings_admin"))
        return render_template("admin_sozlama.html", aloqa=aloqa_malumot(q, standart_aloqa))

    @app.post("/admin/zaxira")
    @rol("admin")
    def backup():
        with tempfile.TemporaryDirectory() as papka:
            yol = os.path.join(papka, "zaxira.db")
            nusxa = sqlite3.connect(yol)
            db().backup(nusxa)
            nusxa.close()
            with open(yol, "rb") as f:
                baytlar = f.read()
        return send_file(io.BytesIO(baytlar), as_attachment=True,
                         download_name=f"kundalik-{date.today()}.db")

    return dashboard
