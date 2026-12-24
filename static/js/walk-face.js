// Face attendance, drawn. The left side is the camera, the right side changes with each step.
import { startWalk } from "./walk.js";

const MOVE = "power2.inOut"; // for things that travel. Things that appear use the default, which starts fast
const TILT = -9;
const CELLS = { columns: 16, rows: 8, size: 10, gap: 3 };

function drawCells(group) {
  if (group.childElementCount) return;
  const { columns, rows, size, gap } = CELLS;
  const left = 360 - (columns * (size + gap) - gap) / 2;
  for (let index = 0; index < columns * rows; index++) {
    const cell = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    const place = { x: left + (index % columns) * (size + gap), y: 82 + Math.floor(index / columns) * (size + gap) };
    for (const [name, value] of Object.entries({ ...place, width: size, height: size, rx: 2 })) cell.setAttribute(name, value);
    cell.setAttribute("class", `cell cell-${(index * 7 + Math.floor(index / 5) * 3) % 4}`);
    group.append(cell);
  }
}

const scene = (name) => `[data-scene="${name}"]`;

/** The picture of the last step leaves before the next one comes. */
function change(part, from, to) {
  part.to(scene(from), { autoAlpha: 0, duration: 0.2 }, 0);
  part.fromTo(scene(to), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3, immediateRender: false }, 0.15);
}

const pop = [{ autoAlpha: 0, scale: 0.7, transformOrigin: "50% 50%" }, { autoAlpha: 1, scale: 1, duration: 0.35, ease: "back.out(1.6)" }];

