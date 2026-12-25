"""Direktor kabineti: faqat ko'rish - statistika, tahlil va hisobotlar."""
import csv
import io
import os
import sqlite3
from datetime import date, timedelta

from flask import Response, render_template, request

from tarjima import _

DAVRLAR = {"hafta": "Haftalik", "oy": "Oylik", "yil": "O'quv yili"}


def rol_qoshish(yol):
    """Eski bazada 'director' roliga ruxsat beradi. Avval zaxira nusxa oladi."""
    con = sqlite3.connect(yol, isolation_level=None)
    try:
        sql = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()[0]
        if "'director'" in sql:
            return
        zaxira = sqlite3.connect(yol + ".direktor-oldidan.bak")
        con.backup(zaxira)
        zaxira.close()
        yangi = sql.replace("'student'", "'student','director'", 1)
        yangi = "CREATE TABLE users_new" + yangi[yangi.index("("):]
        con.execute("PRAGMA foreign_keys = OFF")  # jadval almashganda baholar o'chib ketmasin
        con.execute("BEGIN")
        con.execute(yangi)
        con.execute("INSERT INTO users_new SELECT * FROM users")
        con.execute("DROP TABLE users")
        con.execute("ALTER TABLE users_new RENAME TO users")
        con.execute("COMMIT")
    finally:
        con.close()  # tugallanmagan o'zgarish bekor bo'ladi


def davr_boshi(davr, bugun):
    if davr == "hafta":
        return bugun - timedelta(days=bugun.weekday())
    if davr == "yil":
        return date(bugun.year - (bugun.month < 9), 9, 1)
    return bugun.replace(day=1)


