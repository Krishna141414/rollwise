// Shows the paper form as steps and counts along while someone types.
// The server checks everything again, and without this script the form is one long page that works too.
import { formRows } from "./rows.js";

const form = document.querySelector("[data-paper-form]");
const summary = document.querySelector("[data-summary]");
const stock = JSON.parse(document.getElementById("stock").textContent);
const LEVELS = ["Easy", "Medium", "Hard"];

const whole = (text) => (/^\d+$/.test(text.trim()) ? Number(text) : null);
const add = (numbers) => numbers.reduce((all, number) => all + number, 0);
const plural = (count, noun) => `${count} ${noun}${count === 1 ? "" : "s"}`;
const inWords = new Intl.ListFormat("en-GB");
const percent = () => LEVELS.map((level) => whole(form.elements[level.toLowerCase()].value) ?? 0);

// ---------- Counting ----------

/** The filled rows with their letters, as the server will name them. */
function readSections() {
  const sections = [];
  for (const row of form.querySelectorAll("[data-rows] > *")) {
    const [count, marks] = [...row.querySelectorAll("input")].map((input) => whole(input.value));
    const filled = count > 0 && marks > 0;
    const letter = filled ? String.fromCharCode(65 + sections.filter((section) => section.filled).length) : "";
    sections.push({ row, type: row.querySelector("select").value, count: count ?? 0, marks: marks ?? 0, filled, letter });
  }
  return sections;
}

/** The questions that may be picked with the units and the skipping that are chosen now. */
function available() {
  const units = new Set([...form.querySelectorAll("[name=units]:checked")].map((box) => Number(box.value)));
  const skip = whole(form.elements.skip_recent_papers.value) ?? 0;
  return stock.filter((group) => units.has(group.unit) && !(group.recent && group.recent <= skip));
}

/** The same sums as difficulty_targets() in papers/paper_generator.py: the largest remainders get the extra question. */
function targets(total, shares) {
  const raw = shares.map((share) => (total * share) / 100);
  const counts = raw.map(Math.floor);
  const order = [0, 1, 2].sort((a, b) => raw[b] - counts[b] - (raw[a] - counts[a]));
  for (const index of order.slice(0, total - add(counts))) counts[index] += 1;
  return counts;
}

function update() {
  const sections = readSections();
  const filled = sections.filter((section) => section.filled);
  const usable = available();
  const total = whole(form.elements.total_marks.value) ?? 0;
  const marks = add(filled.map((section) => section.count * section.marks));
  const questions = add(filled.map((section) => section.count));

  for (const section of sections) showMatches(section, filled, usable);

  const list = summary.querySelector("[data-section-list]");
  list.replaceChildren(...filled.map(({ letter, count, type, marks: each }) => {
    const item = document.createElement("li");
    const name = document.createElement("strong");
    const sum = document.createElement("span");
    name.textContent = `Section ${letter}`;
    sum.textContent = `${count} ${type} × ${each} = ${count * each}`;
    item.append(name, sum);
    return item;
  }));
  summary.querySelector("[data-marks]").textContent = marks;
  summary.querySelector("[data-of]").textContent = total ? `of ${plural(total, "mark")}` : "marks";

  const sum = form.querySelector("[data-sum]");
  const gap = total - marks;
  sum.dataset.tone = total && gap === 0 ? "good" : "wait";
  if (!marks) sum.textContent = "";
  else if (!total) sum.textContent = `Adds up to ${plural(marks, "mark")}. Enter the total marks in the step before.`;
  else if (gap === 0) sum.textContent = `Adds up to ${plural(marks, "mark")}.`;
  else sum.textContent = `Adds up to ${marks} of ${plural(total, "mark")}, ${Math.abs(gap)} too ${gap > 0 ? "few" : "many"}.`;

  const shares = percent();
  const mix = add(shares);
  const wanted = mix === 100 ? targets(questions, shares) : null;
  const pools = usable.filter((group) => filled.some((section) => fits(section, group)));
  LEVELS.forEach((level, index) => {
    const have = add(pools.filter((group) => group.difficulty === level).map((group) => group.count));
    const note = form.querySelector(`[data-level="${level}"] [data-level-count]`);
    note.dataset.tone = wanted && wanted[index] > have ? "bad" : "";
    note.textContent = wanted && questions ? `${plural(wanted[index], "question")}, ${have} in the bank` : "";
    summary.querySelector(`[data-target="${level}"]`).textContent = wanted ? wanted[index] : "–";
  });
  const mixSum = form.querySelector("[data-mix-sum]");
  mixSum.dataset.tone = mix === 100 ? "good" : "wait";
  mixSum.textContent = `Adds up to ${mix}%.`;
  summary.querySelector("[data-bank]").textContent =
    `${plural(add(usable.map((group) => group.count)), "question")} in the bank for the chosen units.`;
}

