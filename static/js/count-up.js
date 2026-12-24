// The big numbers count up once. The real number stays in the page the whole time: a copy counts in front of it,
// so screen readers, printing and a stopped script never meet a half-counted one.

const DURATION = 700;
const quiet = matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden;

function countUp(element) {
  const text = element.textContent;
  const digits = text.match(/[\d,]+(\.\d+)?/)?.[0];
  const target = Number(digits?.replaceAll(",", ""));
  if (!target) return;
  const places = digits.split(".")[1]?.length ?? 0;
  const format = new Intl.NumberFormat("en-IN", { minimumFractionDigits: places, maximumFractionDigits: places });

  const real = document.createElement("span");
  real.className = "visually-hidden";
  real.textContent = text;
  const copy = document.createElement("span");
  copy.setAttribute("aria-hidden", "true");
  element.replaceChildren(real, copy);

  const start = performance.now();
  function step(now) {
    const part = Math.min(Math.max(now - start, 0) / DURATION, 1);
    if (part === 1) {
      element.textContent = text;
      return;
    }
    copy.textContent = text.replace(digits, format.format(target * (1 - (1 - part) ** 3)));
    requestAnimationFrame(step);
  }
  step(start);
}

if (!quiet) document.querySelectorAll("[data-count]").forEach(countUp);