startWalk({
  start(stage) {
    drawCells(stage.querySelector(".cells"));
    gsap.set("[data-scene]:not([data-scene=consent]), .scanner, .scan-line, .points circle, .flash, .badge, .turn-arc, .brackets-wait", { autoAlpha: 0 });
    gsap.set(".head, .tilted, .crop", { rotation: TILT, svgOrigin: "0 19" });
    gsap.set(".turn-done, .signature", { strokeDashoffset: 1 });
    gsap.set(".bar", { scaleX: 0, transformOrigin: "0 50%" });
    gsap.set(".limit path", { scaleY: 0, transformOrigin: "50% 0" });
  },

  steps: {
    consent(part) {
      part
        .fromTo(".paper", { autoAlpha: 0, y: 14 }, { autoAlpha: 1, y: 0 }, 0)
        .to(".signature", { strokeDashoffset: 0, duration: 0.7, ease: MOVE }, 0.5)
        .fromTo(".paper .stamp", ...pop, 1.15)
        .fromTo(".sample", { autoAlpha: 0, scale: 0.7, transformOrigin: "50% 50%" }, { autoAlpha: 1, scale: 1, duration: 0.35, stagger: 0.12 }, 1.5);
    },

    picture(part) {
      change(part, "consent", "picture");
      part
        .fromTo(".flash", { autoAlpha: 0 }, { autoAlpha: 0.7, duration: 0.08, ease: "none" }, 0.3)
        .to(".flash", { autoAlpha: 0, duration: 0.4 }, 0.38)
        .fromTo(".photo", { x: -236, y: 40, scale: 1.3, autoAlpha: 0, transformOrigin: "50% 50%" }, { x: 0, y: 0, scale: 1, autoAlpha: 1, duration: 0.9, ease: MOVE }, 0.4)
        .fromTo(`${scene("picture")} text`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.35, stagger: 0.3 }, 1.2);
    },

    find(part) {
      change(part, "picture", "find");
      part
        .fromTo(".scanner", { autoAlpha: 0, scale: 1.3, transformOrigin: "50% 50%" }, { autoAlpha: 1, scale: 1, duration: 0.6 }, 0.1)
        .fromTo(".scan-line", { autoAlpha: 0, y: -42 }, { autoAlpha: 1, duration: 0.12 }, 0.7)
        .to(".scan-line", { y: 42, duration: 0.9, ease: "sine.inOut" }, 0.7)
        .to(".scan-line", { autoAlpha: 0, duration: 0.15 }, 1.5)
        .fromTo(".points circle", { autoAlpha: 0, scale: 0.6, transformOrigin: "50% 50%" }, { autoAlpha: 1, scale: 1, duration: 0.3, stagger: 0.12 }, 1.3)
        .fromTo(`${scene("find")} > :nth-child(-n+2)`, { autoAlpha: 0, y: 8 }, { autoAlpha: 1, y: 0, duration: 0.4 }, 0.6)
        .fromTo(`${scene("find")} > :nth-child(n+3)`, { autoAlpha: 0, y: 8 }, { autoAlpha: 1, y: 0, duration: 0.4 }, 1.5);
    },

    "line-up"(part) {
      change(part, "find", "line-up");
      part
        .fromTo(".lined-up", { x: -236, y: 22, scale: 0.8, transformOrigin: "50% 50%" }, { x: 0, y: 0, scale: 1, duration: 0.8, ease: MOVE }, 0.1)
        .fromTo(".guides", { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 }, 0.9)
        .to(".crop", { rotation: 0, duration: 0.8, ease: MOVE }, 1.2)
        .fromTo(`${scene("line-up")} > text`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.35 }, 1.9);
    },

    numbers(part) {
      change(part, "line-up", "numbers");
      part
        .to(".points circle", { autoAlpha: 0, duration: 0.2 }, 0)
        .fromTo(".cell", { autoAlpha: 0, scale: 0.6, transformOrigin: "50% 50%" }, {
          autoAlpha: 1, scale: 1, duration: 0.35, stagger: { amount: 1.1, from: "start", grid: [CELLS.rows, CELLS.columns], axis: "x" },
        }, 0.3)
        .fromTo(`${scene("numbers")} text`, { autoAlpha: 0, y: 8 }, { autoAlpha: 1, y: 0, duration: 0.4, stagger: 0.1 }, 1.2);
    },

    compare(part) {
      change(part, "numbers", "compare");
      part
        .fromTo(".score-row", { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3, stagger: 0.08 }, 0.2)
        .to(".score-row .bar", { scaleX: 1, duration: 0.7, stagger: 0.1 }, 0.5)
        .to(`${scene("compare")} .limit path`, { scaleY: 1, duration: 0.5 }, 1.2)
        .fromTo(`${scene("compare")} .limit text`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 }, 1.2)
        .fromTo(".score-tick", ...pop, 1.7)
        .fromTo(".lock-fill", { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.2, stagger: 0.35 }, 1.9);
    },

    turn(part) {
      change(part, "compare", "turn");
      part
        .fromTo(".side-chosen", { x: 0 }, { x: 96, duration: 0.3, ease: MOVE, repeat: 3, yoyo: true }, 0.3)
        .fromTo(`${scene("turn")} text`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.35, stagger: 0.15 }, 1.5)
        .fromTo(".turn-arc", { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.25 }, 1.5)
        .to(".turn-done", { strokeDashoffset: 0, duration: 1.1, ease: MOVE }, 1.9)
        .to(".head", { rotation: 0, duration: 1.1, ease: MOVE }, 1.9)
        .to(".head .front", { x: -6.5, duration: 1.1, ease: MOVE }, 1.9)
        .to(".fringe", { x: -1.4, duration: 1.1, ease: MOVE }, 1.9);
    },

    "turned-match"(part) {
      change(part, "turn", "turned-match");
      part
        .fromTo(".turned-row", { autoAlpha: 0, x: 10 }, { autoAlpha: 1, x: 0, duration: 0.4, stagger: 0.12 }, 0.2)
        .to(`${scene("turned-match")} .bar`, { scaleX: 1, duration: 0.7, stagger: 0.15 }, 0.6)
        .to(`${scene("turned-match")} .limit path`, { scaleY: 1, duration: 0.5 }, 1.3)
        .fromTo(`${scene("turned-match")} .limit text`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 }, 1.3);
    },

    present(part) {
      change(part, "turned-match", "present");
      part
        .to(".turn-arc", { autoAlpha: 0, duration: 0.25 }, 0)
        .to(".head .front, .fringe", { x: 0, duration: 0.7, ease: MOVE }, 0.1)
        .fromTo(".camera-edge ~ .badge-good", ...pop, 0.9)
        .fromTo(".mark-card", { autoAlpha: 0, x: -24 }, { autoAlpha: 1, x: 0, duration: 0.5 }, 0.8)
        .fromTo(".mark-card .stamp", ...pop, 1.2);
    },

    failed(part) {
      change(part, "present", "failed");
      part
        .to(".camera-edge ~ .badge-good", { autoAlpha: 0, duration: 0.2 }, 0)
        .to(".scanner .brackets:not(.brackets-wait)", { autoAlpha: 0, duration: 0.3 }, 0.3)
        .to(".brackets-wait", { autoAlpha: 1, duration: 0.3 }, 0.3)
        .fromTo(".camera-edge ~ .badge-wait", ...pop, 0.5)
        .fromTo(".attempt", { autoAlpha: 0, scale: 0.7, transformOrigin: "50% 50%" }, { autoAlpha: 1, scale: 1, duration: 0.3, stagger: 0.45 }, 0.5)
        .fromTo(`${scene("failed")} > text`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 }, 1.7)
        .fromTo(".by-hand", { autoAlpha: 0, y: 10 }, { autoAlpha: 1, y: 0, duration: 0.45 }, 2);
    },
  },
});