const fits = (section, group) => group.type === section.type && group.marks === section.marks;

/** Sections with the same type and marks share their questions, so their counts are added up first. */
function showMatches(section, filled, usable) {
  const hint = section.row.querySelector("[data-hint]");
  section.row.querySelector(".section-letter").textContent = section.letter;
  hint.dataset.tone = "";
  if (!section.marks) {
    hint.textContent = "";
    return;
  }
  const have = add(usable.filter((group) => fits(section, group)).map((group) => group.count));
  const need = add(filled.filter((other) => other.type === section.type && other.marks === section.marks).map((other) => other.count));
  const isShared = section.filled && need > section.count;
  if (have) {
    hint.textContent = `${plural(have, "matching question")}${isShared ? `, ${need} needed for the sections that share them` : ""}.`;
  } else {
    const known = [...new Set(usable.filter((group) => group.type === section.type).map((group) => group.marks))].sort((a, b) => a - b);
    const others = known.length ? ` It has ${section.type} questions of ${inWords.format(known)} marks.` : "";
    hint.textContent = `The bank has no ${section.type} questions of ${plural(section.marks, "mark")} in the chosen units.${others}`;
  }
  if (need > have || !have) hint.dataset.tone = "bad";
}

// ---------- Steps ----------

const steps = [...form.querySelectorAll("[data-step]")];
const stepItems = [...document.querySelectorAll("[data-stepper] li")];
const next = form.querySelector("[data-next]");
const back = form.querySelector("[data-back]");
const generate = form.querySelector("[data-generate]");
let current = 0;

function show(index, { focus = true } = {}) {
  current = index;
  steps.forEach((step, place) => (step.hidden = place !== index));
  const isLast = index === steps.length - 1;
  next.hidden = isLast;
  generate.hidden = !isLast;
  back.hidden = index === 0;
  // The first step, the subject, was chosen on the page before.
  stepItems.forEach((item, place) => {
    item.classList.toggle("is-done", place < index + 1);
    item.toggleAttribute("aria-current", place === index + 1);
    if (place === index + 1) item.setAttribute("aria-current", "step");
    item.querySelector(".visually-hidden").hidden = place >= index + 1;
  });
  if (focus) {
    steps[index].querySelector("h2").focus({ preventScroll: true });
    document.querySelector("[data-stepper]").scrollIntoView({ block: "nearest" });
  }
}

/** Stops at the first field of this step that the browser finds wrong, and says why. */
function stepIsRight() {
  const wrong = [...steps[current].querySelectorAll("input, select")].find((input) => !input.checkValidity());
  if (wrong) {
    wrong.reportValidity();
    return false;
  }
  if (current !== 1) return true;
  const sections = readSections();
  const half = sections.find((section) => !section.filled && (section.count || section.marks));
  const marks = add(sections.filter((section) => section.filled).map((section) => section.count * section.marks));
  if (!half && marks === whole(form.elements.total_marks.value)) return true;
  if (!half && !marks) form.querySelector("[data-sum]").textContent = "Fill in at least one section.";
  const target = half?.row ?? form.querySelector("[data-rows]");
  ([...target.querySelectorAll("input")].find((input) => !input.value) ?? target.querySelector("input")).focus();
  return false;
}

next.addEventListener("click", () => stepIsRight() && show(current + 1));
back.addEventListener("click", () => show(current - 1));
// Enter in a field sends a form. In the first steps it means Continue.
form.addEventListener("submit", (event) => {
  if (current === steps.length - 1) return;
  event.preventDefault();
  next.click();
});

formRows({ form, noun: "Section", changed: update });
form.addEventListener("input", update);
form.querySelector("[data-tools]").hidden = false;
summary.hidden = false;
update();

const withError = steps.findIndex((step) => step.querySelector(".field-error"));
const refused = form.querySelector(":scope > .notice-bad");
show(withError >= 0 ? withError : refused ? steps.length - 1 : 0, { focus: false });
