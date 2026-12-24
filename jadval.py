"""Dars jadvali: o'quvchi ko'radi, admin tahrirlaydi."""
from flask import abort, flash, g, redirect, render_template, request, url_for

from tarjima import _

KUNLAR = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"]
RIM = {1: "I", 2: "II", 3: "III", 4: "IV"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS lessons(
  group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
  kun INTEGER NOT NULL, juft INTEGER NOT NULL,
  fan TEXT NOT NULL DEFAULT '', xona TEXT NOT NULL DEFAULT '',
  oqituvchi TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(group_id, kun, juft));
CREATE TABLE IF NOT EXISTS lesson_times(
  juft INTEGER PRIMARY KEY, boshi TEXT NOT NULL, oxiri TEXT NOT NULL,
  tanaffus TEXT NOT NULL);
INSERT OR IGNORE INTO lesson_times VALUES(1,'09:00','10:20','10');
INSERT OR IGNORE INTO lesson_times VALUES(2,'10:30','11:50','30');
INSERT OR IGNORE INTO lesson_times VALUES(3,'12:20','13:30','10');
INSERT OR IGNORE INTO lesson_times VALUES(4,'13:40','15:00','');
"""

_ING = ("Ingliz tili", "103, 301", "Yunusova Nozima / Urinboyeva Jasmina")
_AMAL = ("Raqamli multimedia axborotlarini qayta ishlash va yaratish texnologiyasi o'quv amaliyoti",
         "208", "Shakirov Shoxjaxon")
_QAYTA = ("Raqamli axborotlarni qayta ishlash va yaratish texnologiyasi", "209", "O'rinboyev Samandar")
_MEHNAT = ("Mehnat muxofazasi va xavfsizlik texnikasi", "113", "Murodova Xatira")

# 1-26 guruhning tasdiqlangan jadvali (kun -> juftliklar)
NAMUNA = {
    1: [("Kelajak soati", "103", "Yunusova Nozima"), _MEHNAT, _ING,
        ("Informatika va AT", "210", "Xolmurodova Gulchexra")],
    2: [_AMAL, _AMAL, _AMAL, None],
    3: [("Media va axborot savodxonligi", "208", "Shakirov Shoxjaxon"), _ING,
        ("Axborot xavfsizligi", "210", "Xolmurodova Gulchexra"), None],
    4: [("Kompyuter va osis qurilmalariga texnik xizmat ko'rsatish", "209", "O'rinboyev Samandar"),
        ("Tarbiya", "215", "Hikmatillayev Namozali"),
        ("Axborot texnologiyalari asoslari", "210", "Xolmurodova Gulchexra"), _MEHNAT],
    5: [("Biznes asoslari", "114", "Bayduvalov Ulug'bek"), ("Ona tili", "306", "Mirsalimova Maftuna"),
        _QAYTA, _ING],
    6: [_QAYTA, ("Jismoniy tarbiya", "S/Z", "Norqobilov Sherzod"),
        ("Matematika", "308", "Uskenbayev Baxtiyor"), _ING],
}


def register(app, q, one, db, rol):
    def jadval_tuzish(gid):
        vaqt = {r["juft"]: r for r in q("SELECT * FROM lesson_times")}
        darslar = {(r["kun"], r["juft"]): (r["fan"], r["xona"], r["oqituvchi"])
                   for r in q("SELECT * FROM lessons WHERE group_id=?", gid)}
        kunlar = []
        for kun, nom in enumerate(KUNLAR, 1):
            qatorlar = []
            for juft in RIM:
                dars = darslar.get((kun, juft), ("", "", ""))
                qator = {"juft": juft, "dars": dars, "span": 1}
                # ketma-ket bir xil darslar bitta katakka birlashtiriladi
                if qatorlar and dars[0]:
                    bosh = next(x for x in reversed(qatorlar) if x["span"])
                    if bosh["dars"] == dars:
                        bosh["span"] += 1
                        qator["span"] = 0
                qatorlar.append(qator)
            kunlar.append({"kun": kun, "nom": nom, "qatorlar": qatorlar})
        return {"vaqt": vaqt, "kunlar": kunlar, "rim": RIM, "bor": bool(darslar)}

    @app.route("/jadval")
    def timetable():
        if not g.user:
            return redirect(url_for("login"))
        if g.user["rol"] != "student":
            abort(403)
        group = one("SELECT * FROM groups WHERE id=?", g.user["group_id"])
        return render_template("jadval.html", group=group, **jadval_tuzish(group["id"]))

    @app.route("/admin/jadval", methods=["GET", "POST"])
    @rol("admin")
    def timetable_edit():
        groups = q("SELECT * FROM groups ORDER BY raqam")
        gid = request.args.get("guruh", type=int) or (groups[0]["id"] if groups else None)
        group = one("SELECT * FROM groups WHERE id=?", gid)
        if gid and not group:
            abort(404)
        if request.method == "POST" and group:
            f = request.form
            namuna = f.get("amal") == "namuna"
            if namuna and one("SELECT 1 FROM lessons WHERE group_id=?", gid):
                abort(400)
            for kun in range(1, 7):
                for juft in RIM:
                    if namuna:
                        dars = NAMUNA[kun][juft - 1] or ("", "", "")
                    else:
                        dars = tuple(f.get(f"{m}_{kun}_{juft}", "").strip()[:150]
                                     for m in ("fan", "xona", "oqit"))
                    db().execute("DELETE FROM lessons WHERE group_id=? AND kun=? AND juft=?",
                                 (gid, kun, juft))
                    if any(dars):
                        db().execute("INSERT INTO lessons VALUES(?,?,?,?,?,?)", (gid, kun, juft, *dars))
            if not namuna:  # vaqtlar barcha guruhlar uchun bitta
                for juft in RIM:
                    boshi, oxiri = f.get(f"boshi_{juft}", ""), f.get(f"oxiri_{juft}", "")
                    if boshi and oxiri:
                        db().execute("UPDATE lesson_times SET boshi=?, oxiri=?, tanaffus=? WHERE juft=?",
                                     (boshi, oxiri, f.get(f"tanaffus_{juft}", "").strip()[:5], juft))
            db().commit()
            flash(_("Saqlandi."), "ok")
            return redirect(url_for("timetable_edit", guruh=gid))
        data = jadval_tuzish(gid) if group else {}
        return render_template("jadval_admin.html", groups=groups, group=group, **data)
