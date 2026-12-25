// Saytga qulayliklar. JavaScript o'chiq bo'lsa ham sayt ishlayveradi.
(() => {
  const matn = document.currentScript.dataset;
  const tinch = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const hammasi = s => [...document.querySelectorAll(s)];
  const yarat = (tag, props) => Object.assign(document.createElement(tag), props);

  // menyu: aylantirganda soya, joriy sahifa belgisi, tepaga qaytish
  const nb = document.querySelector(".nb");
  const tepaga = yarat("button", { type: "button", className: "tepaga", textContent: "↑" });
  tepaga.setAttribute("aria-label", matn.tepaga);
  tepaga.onclick = () => scrollTo({ top: 0 });
  document.body.append(tepaga);
  const aylantirish = () => {
    nb?.classList.toggle("soya", scrollY > 8);
    tepaga.classList.toggle("korin", scrollY > 400);
  };
  addEventListener("scroll", aylantirish, { passive: true });
  aylantirish();
  hammasi(".nb-menu a").forEach(a => {
    const u = new URL(a.href);
    const joriy = !u.hash && (u.pathname === location.pathname ||
      (u.pathname !== "/" && location.pathname.startsWith(u.pathname + "/")));
    a.classList.toggle("joriy", joriy);
  });
  // til ro'yxati tashqariga bosilganda yopiladi
  document.addEventListener("click", e =>
    hammasi(".nb-lang[open]").forEach(d => { if (!d.contains(e.target)) d.open = false; }));

  // kartalar ekranga chiqqanda silliq paydo bo'ladi
  if (!tinch && "IntersectionObserver" in window) {
    const kuzat = new IntersectionObserver(list => list.forEach(x => {
      if (!x.isIntersecting) return;
      kuzat.unobserve(x.target);
      x.target.classList.add("kirdi");
      // animatsiya tugagach klasslar olinadi, hover effekti qayta ishlaydi
      setTimeout(() => x.target.classList.remove("kirib", "kirdi"), 600);
    }), { threshold: .05 });
    hammasi(".nw-card, .tile, .stats .card, .pf-card, .ct, .box").forEach(el => {
      el.classList.add("kirib");
      kuzat.observe(el);
    });
  }

  // xabarlar: yopish tugmasi; oddiy "saqlandi" xabari o'zi yo'qoladi
  // (login-parol yozilgan "muhim" xabar o'zi yo'qolmaydi)
  hammasi(".flash").forEach(f => {
    const x = yarat("button", { type: "button", className: "yopish", textContent: "×" });
    x.setAttribute("aria-label", matn.yopish);
    x.onclick = () => f.remove();
    f.append(x);
    if (f.classList.contains("ok")) setTimeout(() => f.remove(), 5000);
  });

  // barcha parol maydonlariga ko'rsatish/yashirish (kirish sahifasida o'zi bor)
  hammasi('input[type="password"]').filter(i => i.id !== "parolInput").forEach(inp => {
    const b = yarat("button", { type: "button", className: "korsat-tugma", textContent: matn.korsat });
    b.onclick = () => {
      const yashirin = inp.type === "password";
      inp.type = yashirin ? "text" : "password";
      b.textContent = yashirin ? matn.yashir : matn.korsat;
    };
    (inp.closest("label") || inp).after(b);
  });

  // rasm tanlanganda oldindan ko'rsatish
  hammasi('input[type="file"]').forEach(inp => inp.addEventListener("change", () => {
    let img = inp.parentElement.querySelector(".rasm-korinish");
    if (img) { URL.revokeObjectURL(img.src); img.remove(); }
    const f = inp.files[0];
    if (!f || !f.type.startsWith("image/")) return;
    img = yarat("img", { className: "rasm-korinish", alt: "", src: URL.createObjectURL(f) });
    inp.after(img);
  }));

  // admin jadvallarida tez qidirish
  hammasi(".card > .scroll > table:not(.journal):not(.te)").forEach(t => {
    const qatorlar = [...t.rows].slice(1);
    if (qatorlar.length < 6) return;
    const q = yarat("input", { type: "search", className: "jadval-qidiruv", placeholder: matn.qidir });
    q.setAttribute("aria-label", matn.qidir);
    q.oninput = () => {
      const s = q.value.trim().toLowerCase();
      qatorlar.forEach(r => r.hidden = !r.textContent.toLowerCase().includes(s));
    };
    t.parentElement.before(q);
  });

  // dars jadvali: bugungi kun va hozirgi juftlik
  const hozir = new Date();
  const soat = String(hozir.getHours()).padStart(2, "0") + ":" + String(hozir.getMinutes()).padStart(2, "0");
  const bugun = document.querySelector(`.tt tbody[data-kun="${hozir.getDay()}"]`);
  if (bugun) {
    bugun.querySelector(".kun").classList.add("bugun");
    [...bugun.rows].forEach(r => r.classList.toggle("hozir", r.dataset.boshi <= soat && soat <= r.dataset.oxiri));
  }

  // bosh sahifa slaydi o'zi almashadi, sichqoncha ustida turganda to'xtaydi
  const hero = document.getElementById("hero"), keyingi = document.getElementById("next");
  if (hero && keyingi && !tinch) {
    setInterval(() => {
      if (!document.hidden && !hero.matches(":hover, :focus-within")) keyingi.click();
    }, 6000);
  }

  // forma ikki marta yuborilmasin
  document.addEventListener("submit", e => {
    if (e.defaultPrevented || e.target.dataset.oddiy) return;
    e.target.querySelector("button:not([type=button])")?.classList.add("yuklanmoqda");
  });
  addEventListener("pageshow", () => hammasi(".yuklanmoqda").forEach(b => b.classList.remove("yuklanmoqda")));
})();
