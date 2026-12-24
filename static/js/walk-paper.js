// A question paper, from the bank on the left to the paper on the right. The questions are a real draw, made for this page.
import { startWalk } from "./walk.js";

const MOVE = "power2.inOut";
const readout = (name) => `[data-readout="${name}"]`;

/** The line under the bank says what this step found. */
function say(part, before, name, at = 0.2) {
  if (before) part.to(readout(before), { autoAlpha: 0, duration: 0.15 }, 0);
  part.fromTo(readout(name), { autoAlpha: 0, y: 6 }, { autoAlpha: 1, y: 0, duration: 0.35, immediateRender: false }, at);
}

/** How far each chosen question is from its place on the paper, before anything has moved. */
function wayToPaper(stage) {
  const slots = [...stage.querySelectorAll(".slot")];
  return [...stage.querySelectorAll("[data-slot]")]
    .sort((one, two) => one.dataset.slot - two.dataset.slot)
    .map((tile) => {
      const [from, to] = [tile.getBoundingClientRect(), slots[tile.dataset.slot - 1].getBoundingClientRect()];
      return { tile, x: to.left - from.left, y: to.top - from.top };
    });
}

let flights = [];

// A phone has room for the bank or the paper. Each step shows the one it is about.
const phone = matchMedia("(max-width: 767.98px)");
const turnTo = (part, show, hide) => {
  if (phone.matches) part.to(hide, { autoAlpha: 0, duration: 0.2 }, 0).to(show, { autoAlpha: 1, duration: 0.3 }, 0.15);
};
// All of the bank except the chosen questions, which fly to the paper.
const BANK_LEFT_BEHIND = ".bank-title, .bank-name, .bank-key, .bank-marks, .tiles-more, .readouts, .tile-q:not([data-slot])";

startWalk({
  start(stage) {
    flights = wayToPaper(stage);
    if (phone.matches) gsap.set(".bank", { autoAlpha: 0 });
    gsap.set(".readouts p, .chosen, .ring, .bank-marks b, .mini-text, .mini-sum b, .mini-stamp", { autoAlpha: 0 });
    if (stage.querySelector(".strike")) gsap.set(".strike", { autoAlpha: 0, scaleX: 0, transformOrigin: "0 50%" });
  },

  steps: {
    pattern(part) {
      say(part, null, "pattern", 0.9);
      part
        .fromTo(".mini-head > *", { autoAlpha: 0, y: 6 }, { autoAlpha: 1, y: 0, duration: 0.4, stagger: 0.08 }, 0.1)
        .fromTo(".mini-section > p", { autoAlpha: 0, x: 12 }, { autoAlpha: 1, x: 0, duration: 0.4, stagger: 0.25 }, 0.5)
        .fromTo(".slot", { autoAlpha: 0, scale: 0.8 }, { autoAlpha: 1, scale: 1, duration: 0.25, stagger: 0.06 }, 0.7);
    },

    filter(part) {
      turnTo(part, ".bank", ".mini");
      say(part, "pattern", "filter", 0.8);
      part
        .to(".is-other .bank-name", { opacity: 0.45, duration: 0.4 }, 0.2)
        .to(".tile-off", { opacity: 0.25, scale: 0.86, duration: 0.4, stagger: { amount: 0.5 } }, 0.2);
    },

    skip(part, stage) {
      say(part, "filter", "skip", 0.7);
      if (!stage.querySelector(".strike")) return; // no paper was approved yet, and the text says so
      part.to(".strike", { autoAlpha: 1, scaleX: 1, duration: 0.3, stagger: 0.06 }, 0.2).to(".tile-recent", { opacity: 0.4, scale: 0.86, duration: 0.3, stagger: 0.06 }, 0.35);
    },

    totals(part) {
      turnTo(part, ".mini", ".bank");
      say(part, "skip", "totals", 1.4);
      part.fromTo(".mini-sum b", { autoAlpha: 0, scale: 0.8 }, { autoAlpha: 1, scale: 1, duration: 0.35, stagger: 0.35, ease: "back.out(1.6)" }, 0.3);
    },

    difficulty(part) {
      turnTo(part, ".bank", ".mini");
      say(part, "totals", "difficulty", 0.1);
      part.fromTo(`${readout("difficulty")} span`, { autoAlpha: 0, y: 8 }, { autoAlpha: 1, y: 0, duration: 0.4, stagger: 0.35 }, 0.3);
    },

    pick(part) {
      say(part, "difficulty", "pick", 1.3);
      part
        .fromTo(".ring", { autoAlpha: 0, scale: 1.5 }, { autoAlpha: 1, scale: 1, duration: 0.4, stagger: { each: 0.12, from: "random" } }, 0.2)
        .fromTo('[data-marks="first"]', { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3, stagger: 0.12 }, 1.3);
    },

    balance(part, stage) {
      const number = stage.querySelector("[data-count]");
      const counter = { value: 1 };
      say(part, "pick", "balance", 0.1);
      part
        .fromTo(counter, { value: 1 }, {
          value: Number(number.dataset.count), duration: 1.4, ease: "power1.inOut", immediateRender: false,
          onUpdate: () => (number.textContent = Math.round(counter.value)),
        }, 0.2)
        .to('.ring, [data-marks="first"]', { autoAlpha: 0, duration: 0.25 }, 1.4)
        .fromTo(".chosen", { autoAlpha: 0, scale: 0.7 }, { autoAlpha: 1, scale: 1, duration: 0.35, stagger: 0.06, ease: "back.out(1.6)" }, 1.6)
        .fromTo('[data-marks="best"]', { autoAlpha: 0, scale: 0.85 }, { autoAlpha: 1, scale: 1, duration: 0.35, stagger: 0.12 }, 1.8);
    },

    preview(part) {
      turnTo(part, ".mini", BANK_LEFT_BEHIND);
      say(part, "balance", "preview", 2);
      const texts = document.querySelectorAll(".mini-text");
      flights.forEach(({ tile, x, y }, index) => {
        const at = 0.2 + index * 0.16;
        part
          .set(tile, { zIndex: 2 }, at)
          .to(tile, { x, y, duration: 0.7, ease: MOVE }, at)
          .fromTo(texts[index], { autoAlpha: 0, x: -6 }, { autoAlpha: 1, x: 0, duration: 0.3 }, at + 0.6);
      });
    },

    approve(part) {
      say(part, "preview", "approve", 0.7);
      part.fromTo(".mini-stamp", { autoAlpha: 0, scale: 1.35, rotation: -8 }, { autoAlpha: 1, scale: 1, rotation: -8, duration: 0.35, ease: "power3.out" }, 0.4);
    },
  },
});
