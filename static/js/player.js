// Back, Play, Next and the speed. The page decides what they do, so How it works and the tour share the same buttons.

export const SPEEDS = { slow: 0.6, medium: 1, fast: 1.6 };
const WORDS_PER_SECOND = 3.2; // an easy pace, with a look at the picture in between

/** How long a text needs on the screen, in seconds at Medium. */
export function readingTime(text) {
  return Math.max(5, 1.5 + text.trim().split(/\s+/).length / WORDS_PER_SECOND);
}

export class Player {
  constructor(root, { onMove, onSpeed }) {
    this.buttons = Object.fromEntries([...root.querySelectorAll("[data-move]")].map((button) => [button.dataset.move, button]));
    this.speeds = [...root.querySelectorAll("[data-speed]")];
    for (const [move, button] of Object.entries(this.buttons)) {
      button.addEventListener("click", () => button.getAttribute("aria-disabled") !== "true" && onMove(move));
    }
    for (const button of this.speeds) {
      button.addEventListener("click", () => {
        this.setSpeed(button.dataset.speed);
        onSpeed(SPEEDS[button.dataset.speed]);
      });
    }
  }

  setSpeed(name) {
    for (const button of this.speeds) button.setAttribute("aria-pressed", String(button.dataset.speed === name));
  }

  /** aria-disabled instead of disabled, because disabling the focused button loses the focus. */
  show({ playing, first, last, ended = false }) {
    const { play, back, next } = this.buttons;
    play.querySelector("i").className = `bi bi-${playing ? "pause-fill" : ended ? "arrow-counterclockwise" : "play-fill"}`;
    play.querySelector("span").textContent = playing ? "Pause" : ended ? "Play again" : "Play";
    back.setAttribute("aria-disabled", String(first));
    next.setAttribute("aria-disabled", String(last));
  }
}

/** Left and right arrow keys, unless something else on the page needs them. */
export function onArrowKeys(target, move) {
  target.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const step = { ArrowLeft: "back", ArrowRight: "next" }[event.key];
    if (!step || event.target.closest("input, select, textarea")) return;
    if (target === document && document.querySelector("dialog[open], .modal.show, .offcanvas-lg.show, .dropdown-menu.show")) return;
    event.preventDefault();
    move(step);
  });
}
