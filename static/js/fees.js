// Help while typing on the fee forms. The server checks everything again and works without any of this.
// Amounts are counted in paise, because 0.1 + 0.2 is not 0.3 in JavaScript.

import { formRows } from "./rows.js";

const inRupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const show = (paise) => inRupees.format(paise / 100);

function toPaise(text) {
  const clean = text.replace(/[₹,\s]/g, "");
  const match = /^(\d*)(?:\.(\d{0,2}))?$/.exec(clean);
  if (!clean || clean === "." || !match) return null;
  return Number(match[1] || 0) * 100 + Number((match[2] || "").padEnd(2, "0"));
}

const toText = (paise) => `${Math.floor(paise / 100)}.${String(paise % 100).padStart(2, "0")}`;

/** Shows a part of the form only while one radio button is chosen. */
function showWhile(part, form, name, values) {
  const update = () => (part.hidden = !values.includes(form.elements[name].value));
  form.addEventListener("change", update);
  update();
}

const payment = document.querySelector("[data-payment]");
if (payment) {
  const amount = payment.elements.amount;
  const after = payment.querySelector("[data-after]");
  const pending = toPaise(payment.dataset.pending);
  showWhile(payment.querySelector("[data-reference]"), payment, "mode", ["UPI", "Bank"]);

  const update = () => {
    const paise = toPaise(amount.value);
    after.dataset.tone = paise > pending ? "bad" : "";
    if (!paise) after.textContent = "";
    else if (paise > pending) after.textContent = `${show(paise)} is ${show(paise - pending)} more than what is pending.`;
    else after.textContent = `${show(paise)} leaves ${show(pending - paise)} pending.`;
  };
  const quick = payment.querySelector(".quick-amounts");
  quick.hidden = false;
  quick.addEventListener("click", ({ target }) => {
    if (!target.dataset.amount) return;
    amount.value = target.dataset.amount;
    update();
  });
  amount.addEventListener("input", update);
  update();
}

const assign = document.querySelector("[data-assign]");
if (assign) showWhile(assign.querySelector("[data-roll-number]"), assign, "who", ["student"]);

const terms = document.querySelector("[data-terms]");
if (terms) {
  const sum = terms.querySelector("[data-sum]");
  const amounts = () => [...terms.querySelector("[data-rows]").querySelectorAll('input[name$="-amount"]')];
  const net = () => {
    const concession = toPaise(terms.elements.concession.value || "0");
    return concession === null ? null : toPaise(terms.dataset.total) - concession;
  };

  for (const part of terms.querySelectorAll("[data-plan]")) showWhile(part, terms, "plan", [part.dataset.plan]);

  const update = () => {
    const wanted = net();
    terms.querySelector("[data-net]").textContent = wanted === null || wanted < 0 ? "–" : show(wanted);
    const total = amounts().reduce((all, input) => all + (toPaise(input.value) ?? 0), 0);
    const gap = wanted - total;
    sum.dataset.tone = gap === 0 && total ? "good" : "wait";
    if (!total || wanted === null) sum.textContent = "";
    else if (gap === 0) sum.textContent = `Adds up to ${show(total)}.`;
    else sum.textContent = `Adds up to ${show(total)}, ${show(Math.abs(gap))} too ${gap > 0 ? "little" : "much"}.`;
  };

  formRows({ form: terms, noun: "Instalment", changed: update });
  terms.querySelector("[data-split]").addEventListener("click", () => {
    const wanted = net();
    if (!(wanted > 0)) return;
    const inputs = amounts();
    const each = Math.floor(wanted / inputs.length);
    inputs.forEach((input, index) => {
      input.value = toText(index < inputs.length - 1 ? each : wanted - each * index); // the last one takes the rest
    });
    update();
  });
  terms.addEventListener("input", update);

  terms.querySelector(".part-tools").hidden = false;
  update();
}
