"""O'qituvchi kabineti: bosh sahifa, guruhlar, jadval, davomat, natijalar, e'lonlar."""
import calendar
from datetime import date, timedelta

from flask import abort, flash, g, redirect, render_template, request, url_for

from jadval import KUNLAR, RIM
from tarjima import _

SCHEMA = """
CREATE TABLE IF NOT EXISTS elonlar(
  id INTEGER PRIMARY KEY,
  teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
  sarlavha TEXT NOT NULL, matn TEXT NOT NULL,
  sana TEXT NOT NULL DEFAULT (date('now','localtime')));
"""


def _sozlar(ism):
    for belgi in "‘’ʻʼ`":
        ism = ism.replace(belgi, "'")
    return set(ism.lower().split())


def register(app, q, one, db, run, rol, ortacha):
    def guruhlarim():
        return q("""SELECT gr.*, (SELECT count(*) FROM users u WHERE u.group_id=gr.id) soni
                    FROM groups gr JOIN teacher_groups t ON t.group_id=gr.id
                    WHERE t.teacher_id=? ORDER BY raqam""", g.user["id"])

    def tanlangan_guruh(groups, gid):
        if gid is None:
            return groups[0] if groups else None
        topildi = next((x for x in groups if x["id"] == gid), None)
        if not topildi:
            abort(403)
        return topildi

    def darslarim():
        """Dars jadvalida ismi yozilgan darslar."""
        men = _sozlar(f'{g.user["familiya"]} {g.user["ism"]}')
        rows = q("""SELECT l.*, t.boshi, t.oxiri, gr.raqam FROM lessons l
                    JOIN lesson_times t ON t.juft=l.juft JOIN groups gr ON gr.id=l.group_id
                    WHERE l.oqituvchi!='' ORDER BY l.kun, l.juft, gr.raqam""")
        return [r for r in rows
                if any(_sozlar(x) == men for x in r["oqituvchi"].replace(",", "/").split("/"))]

    def kesilgan(groups, gid):
        """Guruh o'quvchilari va shu fan bo'yicha natijalari."""
        rows = q("""SELECT gr.* FROM grades gr JOIN users u ON u.id=gr.student_id
                    WHERE u.group_id=? AND gr.fan=?""", gid, g.user["fan"])
        natija = []
        for s in q("SELECT * FROM users WHERE group_id=? ORDER BY familiya, ism", gid):
            meniki = [r["baho"] for r in rows if r["student_id"] == s["id"]]
            natija.append({"s": s, "ort": ortacha(meniki), "soni": sum(b != "N" for b in meniki),
                           "nb": meniki.count("N")})
        return natija

    @app.route("/oqituvchi")
    @rol("teacher")
    def teacher():
        bugun = date.today()
        groups = guruhlarim()
        darslar = [r for r in darslarim() if r["kun"] == bugun.isoweekday()]
        hafta = (bugun - timedelta(days=bugun.weekday())).isoformat()
        haftalik = one("""SELECT count(*) n FROM grades WHERE teacher_id=? AND baho!='N'
                          AND sana>=?""", g.user["id"], hafta)["n"]
        ortachalar = []
        for x in groups:
            baholar = [r["baho"] for r in q(
                """SELECT gr.baho FROM grades gr JOIN users u ON u.id=gr.student_id
                   WHERE u.group_id=? AND gr.fan=?""", x["id"], g.user["fan"])]
            ortachalar.append((x["raqam"], ortacha(baholar)))
        return render_template(
            "ustoz.html", groups=groups, darslar=darslar, haftalik=haftalik, ortachalar=ortachalar,
            jami=sum(x["soni"] for x in groups), bugun=bugun,
            taqvim=calendar.monthcalendar(bugun.year, bugun.month),
            elonlar=q("""SELECT e.*, gr.raqam FROM elonlar e JOIN groups gr ON gr.id=e.group_id
                         WHERE e.teacher_id=? ORDER BY e.id DESC LIMIT 3""", g.user["id"]))

    @app.route("/oqituvchi/guruhlar")
    @rol("teacher")
    def my_groups():
        groups = guruhlarim()
        royxat = {x["id"]: q("SELECT * FROM users WHERE group_id=? ORDER BY familiya, ism", x["id"])
                  for x in groups}
        return render_template("ustoz_guruhlar.html", groups=groups, royxat=royxat)

    @app.route("/oqituvchi/jadval")
    @rol("teacher")
    def my_timetable():
        darslar = darslarim()
        kunlar = [(nom, [r for r in darslar if r["kun"] == i]) for i, nom in enumerate(KUNLAR, 1)]
        return render_template("ustoz_jadval.html", kunlar=kunlar, rim=RIM, bor=bool(darslar))

    @app.route("/oqituvchi/davomat", methods=["GET", "POST"])
    @rol("teacher")
    def take_attendance():
        groups = guruhlarim()
        group = tanlangan_guruh(groups, request.args.get("guruh", type=int))
        bugun = date.today()
        try:
            sana = date.fromisoformat(request.args.get("sana", ""))
        except ValueError:
            sana = bugun
        mumkin = date(2000, 1, 1) <= sana <= bugun and sana.weekday() != 6
        fan, iso = g.user["fan"], sana.isoformat()
        students, holat = [], {}
        if group:
            students = q("SELECT * FROM users WHERE group_id=? ORDER BY familiya, ism", group["id"])
            holat = {r["student_id"]: r["baho"] for r in
                     q("SELECT * FROM grades WHERE fan=? AND sana=?", fan, iso)}
        if request.method == "POST" and group:
            if not mumkin:
                abort(400)
            yoq = set(request.form.getlist("yoq", type=int))
            for s in students:
                baho = holat.get(s["id"])
                if baho and baho != "N":
                    continue  # baho qo'yilgan - demak darsda bo'lgan
                if s["id"] in yoq and not baho:
                    db().execute("""INSERT INTO grades(student_id,teacher_id,fan,sana,baho)
                                    VALUES(?,?,?,?,'N')""", (s["id"], g.user["id"], fan, iso))
                elif s["id"] not in yoq and baho == "N":
                    db().execute("DELETE FROM grades WHERE student_id=? AND fan=? AND sana=?",
                                 (s["id"], fan, iso))
            db().commit()
            flash(_("Davomat saqlandi."), "ok")
            return redirect(url_for("take_attendance", guruh=group["id"], sana=iso))
        return render_template("ustoz_davomat.html", groups=groups, group=group, students=students,
                               holat=holat, sana=iso, bugun=bugun.isoformat(), mumkin=mumkin)

    @app.route("/oqituvchi/natijalar")
    @rol("teacher")
    def results():
        groups = guruhlarim()
        group = tanlangan_guruh(groups, request.args.get("guruh", type=int))
        natija = kesilgan(groups, group["id"]) if group else []
        natija.sort(key=lambda x: -(x["ort"] or 0))
        return render_template("ustoz_natijalar.html", groups=groups, group=group, natija=natija)

    @app.route("/oqituvchi/elon", methods=["GET", "POST"])
    @rol("teacher")
    def post_notice():
        groups = guruhlarim()
        if request.method == "POST":
            group = tanlangan_guruh(groups, request.form.get("guruh", type=int))
            sarlavha = " ".join(request.form.get("sarlavha", "").split())
            matn = request.form.get("matn", "").strip()
            if not group or not sarlavha or not matn or len(sarlavha) > 150 or len(matn) > 3000:
                flash(_("Yangilik sarlavhasi va matnini kiriting."), "xato")
            else:
                run("INSERT INTO elonlar(teacher_id,group_id,sarlavha,matn) VALUES(?,?,?,?)",
                    g.user["id"], group["id"], sarlavha, matn)
                flash(_("E'lon joylandi."), "ok")
            return redirect(url_for("post_notice"))
        elonlar = q("""SELECT e.*, gr.raqam FROM elonlar e JOIN groups gr ON gr.id=e.group_id
                       WHERE e.teacher_id=? ORDER BY e.id DESC""", g.user["id"])
        return render_template("ustoz_elon.html", groups=groups, elonlar=elonlar)

    @app.post("/oqituvchi/elon/<int:eid>/ochirish")
    @rol("teacher")
    def delete_notice(eid):
        run("DELETE FROM elonlar WHERE id=? AND teacher_id=?", eid, g.user["id"])
        flash(_("O'chirildi."), "ok")
        return redirect(url_for("post_notice"))
