// The camera of the attendance and registration pages: picture out, answer in, one at a time.
import { FaceScan } from "./face-scan.js";

const PICTURE_WIDTH = 640;
const PAUSE = 160; // about 6 pictures a second. The server accepts 8

const wait = (time) => new Promise((resolve) => setTimeout(resolve, time));

function cameraProblem(error) {
  switch (error.name) {
    case "NotAllowedError":
    case "SecurityError":
      return /system/i.test(error.message)
        ? ["The camera is blocked by the computer", "Open the camera privacy settings of this computer, allow the browser, then try again."]
        : ["The camera is blocked", "Allow the camera with the icon beside the page address, then try again."];
    case "NotFoundError":
    case "OverconstrainedError":
      return ["No camera found", "Connect a camera, then try again."];
    case "NotReadableError":
    case "AbortError":
      return ["The camera is in use", "Another app has the camera, such as a video call. Close it, then try again."];
    default:
      return ["The camera didn't start", "Try again. If it keeps happening, restart the browser."];
  }
}

export class Camera {
  /** onAnswer gets what the server said about each picture. onStart runs each time the camera opens. */
  constructor(page, { onAnswer, onStart = () => {} }) {
    this.stage = page.querySelector("[data-camera]");
    this.video = this.stage.querySelector("video");
    this.help = this.stage.querySelector("[data-camera-help]");
    this.button = this.stage.querySelector("[data-camera-start]");
    this.line = page.querySelector("[data-instruction]");
    this.scan = new FaceScan(this.stage.querySelector("canvas"), this.video);
    this.canvas = document.createElement("canvas");
    this.onAnswer = onAnswer;
    this.onStart = onStart;
    this.button.addEventListener("click", () => this.start());
    // Before the page leaves, not after: a late answer could otherwise reload it halfway.
    for (const leaving of ["beforeunload", "pagehide"]) {
      addEventListener(leaving, () => this.stop("The camera is off", "Start it again to go on."));
    }
    if ("auto" in this.stage.dataset) this.start();
  }

  say(message, tone = "") {
    // Only real changes, so a screen reader doesn't repeat itself six times a second.
    if (this.line.textContent !== message) this.line.textContent = message;
    this.line.dataset.tone = tone;
  }

  turn(turn) {
    if (!turn) {
      delete this.stage.dataset.turn;
      return;
    }
    this.stage.dataset.turn = turn.direction;
    for (const arc of this.stage.querySelectorAll(".turn-fill")) {
      arc.style.strokeDashoffset = arc.dataset.side === turn.direction ? 1 - turn.progress : 1;
    }
  }

  async start() {
    if (this.stage.dataset.state === "starting") return;
    if (!navigator.mediaDevices?.getUserMedia) {
      const port = location.port ? `:${location.port}` : "";
      this.stop("The camera can't be used at this address", `Browsers only allow it on a secure page. On this computer, open http://localhost${port} instead.`);
      return;
    }
    const run = (this.run = Symbol("run"));
    this.stage.dataset.state = "starting";
    this.say("Starting the camera");
    this.help.textContent = "If the browser asks, allow the camera.";
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } },
      });
      if (this.run === run) {
        this.stream = stream;
        this.video.srcObject = stream;
        await this.video.play();
      }
    } catch (error) {
      if (this.run === run) this.stop(...cameraProblem(error));
      else stream?.getTracks().forEach((track) => track.stop());
      return;
    }
    if (this.run !== run) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    stream.getVideoTracks()[0].addEventListener("ended", () => {
      if (this.run === run) this.stop("The camera was disconnected", "Connect it again, then try again.");
    });
    this.stage.style.setProperty("--picture-shape", this.video.videoWidth / this.video.videoHeight);
    this.stage.dataset.state = "on";
    this.onStart();
    this.first = true;
    await this.watch(run);
  }

  stop(title, help) {
    this.run = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = this.video.srcObject = null;
    this.stage.dataset.state = "off";
    this.scan.clear();
    this.turn(null);
    this.say(title);
    this.help.textContent = help;
    this.button.textContent = "Try again";
  }

  async watch(run) {
    while (this.run === run) {
      const began = performance.now();
      if (document.hidden) {
        await new Promise((resolve) => document.addEventListener("visibilitychange", resolve, { once: true }));
        continue;
      }
      const picture = await this.takePicture();
      if (this.run !== run) return;
      if (picture) await this.send(picture, run);
      await wait(Math.max(PAUSE - (performance.now() - began), 0));
    }
  }

  takePicture() {
    const { videoWidth, videoHeight } = this.video;
    if (!videoWidth) return null;
    this.canvas.width = PICTURE_WIDTH;
    this.canvas.height = Math.round((PICTURE_WIDTH * videoHeight) / videoWidth);
    this.canvas.getContext("2d").drawImage(this.video, 0, 0, this.canvas.width, this.canvas.height);
    return new Promise((resolve) => this.canvas.toBlob(resolve, "image/jpeg", 0.85));
  }

  async send(picture, run) {
    const { url, token } = this.stage.dataset;
    let response;
    let answer;
    try {
      response = await fetch(this.first ? `${url}?start=1` : url, {
        method: "POST",
        headers: { "Content-Type": "image/jpeg", "X-CSRFToken": token, Accept: "application/json" },
        body: picture,
      });
      if (this.run !== run) return;
      if (response.redirected || response.status === 409) {
        location.reload(); // logged out, session closed or consent withdrawn: the page itself says which
        this.run = null;
        return;
      }
      answer = await response.json();
    } catch {
      if (this.run !== run) return;
      if (response) {
        this.stop("This page is out of date", "Reload the page, then start the camera again.");
        return;
      }
      this.scan.show([]);
      this.turn(null);
      this.say("Can't reach the server. Trying again", "wait");
      await wait(2000);
      return;
    }
    if (this.run !== run) return;
    if (response.ok) {
      this.first = false;
      this.onAnswer(answer);
    } else if (answer.stop) {
      this.stop("The camera stopped", answer.error);
    } else {
      if (response.status !== 429) this.say(answer.error, "wait");
      await wait(500);
    }
  }
}
