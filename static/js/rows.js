// Rows of a Django formset that can be added and removed. Used for instalments and for paper sections.

/** `noun` names a row for screen readers. `changed` runs after a row was added or removed. */
export function formRows({ form, noun, changed }) {
  const rows = form.querySelector("[data-rows]");
  const addButton = form.querySelector("[data-add-row]");
  const count = form.elements["form-TOTAL_FORMS"];
  const most = Number(form.elements["form-MAX_NUM_FORMS"].value);

  // The server numbers the rows, so they are numbered again after one is removed.
  const renumber = () => {
    [...rows.children].forEach((row, index) => {
      for (const element of row.querySelectorAll("[name], [id], [for], [aria-describedby]")) {
        for (const name of ["name", "id", "for", "aria-describedby"]) {
          const value = element.getAttribute(name);
          if (value) element.setAttribute(name, value.replace(/form-(\d+|__prefix__)-/g, `form-${index}-`));
        }
      }
      row.setAttribute("aria-label", `${noun} ${index + 1}`);
      const remove = row.querySelector("[data-remove-row]");
      remove.hidden = rows.children.length < 2;
      remove.setAttribute("aria-label", `Remove ${noun.toLowerCase()} ${index + 1}`);
    });
    count.value = rows.children.length;
    addButton.disabled = rows.children.length >= most;
  };

  addButton.addEventListener("click", () => {
    rows.append(form.querySelector("[data-empty-row]").content.cloneNode(true));
    renumber();
    changed();
    rows.lastElementChild.querySelector("input").focus();
  });
  rows.addEventListener("click", ({ target }) => {
    const button = target.closest("[data-remove-row]");
    if (!button) return;
    const row = button.closest("[role=group]");
    const next = row.nextElementSibling ?? row.previousElementSibling;
    row.remove();
    renumber();
    changed();
    next.querySelector("input").focus(); // or the keyboard would start again at the top of the page
  });

  // Without scripts there are empty rows to fill in. With them, the add button does that.
  while (rows.children.length > 2 && ![...rows.lastElementChild.querySelectorAll("input")].some((input) => input.value)) {
    rows.lastElementChild.remove();
  }
  renumber();
  return rows;
}
