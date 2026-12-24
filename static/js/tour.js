// The guided tour of demo mode. It opens the real pages one after the other and points at one part of each.
// It only follows links and scrolls. It never presses anything on a page, sends a form or opens the camera.
import { Player, SPEEDS, onArrowKeys, readingTime } from "./player.js";

const KEPT = "tour"; // in sessionStorage, so the tour goes on after a page change
const STALE = 60_000; // a page change takes a moment. Anything older belongs to a tour that is over
const EDGE = 12;
const AROUND = 8; // between the part of the page and its frame

const steps = JSON.parse(document.getElementById("tour-steps").textContent);
const dialog = document.querySelector(".tour");
const card = dialog.querySelector(".tour-card");
const shade = dialog.querySelector(".tour-shade");
const corners = [...dialog.querySelectorAll(".tour-corners i")];
const status = dialog.querySelector("[role=status]");
const startButton = document.querySelector(".tour-start");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");

const box = { x: 0, y: 0, w: 0, h: 0 }; // the clear part of the shade
const tour = { step: 0, direction: 1, playing: true, speed: "medium", button: "play" };
let target = null;
let leaving = false;
let moving;
let clock;

const player = new Player(dialog, {
  onMove: (move) => {
    tour.button = move;
    if (move === "play") togglePlay();
    else step(move === "next" ? 1 : -1);
  },
  onSpeed: (speed) => {
    tour.speed = Object.keys(SPEEDS).find((name) => SPEEDS[name] === speed);
    clock?.timeScale(speed);
    moving?.timeScale(speed);
    keep();
  },
});

const keep = () => sessionStorage.setItem(KEPT, JSON.stringify({ ...tour, time: Date.now() }));
const isHere = (index) => steps[index].url === location.pathname;

function find(index) {
  const found = document.querySelector(steps[index].selector);
  return found?.getClientRects().length ? found : null;
}

function step(direction) {
  if (leaving) return;
  const index = tour.step + direction;
  if (index >= 0 && index < steps.length) visit(index, direction);
}

/** Shows a step, or opens its page first. A step whose part isn't on the page is skipped. */
function visit(index, direction) {
  while (steps[index] && isHere(index) && !find(index)) {
    console.info(`Tour: skipped "${steps[index].title}", because ${steps[index].selector} is not on this page.`);
    index += direction;
  }
  if (index < 0) return visit(0, 1);
  if (index >= steps.length) return close();
  Object.assign(tour, { step: index, direction });
  keep();
  if (isHere(index)) {
    show();
  } else {
    leaving = true;
    clock?.pause();
    location.assign(steps[index].url);
  }
}

function show() {
  const { title, text } = steps[tour.step];
  const wasOpen = dialog.open;
  target = find(tour.step);
  dialog.querySelector("h2").textContent = title;
  dialog.querySelector("#tour-text").textContent = text;
  dialog.querySelector(".tour-count").textContent = `Stop ${tour.step + 1} of ${steps.length}`;
  if (wasOpen) {
    status.textContent = `Stop ${tour.step + 1} of ${steps.length}: ${title}. ${text}`;
  } else {
    dialog.showModal();
    player.setSpeed(tour.speed);
    player.buttons[tour.button].focus({ preventScroll: true });
  }
  update();
  scrollToTarget();
  frame(wasOpen);
  startClock();
}

/** The caption stays at the bottom, so its buttons never move away from the pointer. The page gets the rest. */
function room() {
  const top = Math.max(document.querySelector(".topbar").getBoundingClientRect().bottom, 0) + EDGE + AROUND;
  return { top, bottom: card.getBoundingClientRect().top - EDGE - AROUND };
}

function scrollToTarget() {
  const { top, bottom } = room();
  const place = target.getBoundingClientRect();
  if (place.top < top || place.bottom > bottom) scrollBy({ top: place.top - top, behavior: "instant" });
}

function placeOfTarget() {
  const { top, bottom } = room();
  const place = target.getBoundingClientRect();
  const y = Math.min(Math.max(place.top, top), bottom) - AROUND;
  const x = Math.max(place.left - AROUND, 4);
  return {
    x, y,
    w: Math.min(place.right + AROUND, document.documentElement.clientWidth - 4) - x,
    h: Math.max(Math.min(place.bottom, bottom) + AROUND - y, 0),
  };
}