def register(app, q, one, rol, ortacha):
    def malumot():
        bugun = date.today()
        davr = request.args.get("davr", "oy")
        davr = davr if davr in DAVRLAR else "oy"
        boshi = davr_boshi(davr, bugun).isoformat()
        baholar = q("""SELECT gr.*, u.group_id FROM grades gr JOIN users u ON u.id=gr.student_id
                       WHERE gr.sana BETWEEN ? AND ?""", boshi, bugun.isoformat())
        oquvchilar = q("""SELECT u.*, gr.raqam, gr.yonalish FROM users u JOIN groups gr ON gr.id=u.group_id
                          WHERE u.rol='student' ORDER BY gr.raqam, u.familiya, u.ism""")
        meniki = {}
        for r in baholar:
            meniki.setdefault(r["student_id"], []).append(r["baho"])
        natija = [{"s": s, "ort": ortacha(meniki.get(s["id"], [])),
                   "soni": sum(b != "N" for b in meniki.get(s["id"], [])),
                   "nb": meniki.get(s["id"], []).count("N")} for s in oquvchilar]

        guruhlar = []
        for x in q("SELECT * FROM groups ORDER BY raqam"):
            a = [n for n in natija if n["s"]["group_id"] == x["id"]]
            baholangan = [n for n in a if n["ort"] is not None]
            foiz = lambda chegara: (round(100 * sum(n["ort"] >= chegara for n in baholangan) / len(baholangan))
                                    if baholangan else None)
            guruhlar.append({"raqam": x["raqam"], "yonalish": x["yonalish"], "soni": len(a),
                             "ort": ortacha(r["baho"] for r in baholar if r["group_id"] == x["id"]),
                             "ozlashtirish": foiz(3), "sifat": foiz(3.5), "nb": sum(n["nb"] for n in a)})

        ustozlar = []
        for t in q("SELECT * FROM users WHERE rol='teacher' ORDER BY familiya, ism"):
            yozuv = [r for r in baholar if r["teacher_id"] == t["id"]]
            ustozlar.append({
                "t": t, "baho": sum(r["baho"] != "N" for r in yozuv), "nb": sum(r["baho"] == "N" for r in yozuv),
                "guruh": one("SELECT count(*) n FROM teacher_groups WHERE teacher_id=?", t["id"])["n"],
                "elon": one("SELECT count(*) n FROM elonlar WHERE teacher_id=? AND sana>=?", t["id"], boshi)["n"],
                "oxirgi": one("SELECT max(sana) n FROM grades WHERE teacher_id=?", t["id"])["n"]})
        return {"davr": davr, "davrlar": DAVRLAR, "boshi": boshi, "bugun": bugun.isoformat(),
                "baholar": baholar, "natija": natija, "guruhlar": guruhlar, "ustozlar": ustozlar,
                "umumiy": ortacha(r["baho"] for r in baholar),
                "nb_jami": sum(r["baho"] == "N" for r in baholar)}

    def sahifa(shablon, **qoshimcha):
        return render_template(shablon, **{**malumot(), **qoshimcha})

    def oylik_davomat():
        bugun = date.today()
        nomlar = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
                  "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
        natija = []
        for i in range(5, -1, -1):
            y, m = divmod(bugun.year * 12 + bugun.month - 1 - i, 12)
            n = one("SELECT count(*) n FROM grades WHERE baho='N' AND substr(sana,1,7)=?", f"{y}-{m + 1:02d}")["n"]
            natija.append((nomlar[m], n))
        return natija

    @app.route("/direktor")
    @rol("director")
    def director():
        return sahifa("direktor.html", oylar=oylik_davomat(),
                      sana={r["rol"]: r["n"] for r in q("SELECT rol, count(*) n FROM users GROUP BY rol")})

    @app.route("/direktor/oquvchilar")
    @rol("director")
    def director_students():
        yonalish = q("""SELECT gr.yonalish nom, count(u.id) soni, count(DISTINCT gr.id) guruh
                        FROM groups gr LEFT JOIN users u ON u.group_id=gr.id AND u.rol='student'
                        GROUP BY gr.yonalish ORDER BY soni DESC""")
        return sahifa("dir_oquvchilar.html", yonalish=yonalish)

    @app.route("/direktor/oqituvchilar")
    @rol("director")
    def director_teachers():
        return sahifa("dir_oqituvchilar.html")

    @app.route("/direktor/guruhlar")
    @rol("director")
    def director_groups():
        return sahifa("dir_guruhlar.html")

    @app.route("/direktor/davomat")
    @rol("director")
    def director_attendance():
        return sahifa("dir_davomat.html", oylar=oylik_davomat())

    @app.route("/direktor/tahlil")
    @rol("director")
    def director_analysis():
        d = malumot()
        sonlar = {b: sum(r["baho"] == b for r in d["baholar"]) for b in "5432"}
        fanlar = [(f, ortacha(r["baho"] for r in d["baholar"] if r["fan"] == f))
                  for f in sorted({r["fan"] for r in d["baholar"]})]
        xavf = [n for n in d["natija"] if (n["ort"] is not None and n["ort"] < 3) or n["nb"] >= 3]
        return render_template("dir_tahlil.html", sonlar=sonlar, jami=sum(sonlar.values()),
                               fanlar=[x for x in fanlar if x[1] is not None], xavf=xavf, **d)

    @app.route("/direktor/monitoring")
    @rol("director")
    def director_monitoring():
        hafta = (date.today() - timedelta(days=7)).isoformat()
        jimlar = q("""SELECT u.* FROM users u WHERE u.rol='teacher' AND NOT EXISTS
                      (SELECT 1 FROM grades gr WHERE gr.teacher_id=u.id AND gr.sana>=?)
                      ORDER BY familiya, ism""", hafta)
        jadvalsiz = q("""SELECT * FROM groups gr WHERE NOT EXISTS
                         (SELECT 1 FROM lessons l WHERE l.group_id=gr.id) ORDER BY raqam""")
        javobsiz = one("SELECT count(*) n FROM chats WHERE oquvchidan=1 AND oqildi=0")["n"]
        return sahifa("dir_monitoring.html", jimlar=jimlar, jadvalsiz=jadvalsiz, javobsiz=javobsiz,
                      songgi=q("""SELECT gr.*, u.familiya, u.ism FROM grades gr
                                  JOIN users u ON u.id=gr.teacher_id ORDER BY gr.id DESC LIMIT 10"""))

    @app.route("/direktor/hisobotlar")
    @rol("director")
    def director_reports():
        return sahifa("dir_hisobotlar.html")

    @app.route("/direktor/hisobot/<any(oquvchilar,guruhlar,oqituvchilar):tur>.csv")
    @rol("director")
    def director_csv(tur):
        d = malumot()
        if tur == "oquvchilar":
            sarlavha = ["Familiya, ism", "Guruh", "Yo'nalish", "O'rtacha baho", "Baholar soni", "Qoldirilgan darslar"]
            qatorlar = [[f'{n["s"]["familiya"]} {n["s"]["ism"]}', n["s"]["raqam"], n["s"]["yonalish"],
                         n["ort"], n["soni"], n["nb"]] for n in d["natija"]]
        elif tur == "guruhlar":
            sarlavha = ["Guruh", "Yo'nalish", "O'quvchilar", "O'rtacha baho", "O'zlashtirish %", "Sifat %",
                        "Qoldirilgan darslar"]
            qatorlar = [[x[k] for k in ("raqam", "yonalish", "soni", "ort", "ozlashtirish", "sifat", "nb")]
                        for x in d["guruhlar"]]
        else:
            sarlavha = ["Familiya, ism", "Fan", "Guruhlar", "Baholar soni", "Oxirgi yozuv"]
            qatorlar = [[f'{x["t"]["familiya"]} {x["t"]["ism"]}', x["t"]["fan"], x["guruh"], x["baho"],
                         x["oxirgi"]] for x in d["ustozlar"]]

        def toza(v):  # Excel formulasi sifatida ishlab ketmasin
            v = "" if v is None else str(v)
            return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v

        fayl = io.StringIO()
        yozuvchi = csv.writer(fayl, delimiter=";")
        yozuvchi.writerow([_(x) for x in sarlavha])
        yozuvchi.writerows([[toza(v) for v in qator] for qator in qatorlar])
        return Response("\ufeff" + fayl.getvalue(), mimetype="text/csv; charset=utf-8", headers={
            "Content-Disposition": f"attachment; filename={tur}-{d['davr']}-{d['bugun']}.csv"})
