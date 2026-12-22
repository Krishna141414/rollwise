// Draws on top of the camera: corner brackets settle on a face, one line passes, then the name appears.

const SETTLE = 200;
const LINE = 520;
const NAME = 160;
const FADE = 150;

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const easeOut = (t) => 1 - (1 - t) ** 3;
const easeInOut = (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);
const part = (now, from, length) => Math.min(Math.max((now - from) / length, 0), 1);

export class FaceScan {
  constructor(canvas, video) {
    this.canvas = canvas;
    this.video = video;
    this.pen = canvas.getContext("2d");
    this.tracks = [];
    new ResizeObserver(() => this.resize()).observe(canvas);
  }

  resize() {
    const ratio = devicePixelRatio || 1;
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    this.canvas.width = this.width * ratio;
    this.canvas.height = this.height * ratio;
    this.pen.setTransform(ratio, 0, 0, ratio, 0, 0);
  }

  /** Faces as the server found them. Boxes are parts of the picture, from 0 to 1. */
  show(faces) {
    const now = performance.now();
    const free = this.tracks.filter((track) => !track.goneAt);
    for (const face of faces) {
      const target = this.place(face.box);
      const near = free
        .map((track) => ({ track, distance: Math.hypot(track.target.x - target.x, track.target.y - target.y) }))
        .sort((a, b) => a.distance - b.distance)[0];
      let track = near && near.distance < target.w ? near.track : null;
      if (track) {
        free.splice(free.indexOf(track), 1);
      } else {
        track = { ...target, lockedAt: 0, name: "" };
        this.tracks.push(track);
      }
      track.target = target;
      if (face.locked && (!track.lockedAt || track.name !== face.name)) track.lockedAt = now;
      if (!face.locked) track.lockedAt = 0;
      track.name = face.name ?? "";
    }
    for (const track of free) track.goneAt = now;
    if (!this.running) {
      this.running = true;
      this.last = now;
      requestAnimationFrame((time) => this.draw(time));
    }
  }

  /** Runs the line once more over every face that is held. */
  pass() {
    for (const track of this.tracks) if (track.lockedAt) track.lockedAt = performance.now();
  }

  clear() {
    this.tracks = [];
  }

  /** From the sent picture to the preview, which is mirrored and cropped to fill its frame. */
  place([x, y, w, h]) {
    const { videoWidth, videoHeight } = this.video;
    const scale = Math.max(this.width / videoWidth, this.height / videoHeight);
    const left = (this.width - videoWidth * scale) / 2;
    const top = (this.height - videoHeight * scale) / 2;
    return {
      x: left + (1 - x - w / 2) * videoWidth * scale,
      y: top + (y + h / 2) * videoHeight * scale,
      w: w * videoWidth * scale,
      h: h * videoHeight * scale,
    };
  }

  draw(now) {
    this.tracks = this.tracks.filter((track) => !track.goneAt || now - track.goneAt < FADE);
    this.pen.clearRect(0, 0, this.width, this.height);
    if (!this.tracks.length) {
      this.running = false;
      return;
    }
    const style = getComputedStyle(this.canvas);
    this.colours = ["--on-camera", "--camera", "--scan"].map((name) => style.getPropertyValue(name));
    this.font = style.fontFamily;
    const follow = reducedMotion.matches ? 1 : 1 - Math.exp(-(now - this.last) / 70);
    this.last = now;
    for (const track of this.tracks) {
      for (const side of ["x", "y", "w", "h"]) track[side] += (track.target[side] - track[side]) * follow;
      this.drawFace(track, now);
    }
    requestAnimationFrame((time) => this.draw(time));
  }

  drawFace(track, now) {
    const { pen } = this;
    const [light, dark, accent] = this.colours;
    const still = reducedMotion.matches;
    const settled = !track.lockedAt ? 0 : still ? 1 : easeOut(part(now, track.lockedAt, SETTLE));
    const size = 1.55 - 0.3 * settled;
    const width = track.w * size;
    const height = track.h * size * 0.94;
    const x = track.x - width / 2;
    const y = track.y - height / 2;
    const visible = track.goneAt ? 1 - part(now, track.goneAt, FADE) : 1;

    pen.lineCap = pen.lineJoin = "round";
    const thick = Math.min(Math.max(track.w * 0.03, 2.5), 6);
    const corners = this.corners(x, y, width, height);
    pen.globalAlpha = visible * 0.5;
    pen.strokeStyle = dark;
    pen.lineWidth = thick + 3;
    pen.stroke(corners);
    pen.globalAlpha = visible * (0.7 + 0.3 * settled);
    pen.strokeStyle = light;
    pen.lineWidth = thick;
    pen.stroke(corners);
    if (!track.lockedAt) return;

    const line = part(now, track.lockedAt + SETTLE, LINE);
    if (!still && line > 0 && line < 1) {
      const at = y + height * easeInOut(line);
      pen.globalAlpha = visible * Math.min(1, Math.sin(Math.PI * line) * 2);
      pen.strokeStyle = accent;
      pen.lineWidth = thick;
      pen.beginPath();
      pen.moveTo(x + thick * 2, at);
      pen.lineTo(x + width - thick * 2, at);
      pen.stroke();
    }
    const shown = still ? 1 : part(now, track.lockedAt + SETTLE + LINE, NAME);
    if (track.name && shown) this.drawName(track.name, track.x, y, visible * shown);
  }

  corners(x, y, width, height) {
    const arm = Math.min(width, height) * 0.2;
    const round = arm * 0.55;
    const path = new Path2D();
    for (const [cornerX, cornerY, right, down] of [
      [x, y, 1, 1], [x + width, y, -1, 1], [x + width, y + height, -1, -1], [x, y + height, 1, -1],
    ]) {
      path.moveTo(cornerX + arm * right, cornerY);
      path.lineTo(cornerX + round * right, cornerY);
      path.quadraticCurveTo(cornerX, cornerY, cornerX, cornerY + round * down);
      path.lineTo(cornerX, cornerY + arm * down);
    }
    return path;
  }

  /** Above the face, because the turn guide is at the bottom of the picture. */
  drawName(name, centre, top, visible) {
    const { pen } = this;
    const [light, dark] = this.colours;
    pen.font = `600 16px ${this.font}`;
    const width = Math.min(pen.measureText(name).width + 24, this.width - 16);
    const x = Math.min(Math.max(centre - width / 2, 8), this.width - width - 8);
    const y = Math.max(top - 44, 8);
    pen.globalAlpha = visible * 0.88;
    pen.fillStyle = dark;
    pen.beginPath();
    pen.roundRect(x, y, width, 32, 6);
    pen.fill();
    pen.globalAlpha = visible;
    pen.fillStyle = light;
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.fillText(name, x + width / 2, y + 17, width - 16);
  }
}
