// After a new draw, the questions slide from the bank into their sections. Loaded only then.

const sheet = document.querySelector(".sheet");
// Opening the paper again later must not repeat it.
history.replaceState(null, "", location.pathname);

if (matchMedia("(prefers-reduced-motion: reduce)").matches || !window.gsap) {
  sheet.classList.remove("is-drawn");
} else {
  const sections = [...sheet.querySelectorAll("table")];
  const rows = sheet.querySelectorAll("tbody tr").length;
  const timeline = gsap.timeline({ defaults: { duration: 0.5, ease: "power3.out" } });
  const each = Math.min(0.07, 1.4 / rows); // a long paper isn't slower than a short one

  for (const [index, section] of sections.entries()) {
    const start = index ? ">-0.35" : 0.1;
    timeline
      .from(section.querySelectorAll("caption, thead"), { autoAlpha: 0, duration: 0.25 }, start)
      .from(section.querySelectorAll("tbody tr"), { x: 140, autoAlpha: 0, stagger: each, clearProps: "all" }, "<0.08");
  }
  sheet.classList.remove("is-drawn"); // the timeline holds the start positions from here
}
