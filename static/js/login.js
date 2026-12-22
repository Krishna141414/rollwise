// After a wrong login the username is still filled in, so the password is what needs typing.
if (document.querySelector("#login-error")) {
  const password = document.querySelector("#id_password");
  password.setAttribute("aria-describedby", "login-error");
  password.focus();
}

const STEP = 2800;
const REST = 2600;
const ARRIVE = 800;
const LOCK = 1150;
const SCAN_END = 2050;
const TICK = 2300;

const EASE_OUT = "cubic-bezier(0.23, 1, 0.32, 1)";
const EASE_MOVE = "cubic-bezier(0.77, 0, 0.175, 1)";
const EASE_SCAN = "cubic-bezier(0.37, 0, 0.63, 1)";

// The template already shows a still moment of the loop, so without scripts,
// or with reduced motion, that picture simply stays.
const drawing = document.querySelector(".attendance-drawing");
const button = drawing.querySelector("button");
const students = [...drawing.querySelectorAll(".student")];
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

const allDone = STEP * students.length;
const total = allDone + REST;
const stillAt = STEP * students.findIndex((student) => student.querySelector('[opacity="0"]')) + (LOCK + SCAN_END) / 2;

let animations = [];
let paused = false;
let onScreen = false;

function loop(element, frames) {
  const keyframes = frames.map(([time, values, easing = "linear"]) => ({ offset: time / total, easing, ...values }));
  const animation = element.animate(keyframes, { duration: total, iterations: Infinity });
  animation.pause();
  animation.currentTime = stillAt;
  return animation;
}

function buildLoop() {
  const place = (student) => {
    const { e, f } = student.transform.baseVal[0].matrix;
    return { transform: `translate(${e + 48}px, ${f + 48}px)` };
  };
  const eachStep = (frames) => students.flatMap((student, index) => frames(index * STEP, index));
  const scanner = drawing.querySelector(".scanner");
  const line = (y, opacity) => ({ transform: `translateY(${y}px)`, opacity });
  const open = { transform: "scale(1.09)" };
  const closed = { transform: "scale(1)" };

  return [
    loop(scanner, [
      ...eachStep((start, index) => [
        [start, place(students[Math.max(index - 1, 0)]), EASE_MOVE],
        [start + ARRIVE, place(students[index])],
      ]),
      [allDone + 400, place(students.at(-1))],
      [allDone + 400, place(students[0])],
      [total, place(students[0])],
    ]),
    // The brackets fade out after the last student and come back at the first one.
    loop(scanner, [
      [0, { opacity: 0 }],
      [400, { opacity: 1 }],
      [allDone, { opacity: 1 }],
      [allDone + 300, { opacity: 0 }],
      [total, { opacity: 0 }],
    ]),
    loop(drawing.querySelector(".brackets"), [
      ...eachStep((start) => [
        [start, closed, EASE_OUT],
        [start + 300, open],
        [start + ARRIVE, open, EASE_OUT],
        [start + LOCK, closed],
      ]),
      [total, closed],
    ]),
    loop(drawing.querySelector(".scan-line"), [
      ...eachStep((start) => [
        [start, line(-42, 0)],
        [start + LOCK, line(-42, 0), EASE_SCAN],
        [start + LOCK + 100, line(-41, 1), EASE_SCAN],
        [start + SCAN_END - 100, line(41, 1), EASE_SCAN],
        [start + SCAN_END, line(42, 0)],
      ]),
      [total, line(42, 0)],
    ]),
    ...students.flatMap((student, index) => {
      const start = index * STEP;
      const [waiting, seen] = [{ opacity: 0.5 }, { opacity: 1 }];
      const [hidden, shown] = [{ opacity: 0, transform: "scale(0.8)" }, { opacity: 1, transform: "scale(1)" }];
      return [
        loop(student, [
          [0, waiting],
          [start + ARRIVE, waiting, EASE_OUT],
          [start + LOCK, seen],
          [total - 700, seen, EASE_OUT],
          [total, waiting],
        ]),
        loop(student.querySelector(".tick"), [
          [0, hidden],
          [start + SCAN_END, hidden, EASE_OUT],
          [start + TICK, shown],
          [total - 700, shown, EASE_OUT],
          [total, hidden],
        ]),
      ];
    }),
  ];
}

function update() {
  if (reducedMotion.matches) {
    animations.forEach((animation) => animation.cancel());
    animations = [];
  } else if (!animations.length) {
    animations = buildLoop();
  }
  const playing = onScreen && !paused;
  animations.forEach((animation) => (playing ? animation.play() : animation.pause()));
  button.hidden = reducedMotion.matches;
  button.setAttribute("aria-label", paused ? "Play the drawing" : "Pause the drawing");
  button.firstElementChild.className = paused ? "bi bi-play-fill" : "bi bi-pause-fill";
}

button.addEventListener("click", () => {
  paused = !paused;
  update();
});
reducedMotion.addEventListener("change", update);
// Phones hide the drawing, so there it never starts.
new IntersectionObserver(([entry]) => {
  onScreen = entry.isIntersecting;
  update();
}).observe(drawing);
