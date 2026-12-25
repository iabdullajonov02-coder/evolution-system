// Mobil menyu, grafiklar va tasdiqlash oynasi
(() => {
  const matn = document.currentScript.dataset;
  const yarat = (tag, props) => Object.assign(document.createElement(tag), props);

  const tugma = document.querySelector(".menyu-tugma");
  if (tugma) {
    let parda;
    const yop = () => {
      document.body.classList.remove("menyu-ochiq");
      tugma.setAttribute("aria-expanded", "false");
      parda?.remove();
    };
    tugma.onclick = () => {
      document.body.classList.add("menyu-ochiq");
      tugma.setAttribute("aria-expanded", "true");
      parda = yarat("div", { className: "parda", onclick: yop });
      document.querySelector(".kab-ichi").append(parda);
    };
    addEventListener("keydown", e => e.key === "Escape" && yop());
  }

  if (window.Chart) {
    Chart.defaults.font.family = "Manrope, system-ui, sans-serif";
    Chart.defaults.color = "#55678a";
    const ranglar = ["#1d4ed8", "#38bdf8", "#0b2a6b", "#93c5fd"];
    document.querySelectorAll("canvas[data-grafik]").forEach(c => {
      const tur = c.dataset.grafik, halqa = tur === "doughnut", chiziq = tur === "line";
      new Chart(c, {
        type: tur,
        data: {
          labels: JSON.parse(c.dataset.nomlar),
          datasets: [{
            label: c.dataset.izoh, data: JSON.parse(c.dataset.qiymat),
            backgroundColor: halqa ? ranglar : chiziq ? "rgba(56,189,248,.22)" : "#1d6ff2",
            borderColor: halqa ? "#fff" : "#1d4ed8", borderWidth: halqa ? 3 : chiziq ? 3 : 0,
            borderRadius: 8, maxBarThickness: 44, fill: chiziq, tension: .35
          }]
        },
        options: {
          maintainAspectRatio: false, cutout: halqa ? "68%" : undefined,
          plugins: { legend: { display: halqa, position: "bottom" } },
          scales: halqa ? {} : {
            y: { beginAtZero: true, suggestedMax: +c.dataset.eng || undefined, ticks: { precision: 0 }, grid: { color: "rgba(29,78,216,.09)" } },
            x: { grid: { display: false } }
          }
        }
      });
    });
  }

  // o'chirish va boshqa xavfli amallar uchun tasdiqlash oynasi
  if (window.HTMLDialogElement) {
    document.addEventListener("submit", e => {
      const forma = e.target;
      if (!forma.dataset.savol) return;
      forma.onsubmit = null;              // brauzerning oddiy confirm() oynasi o'rniga
      if (forma.dataset.tasdiq) { delete forma.dataset.tasdiq; return; }
      e.preventDefault();
      e.stopPropagation();
      const oyna = yarat("dialog", { className: "modal" });
      const ha = yarat("button", { type: "button", textContent: matn.ha });
      const yoq = yarat("button", { type: "button", className: "ikkinchi btn", textContent: matn.yoq });
      const qator = yarat("div", { className: "row" });
      qator.append(yoq, ha);
      oyna.append(yarat("h2", { textContent: matn.sarlavha }), yarat("p", { textContent: forma.dataset.savol }), qator);
      yoq.onclick = () => oyna.close();
      ha.onclick = () => { forma.dataset.tasdiq = "1"; oyna.close(); forma.requestSubmit(); };
      oyna.onclose = () => oyna.remove();
      document.body.append(oyna);
      oyna.showModal();
    }, true);
  }
})();
