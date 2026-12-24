// Draws the dashboard charts from the tables under them, in the colours of the open theme.

const rootStyle = getComputedStyle(document.documentElement);
const token = (name) => rootStyle.getPropertyValue(name).trim();
const indian = new Intl.NumberFormat("en-IN");
let charts = [];

/** Fail is striped, because red and green look alike to some people. */
function stripes(colour, background) {
  const size = 8 * devicePixelRatio;
  const tile = document.createElement("canvas");
  tile.width = tile.height = size;
  const pen = tile.getContext("2d");
  pen.fillStyle = background;
  pen.fillRect(0, 0, size, size);
  pen.strokeStyle = colour;
  pen.lineWidth = size / 3;
  pen.beginPath();
  for (const shift of [-size, 0, size]) {
    pen.moveTo(shift - 1, size + 1);
    pen.lineTo(shift + size + 1, -1);
  }
  pen.stroke();
  const pattern = pen.createPattern(tile, "repeat");
  pattern.setTransform(new DOMMatrix().scale(1 / devicePixelRatio));
  return pattern;
}

function shared(tooltip) {
  return {
    animation: false,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: token("--text"),
        titleColor: token("--surface"),
        bodyColor: token("--surface"),
        cornerRadius: 6,
        padding: 10,
        displayColors: false,
        callbacks: tooltip,
      },
    },
  };
}

const plainAxis = () => ({
  border: { display: false },
  grid: { display: false },
  ticks: { color: token("--muted"), maxRotation: 0 },
});

function days(rows) {
  return {
    type: "bar",
    data: {
      labels: rows.map((row) => row.dataset.label),
      datasets: [{
        data: rows.map((row) => Number(row.dataset.value)),
        backgroundColor: token("--brand"),
        borderRadius: 4,
        maxBarThickness: 24,
      }],
    },
    options: {
      ...shared({
        title: ([item]) => rows[item.dataIndex].cells[0].textContent,
        label: (item) => {
          const [, present, marks, share] = rows[item.dataIndex].cells;
          return `${share.textContent}: ${present.textContent} of ${marks.textContent} present`;
        },
      }),
      interaction: { mode: "index", intersect: false },
      scales: {
        x: plainAxis(),
        y: {
          ...plainAxis(),
          min: 0,
          max: 100,
          grid: { color: token("--line"), drawTicks: false },
          ticks: { color: token("--muted"), stepSize: 50, padding: 8, callback: (value) => `${value}%` },
        },
      },
    },
  };
}

/** Writes the failed count behind each bar, because its part is often too thin to compare. */
const failedCounts = {
  id: "failedCounts",
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    ctx.save();
    ctx.fillStyle = token("--text");
    ctx.font = `500 13px ${token("--font-body")}`;
    ctx.textBaseline = "middle";
    chart.data.datasets[1].data.forEach((failed, index) => {
      const bar = chart.getDatasetMeta(1).data[index];
      ctx.fillText(`${indian.format(failed)} failed`, bar.x + 8, bar.y);
    });
    ctx.restore();
  },
};

function outcomes(rows) {
  const part = (label, name, colour) => ({
    label,
    data: rows.map((row) => Number(row.dataset[name])),
    backgroundColor: colour,
    borderColor: token("--surface"),
    borderWidth: { left: name === "failed" ? 2 : 0 },
    borderSkipped: false,
    borderRadius: name === "failed" ? { topRight: 4, bottomRight: 4 } : 0,
    maxBarThickness: 20,
  });
  return {
    type: "bar",
    data: {
      labels: rows.map((row) => row.dataset.label),
      datasets: [
        part("Passed", "passed", token("--good")),
        part("Failed", "failed", stripes(token("--bad"), token("--surface"))),
      ],
    },
    options: {
      ...shared({ label: (item) => `${item.dataset.label}: ${indian.format(item.raw)}` }),
      indexAxis: "y",
      interaction: { mode: "index", axis: "y", intersect: false },
      layout: { padding: { right: 72 } },
      scales: { x: { display: false, stacked: true }, y: { ...plainAxis(), stacked: true } },
    },
    plugins: [failedCounts],
  };
}

const kinds = { days, outcomes };

function draw() {
  charts.forEach((chart) => chart.destroy());
  Chart.defaults.font.family = token("--font-body");
  Chart.defaults.font.size = 13;
  charts = [...document.querySelectorAll("canvas[data-chart]")].map((canvas) => {
    const rows = [...document.querySelectorAll(`#${canvas.dataset.table} tbody tr`)];
    return new Chart(canvas, kinds[canvas.dataset.chart](rows));
  });
}

await document.fonts.load("500 13px 'Figtree Variable'");
draw();
document.addEventListener("themechange", draw);
