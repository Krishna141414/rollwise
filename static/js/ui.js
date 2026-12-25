// Behaviour shared by every page. Bootstrap's own script handles menus, modals and the sidebar.

export function setBusy(button, busy) {
  if (!busy) {
    button.removeAttribute("aria-disabled");
    button.querySelector(".spinner-border")?.remove();
    return;
  }
  // aria-disabled instead of disabled, because disabling the focused button loses the focus.
  button.setAttribute("aria-disabled", "true");
  const spinner = document.createElement("span");
  spinner.className = "spinner-border";
  spinner.setAttribute("aria-hidden", "true");
  button.prepend(spinner);
}

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.method !== "post" || event.defaultPrevented) return;
  if (form.dataset.sending) {
    event.preventDefault();
    return;
  }
  form.dataset.sending = "true";
  if (event.submitter) setBusy(event.submitter, true);
});

// The Back button can bring back a page that is still marked as sending.
addEventListener("pageshow", (event) => {
  if (!event.persisted) return;
  for (const form of document.querySelectorAll("form[data-sending]")) {
    delete form.dataset.sending;
    form.querySelectorAll('[aria-disabled="true"]').forEach((button) => setBusy(button, false));
  }
});

// On phones the tabs scroll sideways, and the open one has to be in view. This moves the row and never the page.
for (const tabs of document.querySelectorAll(".tabs")) {
  const open = tabs.querySelector("[aria-current]");
  if (open) tabs.scrollLeft += open.getBoundingClientRect().left - tabs.getBoundingClientRect().left - (tabs.clientWidth - open.offsetWidth) / 2;
}

for (const toast of document.querySelectorAll(".toast-stack .toast")) {
  bootstrap.Toast.getOrCreateInstance(toast).show();
}

for (const button of document.querySelectorAll("[data-show-password]")) {
  const input = button.parentElement.querySelector("input");
  button.hidden = false;
  button.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", show);
    button.firstElementChild.className = show ? "bi bi-eye-slash" : "bi bi-eye";
  });
}

for (const button of document.querySelectorAll(".filter-toggle")) {
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") === "false";
    button.setAttribute("aria-expanded", String(open));
  });
}

for (const box of document.querySelectorAll(".upload-box")) {
  const input = box.querySelector("input");
  const name = box.querySelector(".upload-name");
  const setOver = (over) => () => box.classList.toggle("is-over", over);
  input.addEventListener("dragenter", setOver(true));
  input.addEventListener("dragleave", setOver(false));
  input.addEventListener("drop", setOver(false));
  input.addEventListener("change", () => {
    name.textContent = input.files[0]?.name ?? "";
  });
}

for (const button of document.querySelectorAll("[data-copy]")) {
  if (!navigator.clipboard) continue; // without it the text can still be selected by hand
  const label = button.querySelector("span");
  const text = label.textContent;
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(document.getElementById(button.dataset.copy).textContent);
      label.textContent = "Copied";
    } catch {
      label.textContent = "Not copied. Select the password instead";
    }
    setTimeout(() => (label.textContent = text), 3000);
  });
}

// A file that can't be made again, so leaving before downloading it asks first.
for (const link of document.querySelectorAll("[data-must-download]")) {
  const askFirst = (event) => event.preventDefault();
  addEventListener("beforeunload", askFirst);
  link.addEventListener("click", () => removeEventListener("beforeunload", askFirst));
}

function addRowDetails(table) {
  const headers = [...table.tHead.rows[0].cells];
  const toggleHeader = document.createElement("th");
  toggleHeader.scope = "col";
  toggleHeader.className = "row-toggle";
  toggleHeader.innerHTML = '<span class="visually-hidden">Details</span>';
  table.tHead.rows[0].append(toggleHeader);

  for (const row of [...table.tBodies[0].rows]) {
    const details = document.createElement("tr");
    details.className = "row-details";
    details.hidden = true;
    const list = document.createElement("dl");
    [...row.cells].forEach((cell, index) => {
      if (!cell.classList.contains("col-more")) return;
      const term = document.createElement("dt");
      term.textContent = headers[index].textContent;
      const value = document.createElement("dd");
      value.append(...[...cell.childNodes].map((node) => node.cloneNode(true)));
      list.append(term, value);
    });
    const wide = document.createElement("td");
    wide.colSpan = headers.length + 1;
    wide.append(list);
    details.append(wide);

    const toggleCell = document.createElement("td");
    toggleCell.className = "row-toggle";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-quiet btn-icon";
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-label", `Details for ${row.cells[0].textContent.trim()}`);
    button.innerHTML = '<i class="bi bi-chevron-down" aria-hidden="true"></i>';
    button.addEventListener("click", () => {
      details.hidden = !details.hidden;
      button.setAttribute("aria-expanded", String(!details.hidden));
    });
    toggleCell.append(button);
    row.append(toggleCell);
    row.after(details);
  }
  table.classList.add("has-details");
}

/** Only these may break in the middle. As a rule for every word, a narrow column would also split amounts and dates. */
function markLongWords(area) {
  const texts = document.createTreeWalker(area, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    if (/\S{20}/.test(texts.currentNode.data)) texts.currentNode.parentElement.classList.add("long-word");
  }
}

markLongWords(document.getElementById("main"));

for (const table of document.querySelectorAll(".table-frame table")) {
  if (table.querySelector("thead .col-more")) addRowDetails(table);
}

document.querySelector('form[method="post"] [aria-invalid="true"]')?.focus();
