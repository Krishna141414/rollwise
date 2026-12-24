// Plays the steps of a How it works page: one GSAP timeline with a label for each step.
import { Player, SPEEDS, onArrowKeys, readingTime } from "./player.js";

/** scene.start() sets the first picture. scene.steps has a function for each step that adds its movement to a timeline. */
export function startWalk(scene) {
  const page = document.querySelector("[data-player]");
  const stage = page.querySelector(".stage");
  const steps = [...page.querySelectorAll(".walk-steps > li")];
  const bars = [...page.querySelectorAll(".walk-progress i")];
  const list = page.querySelector(".walk-list");
  const status = page.querySelector("[role=status]");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const reading = steps.map((step) => readingTime(step.querySelector(".walk-text > p").textContent + (step.querySelector("ul")?.textContent ?? "")));

  let timeline;
  let context;
  let starts = [];
  let settled = []; // when the movement of a step is over and only reading is left
  let current = 0;
  let playing = false;
  let speed = SPEEDS.medium;

  const player = new Player(page, {
    onMove: (move) => (move === "play" ? togglePlay() : go(current + (move === "next" ? 1 : -1))),
    onSpeed: (value) => timeline.timeScale((speed = value)),
  });

  function build() {
    context?.revert();
    context = gsap.context(() => {
      scene.start(stage);
      timeline = gsap.timeline({ paused: true, onUpdate: follow, onComplete: end });
      starts = [];
      settled = [];
      let start = 0;
      steps.forEach((step, index) => {
        const part = gsap.timeline({ defaults: { duration: 0.6, ease: "power3.out" } });
        scene.steps[step.id](part, stage);
        // Without movement each step shows its end at once. Everything else stays the same.
        if (reduced.matches) part.timeScale(1000);
        const length = part.duration() / part.timeScale();
        timeline.addLabel(step.id, start).add(part, start);
        starts.push(start);
        settled.push(start + length);
        start += Math.max(reading[index], length + 2);
      });
      timeline.set({}, {}, start); // time to read the last step too
    }, stage);
    // Once through, so every tween knows its first values and jumping to any step is exact.
    timeline.progress(1, true).progress(0, true).timeScale(speed);
  }

  /** The list keeps the height of its longest step, so nothing below it moves while the steps change. */
  function reserveHeight() {
    list.style.minHeight = "";
    const heights = steps.map((_, index) => {
      markStep(index);
      return list.offsetHeight;
    });
    list.style.minHeight = `${Math.max(...heights)}px`;
  }

  /** Always from the start of a step, so any number of quick presses ends in the right picture. */
  function go(index) {
    if (index < 0 || index >= steps.length) return;
    timeline.pause(starts[index], true);
    show(index);
    timeline.play();
  }

  function togglePlay() {
    playing = !playing;
    if (playing && timeline.progress() === 1) {
      go(0);
    } else {
      update();
      if (playing) timeline.play();
      else timeline.pause();
    }
  }

  function follow() {
    const time = timeline.time();
    if (playing) {
      const index = starts.findLastIndex((start) => start <= time + 0.001);
      if (index !== current) show(index);
    } else if (time >= settled[current]) {
      timeline.pause();
    }
    drawProgress(time);
  }

  function drawProgress(time) {
    const length = (starts[current + 1] ?? timeline.duration()) - starts[current];
    bars.forEach((bar, index) => {
      const part = playing ? Math.min((time - starts[current]) / length, 1) : 1;
      bar.style.transform = `scaleX(${index < current ? 1 : index > current ? 0 : part})`;
    });
  }

  function end() {
    if (!playing) return;
    playing = false;
    update();
  }

  function show(index) {
    current = index;
    markStep(index);
    const [title, text] = [steps[index].querySelector("h3 a"), steps[index].querySelector(".walk-text > p")];
    status.textContent = `Step ${index + 1} of ${steps.length}: ${title.lastChild.textContent.trim()}. ${text.textContent}`;
    update();
  }

  function markStep(index) {
    steps.forEach((step, number) => {
      step.classList.toggle("is-done", number < index);
      const link = step.querySelector("a");
      if (number === index) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    });
  }

  function update() {
    const ended = !playing && timeline.progress() === 1;
    player.show({ playing, ended, first: current === 0, last: current === steps.length - 1 });
    drawProgress(timeline.time());
  }

  /** Keeps the step when the window or the motion setting changes. */
  function rebuild() {
    reserveHeight();
    build();
    go(current);
  }

  reserveHeight();
  build();
  const linked = steps.findIndex((step) => `#${step.id}` === location.hash);
  go(Math.max(linked, 0));
  status.textContent = ""; // nothing to announce before somebody moves

  steps.forEach((step, index) => {
    step.querySelector("a").addEventListener("click", (event) => {
      event.preventDefault();
      history.replaceState(null, "", `#${step.id}`);
      go(index);
    });
  });
  onArrowKeys(document, (move) => go(current + (move === "next" ? 1 : -1)));
  reduced.addEventListener("change", rebuild);

  let width = stage.clientWidth;
  let waiting;
  new ResizeObserver(() => {
    if (stage.clientWidth === width) return;
    width = stage.clientWidth;
    clearTimeout(waiting);
    waiting = setTimeout(rebuild, 150);
  }).observe(stage);
}
