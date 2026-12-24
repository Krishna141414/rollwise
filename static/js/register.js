import { Camera } from "./camera.js";

const page = document.querySelector("[data-register]");
const steps = page.querySelectorAll(".stepper li");
const looksLike = page.querySelector("[data-looks-like]");
let taken = 0;

function showStep(done) {
  steps.forEach((step, index) => {
    step.classList.toggle("is-done", index < done);
    step.querySelector(".visually-hidden").hidden = index >= done;
    if (index === done) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  });
}

const camera = new Camera(page, {
  onStart() {
    taken = 0;
    showStep(0);
    looksLike.hidden = true;
  },
  onAnswer(answer) {
    camera.scan.show(answer.faces.map((face) => ({ ...face, locked: !answer.problem })));
    camera.turn(answer.turn);
    camera.say(answer.message, answer.tone);
    if (answer.taken !== taken) {
      taken = answer.taken;
      showStep(taken);
      camera.scan.pass();
    }
    if (answer.done) {
      camera.stop("Face registered", "The camera is off.");
      location.assign(page.dataset.done);
    } else if (answer.looks_like) {
      camera.stop(answer.message, "The camera is off. Nothing is saved yet.");
      looksLike.querySelector("[data-other]").textContent = `${answer.looks_like.name} (${answer.looks_like.roll})`;
      looksLike.hidden = false;
      looksLike.querySelector("button").focus();
    }
  },
});

looksLike.querySelector('button[type="button"]').addEventListener("click", () => camera.start());
