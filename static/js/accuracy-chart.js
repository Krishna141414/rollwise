// Wrong and missed matches at each limit, with our limit marked. The numbers come from the file the command saved.

const { limits, wrong, missed, ours, opencv } = JSON.parse(document.getElementById("accuracy-data").textContent);
const canvas = document.querySelector(".accuracy-chart canvas");
const rootStyle = getComputedStyle(document.documentElement);
const token = (name) => rootStyle.getPropertyValue(name).trim();
const points = (values) => values.map((value, index) => ({ x: limits[index], y: value }));
let chart;

/** Our limit as a line with its name, OpenCV's own as a thin dashed one, and a name on each curve. */
const marks = {
  id: "marks",
  beforeDatasetsDraw({ ctx, chartArea: { top, bottom }, scales: { x } }) {
    ctx.save();
    for (const [limit, colour, dash, width] of [[opencv, token("--control"), [4, 4], 1], [ours, token("--brand"), [], 2]]) {
      ctx.strokeStyle = colour;
      ctx.lineWidth = width;
      ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(x.getPixelForValue(limit), top - 4);
      ctx.lineTo(x.getPixelForValue(limit), bottom);
      ctx.stroke();
    }
    ctx.restore();
  },
  afterDatasetsDraw({ ctx, chartArea: { top }, scales: { x, y } }) {
    const write = (text, left, baseline, align, colour, weight = 500) => {
      ctx.font = `${weight} 13px ${token("--font-body")}`;
      ctx.textAlign = align;
      ctx.strokeStyle = token("--surface"); // keeps a line from running through the letters
      ctx.lineWidth = 5;
      ctx.lineJoin = "round";
      ctx.strokeText(text, left, baseline);
      ctx.fillStyle = colour;
      ctx.fillText(text, left, baseline);
    };
    ctx.save();
    write(`Ours ${ours.toFixed(2)}`, x.getPixelForValue(ours), top - 10, "center", token("--brand"), 600);
    write(`OpenCV ${opencv}`, x.getPixelForValue(opencv) + 14, top - 10, "right", token("--muted")); // to the left, so both names fit on a phone
    write("Wrong", x.getPixelForValue(limits[0]) + 14, y.getPixelForValue(wrong[0]) - 8, "left", token("--text"));
    write("Missed", x.getPixelForValue(limits.at(-3)) - 10, y.getPixelForValue(missed.at(-3)) - 6, "right", token("--text"));
    ctx.restore();
  },
};

function draw() {
  chart?.destroy();
  Chart.defaults.font.family = token("--font-body");
  Chart.defaults.font.size = 13;
  const curve = (label, values, colour, dash = []) => ({
    label, data: points(values), borderColor: colour, backgroundColor: colour, borderWidth: 2.5, borderDash: dash,
    pointRadius: 0, pointHoverRadius: 5, pointHoverBorderColor: token("--surface"), pointHoverBorderWidth: 2, tension: 0,
  });
  chart = new Chart(canvas, {
    type: "line",
    data: { datasets: [curve("Wrong matches", wrong, token("--bad"), [6, 4]), curve("Missed matches", missed, token("--text"))] },
    options: {
      animation: false,
      maintainAspectRatio: false,
      layout: { padding: { top: 28, right: 8 } },
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: token("--text"), titleColor: token("--surface"), bodyColor: token("--surface"),
          cornerRadius: 6, padding: 10, displayColors: false,
          callbacks: {
            title: ([item]) => `Limit ${item.parsed.x.toFixed(2)}`,
            label: (item) => `${item.dataset.label}: ${item.parsed.y.toFixed(2)}%`,
          },
        },
      },
      scales: {
        x: {
          type: "linear", min: limits[0], max: limits.at(-1),
          border: { display: false }, grid: { display: false },
          ticks: { color: token("--muted"), stepSize: 0.1, maxRotation: 0, callback: (value) => value.toFixed(1) },
          title: { display: true, text: "Limit", color: token("--muted") },
        },
        y: {
          min: 0, max: Math.ceil(Math.max(...wrong, ...missed) / 25) * 25, border: { display: false }, grid: { color: token("--line"), drawTicks: false },
          ticks: { color: token("--muted"), stepSize: 25, padding: 8, callback: (value) => `${value}%` },
        },
      },
    },
    plugins: [marks],
  });
}

await document.fonts.load("500 13px 'Figtree Variable'");
draw();
document.addEventListener("themechange", draw);
