// Shows how many students of the chosen class can be recognised. The camera page says it again without this.

const classes = JSON.parse(document.getElementById("class-faces").textContent);
const place = document.querySelector("[data-class-faces]");
const { subject, section } = place.closest("form").elements;

function describe(registered, students) {
  if (!students) return `There are no active students in section ${section.value} for this subject.`;
  const text = `${registered} of ${students} student${students === 1 ? "" : "s"} ${registered === 1 || students === 1 ? "has" : "have"} a registered face.`;
  return registered ? text : `${text} Nobody can be recognised, so register faces first or mark the class by hand.`;
}

function update() {
  place.replaceChildren();
  if (!subject.value || !section.value) return;
  const [registered, students] = classes[subject.value]?.[section.value] ?? [0, 0];
  const notice = document.createElement("div");
  notice.className = registered ? "notice" : "notice notice-wait";
  const icon = document.createElement("i");
  icon.className = registered ? "bi bi-info-circle" : "bi bi-exclamation-circle";
  icon.setAttribute("aria-hidden", "true");
  const text = document.createElement("p");
  text.textContent = describe(registered, students);
  notice.append(icon, text);
  place.append(notice);
}

subject.addEventListener("change", update);
section.addEventListener("change", update);
update(); // the browser may bring back an earlier choice
