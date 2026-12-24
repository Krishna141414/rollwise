import { Camera } from "./camera.js";
import { setBusy } from "./ui.js";

const READING_TIME = 2500;

const page = document.querySelector("[data-live]");
const soFar = JSON.parse(document.getElementById("so-far").textContent);
const rowTemplate = document.getElementById("live-row");
const byHand = page.querySelector("[data-by-hand]");
let quietUntil = 0;

function addRow(listName, title, details, pill, id) {
  const list = page.querySelector(`[data-list="${listName}"]`);
  const row = rowTemplate.content.cloneNode(true).firstElementChild;
  row.querySelector("strong").textContent = title;
  row.querySelector("span").textContent = details;
  if (pill) {
    const label = document.createElement("span");
    label.className = `pill pill-${pill === "Present" ? "good" : "bad"}`;
    label.textContent = pill;
    row.append(label);
  }
  if (id) {
    row.dataset.student = id;
    list.querySelector(`[data-student="${id}"]`)?.remove();
  }
  list.prepend(row);
  list.hidden = false;
  page.querySelector(`[data-empty="${listName}"]`).hidden = true;
  const hint = page.querySelector(`[data-with="${listName}"]`);
  if (hint) hint.hidden = false;
}

function addMark(mark) {
  let how = "marked by hand";
  if (mark.method === "Face") {
    how = `match ${mark.score.toFixed(2)}`;
    if (mark.turn_score !== null) how += `, turn match ${mark.turn_score.toFixed(2)}`; // only in demo mode
    if (mark.liveness !== "Yes") how += ", liveness not checked";
  }
  addRow("marked", mark.name, `${mark.roll}, ${mark.time}, ${how}`, mark.status, mark.id);
}

function addStranger(face) {
  const why = face.too_close
    ? `Too close to two students (${face.score.toFixed(2)})`
    : `Closest match ${face.score.toFixed(2)}, needs ${soFar.needed.toFixed(2)}`;
  addRow("strangers", `Unknown face at ${face.time}`, why);
}

function addRefused(check) {
  addRow("refused", `${check.name} at ${check.time}`, check.text);
}

function setCounts(counts) {
  for (const name of ["present", "class"]) page.querySelector(`[data-count="${name}"]`).textContent = counts[name];
}

function suggestByHand(suggested) {
  byHand.classList.toggle("btn-primary", suggested);
  byHand.classList.toggle("btn-secondary", !suggested);
}

// The lists arrive newest first and each row goes on top.
soFar.marked.reverse().forEach(addMark);
soFar.strangers.reverse().forEach(addStranger);
soFar.refused.reverse().forEach(addRefused);

const camera = new Camera(page, {
  onAnswer(answer) {
    answer.marked.forEach(addMark);
    answer.strangers.forEach(addStranger);
    answer.refused.forEach(addRefused);
    setCounts(answer.counts);
    suggestByHand(answer.by_hand);
    camera.scan.show(answer.faces);
    camera.turn(answer.turn);
    if (performance.now() > quietUntil) camera.say(answer.message, answer.tone);
  },
});

const form = document.querySelector("[data-mark-form]");
const formError = form.querySelector("[data-mark-error]");

function showError(text) {
  formError.textContent = text;
  formError.hidden = !text;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (form.dataset.busy) return;
  form.dataset.busy = "true";
  setBusy(event.submitter, true);
  showError("");
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { Accept: "application/json" },
      body: new FormData(form),
    });
    const answer = await response.json();
    if (response.ok) {
      const [mark] = answer.marked;
      addMark(mark);
      setCounts(answer.counts);
      quietUntil = performance.now() + READING_TIME;
      camera.say(`Marked ${mark.status.toLowerCase()}: ${mark.name}`, "good");
      bootstrap.Modal.getInstance(form.closest(".modal")).hide();
      form.reset();
    } else {
      showError(answer.error);
    }
  } catch {
    showError("The mark was not saved. Check the connection, or reload the page and log in again.");
  } finally {
    delete form.dataset.busy;
    setBusy(event.submitter, false);
  }
});
