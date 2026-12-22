// One form for the whole class list. The button that opened it says which student it is about.
const modal = document.getElementById("change-mark");

modal.addEventListener("show.bs.modal", ({ relatedTarget: button }) => {
  const form = modal.querySelector("form");
  form.reset();
  form.elements.student.value = button.dataset.student;
  form.elements.status.value = button.dataset.status === "Present" ? "Absent" : "Present";
  modal.querySelector("[data-change-name]").textContent = button.dataset.name;
});
