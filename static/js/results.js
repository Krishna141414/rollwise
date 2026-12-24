// Help while typing marks and grade rules. The server checks everything again and works without any of this.
// Numbers are counted in hundredths, because 0.1 + 0.2 is not 0.3 in JavaScript.

import { formRows } from "./rows.js";

function toHundredths(text) {
  const match = /^(\d+)(?:\.(\d{0,2}))?$/.exec(text.trim());
  return match ? Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0")) : null;
}

const show = (hundredths) => String(hundredths / 100);

const marks = document.querySelector("[data-marks]");
if (marks) {
  const line = marks.querySelector("[data-total]");
  const maximum = Number(marks.dataset.maximum);
  const update = () => {
    const parts = [marks.elements.internal_marks, marks.elements.external_marks].map((input) => toHundredths(input.value));
    if (parts.includes(null)) {
      line.textContent = "";
      return;
    }
    const total = parts[0] + parts[1];
    const passed = total >= Number(marks.dataset.pass) * 100;
    if (total > maximum * 100) line.textContent = `Total ${show(total)}. That is more than the maximum of ${maximum}.`;
    else line.textContent = `Total ${show(total)} of ${maximum}, ${passed ? "a pass" : "a fail"}.`;
    line.dataset.tone = passed && total <= maximum * 100 ? "good" : "bad";
  };
  marks.addEventListener("input", update);
  update();
}

const rules = document.querySelector("[data-rules]");
if (rules) {
  const scale = rules.querySelector("[data-scale]");
  const addButton = rules.querySelector("[data-add-row]");

  const update = () => {
    const grades = [...rules.querySelector("[data-rows]").children].map((row) => ({
      line: row.querySelector("[data-range]"),
      name: row.querySelector('[name$="-grade"]').value.trim().toUpperCase(),
      from: toHundredths(row.querySelector('[name$="-min_percent"]').value),
    }));
    const inOrder = grades.filter(({ from }) => from !== null && from <= 10000).sort((a, b) => a.from - b.from);
    for (const { line } of grades) line.textContent = "";
    inOrder.forEach((grade, index) => {
      const next = inOrder[index + 1]?.from;
      grade.width = (next ?? 10000) - grade.from;
      const range = next === undefined ? `${show(grade.from)}% and more` : `${show(grade.from)}% to below ${show(next)}%`;
      grade.line.textContent = grade.from === 0 ? `${range}, fail grade` : range;
    });
    scale.hidden = inOrder.length < 2 || inOrder[0].from !== 0;
    scale.replaceChildren(...inOrder.map(({ name, from, width }) => {
      const band = document.createElement("span");
      band.textContent = name;
      band.style.flexGrow = width;
      band.classList.toggle("is-fail", from === 0);
      return band;
    }));
  };

  formRows({ form: rules, noun: "Grade", changed: update });
  addButton.hidden = false;
  rules.addEventListener("input", update);
  update();
}
