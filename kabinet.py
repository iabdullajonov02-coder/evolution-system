"""O'quvchi kabineti (bosh sahifa, davomat, e'lonlar) va yozishmalar."""
import calendar
from datetime import date

from flask import abort, flash, g, redirect, render_template, request, url_for

from tarjima import _

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  xodim_id INTEGER REFERENCES users(id) ON DELETE CASCADE,  -- NULL = rahbariyat
  oquvchidan INTEGER NOT NULL,
  matn TEXT NOT NULL,
  oqildi INTEGER NOT NULL DEFAULT 0,
  sana TEXT NOT NULL DEFAULT (datetime('now','localtime')));
"""


def register(app, q, one, run, rol, ortacha):
    def oqilmagan():
        u = g.get("user")
        if not u or u["almashtirsin"]:
            return {"yangi_xabar": 0}
        if u["rol"] == "student":
            r = one("SELECT count(*) n FROM chats WHERE student_id=? AND oquvchidan=0 AND oqildi=0", u["id"])
        else:
            r = one("SELECT count(*) n FROM chats WHERE xodim_id IS ? AND oquvchidan=1 AND oqildi=0",
                    None if u["rol"] == "admin" else u["id"])
        return {"yangi_xabar": r["n"]}

    app.context_processor(oqilmagan)

    @app.route("/oquvchi")
    @rol("student")
    def student():
        uid, gid, bugun = g.user["id"], g.user["group_id"], date.today()
        baholar = q("SELECT * FROM grades WHERE student_id=? ORDER BY sana DESC, id DESC", uid)
        darslar = q("""SELECT l.*, t.boshi, t.oxiri FROM lessons l JOIN lesson_times t ON t.juft=l.juft
                       WHERE l.group_id=? AND l.kun=? AND l.fan!='' ORDER BY l.juft""",
                    gid, bugun.isoweekday())
        fanlar = []
        for fan in sorted({r["fan"] for r in baholar}):
            ort = ortacha(r["baho"] for r in baholar if r["fan"] == fan)
            if ort is not None:
                fanlar.append((fan, ort))
        return render_template(
            "kabinet.html", bugun=bugun, taqvim=calendar.monthcalendar(bugun.year, bugun.month),
            vazifalar=q("""SELECT * FROM homework WHERE group_id=? AND muddat>=?
                           ORDER BY muddat, id LIMIT 4""", gid, bugun.isoformat()),
            group=one("SELECT * FROM groups WHERE id=?", gid),
            umumiy=ortacha(r["baho"] for r in baholar),
            soni=sum(r["baho"] != "N" for r in baholar),
            nb=sum(r["baho"] == "N" and r["sana"][:7] == bugun.isoformat()[:7] for r in baholar),
            ustoz_elonlari=q("""SELECT e.*, u.familiya, u.ism FROM elonlar e JOIN users u ON u.id=e.teacher_id
                         WHERE e.group_id=? ORDER BY e.id DESC LIMIT 3""", g.user["group_id"]),
            songgi=[r for r in baholar if r["baho"] != "N"][:5], fanlar=fanlar, darslar=darslar,
            elonlar=q("SELECT * FROM news ORDER BY sana DESC, id DESC LIMIT 3"))

    @app.route("/oquvchi/davomat")
    @rol("student")
    def attendance():
        rows = q("SELECT * FROM grades WHERE student_id=? AND baho='N' ORDER BY sana DESC", g.user["id"])
        bugun = date.today()
        oylar = []
        for i in range(5, -1, -1):  # oxirgi 6 oy
            y, m = divmod(bugun.year * 12 + bugun.month - 1 - i, 12)
            kalit = f"{y}-{m + 1:02d}"
            oylar.append({"oy": m + 1, "soni": sum(r["sana"].startswith(kalit) for r in rows)})
        fanlar = {}
        for r in rows:
            fanlar[r["fan"]] = fanlar.get(r["fan"], 0) + 1
        nomlar = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
                  "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
        return render_template("davomat.html", rows=rows, oylar=oylar, nomlar=nomlar,
                               eng=max([o["soni"] for o in oylar] + [1]),
                               fanlar=sorted(fanlar.items(), key=lambda x: -x[1]))

    @app.route("/oquvchi/elonlar")
    @rol("student")
    def announcements():
        return render_template("elonlar.html", ustoz_elonlari=q("""SELECT e.*, u.familiya, u.ism FROM elonlar e JOIN users u ON u.id=e.teacher_id
                         WHERE e.group_id=? ORDER BY e.id DESC LIMIT 100""", g.user["group_id"]),
                               news_list=q("SELECT * FROM news ORDER BY sana DESC, id DESC"))

    @app.route("/xabarlar", methods=["GET", "POST"])
    def chat():
        u = g.user
        if not u:
            return redirect(url_for("login"))
        if u["rol"] == "director":
            abort(403)
        kim = request.args.get("kim", type=int)
        if u["rol"] == "student":
            odamlar = [{"id": 0, "nom": _("Rahbariyat"), "izoh": ""}]
            odamlar += [{"id": t["id"], "nom": f'{t["familiya"]} {t["ism"]}', "izoh": t["fan"]}
                        for t in q("""SELECT u.* FROM users u JOIN teacher_groups t ON t.teacher_id=u.id
                                      WHERE t.group_id=? ORDER BY familiya, ism""", u["group_id"])]
        else:
            if u["rol"] == "teacher":
                rows = q("""SELECT u.*, gr.raqam FROM users u JOIN groups gr ON gr.id=u.group_id
                            JOIN teacher_groups t ON t.group_id=u.group_id
                            WHERE u.rol='student' AND t.teacher_id=? ORDER BY familiya, ism""", u["id"])
            else:
                rows = q("""SELECT u.*, gr.raqam FROM users u JOIN groups gr ON gr.id=u.group_id
                            WHERE u.rol='student' ORDER BY familiya, ism""")
            odamlar = [{"id": s["id"], "nom": f'{s["familiya"]} {s["ism"]}', "izoh": s["raqam"]} for s in rows]
        tanlangan = next((o for o in odamlar if o["id"] == kim), None)
        if kim is not None and not tanlangan:
            abort(403)  # begona odam bilan yozishib bo'lmaydi

        def juftlik(odam):  # (o'quvchi, xodim)
            if u["rol"] == "student":
                return u["id"], odam["id"] or None
            return odam["id"], None if u["rol"] == "admin" else u["id"]

        men_oquvchi = int(u["rol"] == "student")
        if request.method == "POST" and tanlangan:
            matn = request.form.get("matn", "").strip()
            if not matn or len(matn) > 1000:
                flash(_("Xabar bo'sh yoki juda uzun."), "xato")
            else:
                run("INSERT INTO chats(student_id,xodim_id,oquvchidan,matn) VALUES(?,?,?,?)",
                    *juftlik(tanlangan), men_oquvchi, matn)
            return redirect(url_for("chat", kim=tanlangan["id"]))
        xabarlar = []
        if tanlangan:
            run("UPDATE chats SET oqildi=1 WHERE student_id=? AND xodim_id IS ? AND oquvchidan=?",
                *juftlik(tanlangan), 1 - men_oquvchi)
            xabarlar = q("SELECT * FROM chats WHERE student_id=? AND xodim_id IS ? ORDER BY id",
                         *juftlik(tanlangan))
        for o in odamlar:
            r = one("""SELECT max(id) oxirgi, sum(oqildi=0 AND oquvchidan=?) yangi FROM chats
                       WHERE student_id=? AND xodim_id IS ?""", 1 - men_oquvchi, *juftlik(o))
            o["oxirgi"], o["yangi"] = r["oxirgi"] or 0, r["yangi"] or 0
        odamlar.sort(key=lambda o: -o["oxirgi"])  # oxirgi yozishmalar tepada
        return render_template("xabarlar.html", odamlar=odamlar, tanlangan=tanlangan,
                               xabarlar=xabarlar, men=men_oquvchi)