function frame(isMoving) {
  moving?.kill();
  const place = placeOfTarget();
  if (reduced.matches) {
    Object.assign(box, place);
    draw();
    return;
  }
  // On a new page the corners settle on the part from a little outside, like the face scan does.
  if (!isMoving) Object.assign(box, { x: place.x - 24, y: place.y - 24, w: place.w + 48, h: place.h + 48 });
  moving = gsap.to(box, { ...place, duration: isMoving ? 0.7 : 0.5, ease: isMoving ? "power3.inOut" : "power3.out", onUpdate: draw, onComplete: follow });
  moving.timeScale(SPEEDS[tour.speed]);
  draw();
}

function draw() {
  const [left, top, right, bottom] = [box.x, box.y, box.x + box.w, box.y + box.h];
  const points = [[left, top], [left, bottom], [right, bottom], [right, top], [left, top]].map(([x, y]) => `${x}px ${y}px`);
  shade.style.clipPath = `polygon(evenodd, 0 0, 100% 0, 100% 100%, 0 100%, 0 0, ${points.join(", ")})`;
  [[left, top], [right, top], [right, bottom], [left, bottom]].forEach(([x, y], index) => {
    corners[index].style.transform = `translate(${x}px, ${y}px) rotate(${index * 90}deg)`;
  });
}

/** After a scroll or a new window size, without any movement of its own. */
function follow() {
  if (!dialog.open || moving?.isActive()) return;
  Object.assign(box, placeOfTarget());
  draw();
}

function startClock() {
  clock?.kill();
  const { title, text } = steps[tour.step];
  clock = gsap.fromTo(".tour-time i", { scaleX: 0 }, {
    scaleX: 1, duration: readingTime(`${title} ${text}`), ease: "none", paused: true, onComplete: next,
  });
  clock.timeScale(SPEEDS[tour.speed]);
  if (tour.playing) clock.play();
}

function next() {
  if (tour.step < steps.length - 1) {
    step(1);
  } else {
    tour.playing = false;
    keep();
    update();
  }
}

function togglePlay() {
  tour.playing = !tour.playing;
  keep();
  if (tour.playing && tour.step === steps.length - 1 && clock.progress() === 1) return visit(0, 1);
  if (tour.playing) clock.play();
  else clock.pause();
  update();
}

function update() {
  const last = tour.step === steps.length - 1;
  player.show({ playing: tour.playing, first: tour.step === 0, last, ended: last && clock?.progress() === 1 });
}

function close() {
  sessionStorage.removeItem(KEPT);
  clock?.kill();
  moving?.kill();
  if (leaving) stop(); // the next page was already on its way
  leaving = false;
  if (dialog.open) dialog.close();
  startButton.focus({ preventScroll: true });
}

/** On a page the tour just opened, or one that somebody went back to. */
function resume() {
  let kept;
  try {
    kept = JSON.parse(sessionStorage.getItem(KEPT));
  } catch {
    kept = null;
  }
  if (!kept || Date.now() - kept.time > STALE || !steps[kept.step]) {
    sessionStorage.removeItem(KEPT);
    return;
  }
  Object.assign(tour, { step: kept.step, direction: kept.direction, playing: kept.playing, speed: kept.speed, button: kept.button });
  if (!isHere(tour.step)) {
    const here = steps.findIndex((_, index) => isHere(index));
    if (here < 0) {
      sessionStorage.removeItem(KEPT);
      return;
    }
    Object.assign(tour, { step: here, direction: 1, playing: false }); // the Back button of the browser
  }
  visit(tour.step, tour.direction);
}

startButton.hidden = false;
startButton.addEventListener("click", () => {
  Object.assign(tour, { playing: true, button: "play" });
  visit(0, 1);
});
dialog.querySelector("[data-close]").addEventListener("click", close);
dialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  close();
});
onArrowKeys(dialog, (move) => step(move === "next" ? 1 : -1));

// Tab goes round inside the tour instead of leaving it for the buttons of the browser.
dialog.addEventListener("keydown", (event) => {
  if (event.key !== "Tab") return;
  const buttons = [...dialog.querySelectorAll("button")];
  const [from, to] = event.shiftKey ? [buttons[0], buttons.at(-1)] : [buttons.at(-1), buttons[0]];
  if (document.activeElement === from) {
    event.preventDefault();
    to.focus();
  }
});

addEventListener("resize", () => {
  if (!dialog.open) return;
  moving?.kill();
  scrollToTarget();
  follow();
});
addEventListener("scroll", follow, { passive: true });
addEventListener("pagehide", () => dialog.open && keep());
addEventListener("pageshow", (event) => {
  if (!event.persisted) return;
  leaving = false;
  if (dialog.open) resume();
});

resume();
