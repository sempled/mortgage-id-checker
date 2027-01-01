const $ = (id) => document.getElementById(id);
const form = $("form");
const DECISIONS = { accepted: "ID accepted", needs_review: "Needs a person to check", rejected: "ID rejected" };
const STATUSES = { pass: "Pass", review: "Check", fail: "Fail" };
let chosenFile = null;
let previewUrl = null;

function setFile(file) {
  chosenFile = file;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = file ? URL.createObjectURL(file) : null;
  $("preview").hidden = !file;
  if (file) $("preview").src = previewUrl;
  $("preview").alt = file ? `Chosen ID: ${file.name}` : "";
  $("drop-text").textContent = file ? file.name : "Choose an image or drop it here";
  clearResult();
}

function clearResult() {
  $("result").hidden = true;
  $("error").textContent = "";
  form.querySelectorAll("[aria-invalid]").forEach((input) => input.removeAttribute("aria-invalid"));
}

function showFieldErrors(problems) {
  const lines = problems.map(({ field, message }) => {
    const input = form.elements[field];
    if (!input) return message.replace("Value error, ", "");
    input.setAttribute("aria-invalid", "true");
    const label = input.closest("label").firstChild.textContent.trim();
    return field === "postcode" ? "Postcode: enter a full UK postcode." : `${label}: check this value.`;
  });
  $("error").textContent = lines.join("\n");
  form.querySelector("[aria-invalid]")?.focus();
}

function cell(tag, text, label) {
  const element = document.createElement(tag);
  element.textContent = text ?? "";
  if (label) element.dataset.label = label;
  return element;
}

function showReport(report) {
  $("verdict").className = `verdict ${report.decision}`;
  $("decision").textContent = DECISIONS[report.decision];
  $("summary").textContent = report.summary;
  $("checks").replaceChildren(...report.checks.map((check) => {
    const row = document.createElement("tr");
    const heading = cell("th", check.name);
    heading.scope = "row";
    const result = document.createElement("td");
    const status = cell("span", STATUSES[check.status]);
    status.className = `status ${check.status}`;
    result.append(status, cell("small", check.detail));
    row.append(heading, result, cell("td", check.application_value, "Application"), cell("td", check.document_value, "ID"));
    return row;
  }));
  const number = report.document_number_masked ? `Document number ${report.document_number_masked}. ` : "";
  $("meta").textContent = `${number}Read by: ${report.read_by}.`;
  $("result").hidden = false;
  $("result").focus({ preventScroll: true });
  $("result").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearResult();
  if (!chosenFile) {
    $("error").textContent = "Choose an image of the ID first.";
    return;
  }
  const fields = Object.fromEntries([...new FormData(form)].filter(([name]) => name));
  for (const name of ["property_value", "loan_amount"]) fields[name] = fields[name].replace(/[£,\s]/g, "");
  const body = new FormData();
  body.append("application", JSON.stringify(fields));
  body.append("document", chosenFile);

  $("submit").disabled = true;
  $("submit").textContent = "Reading the ID…";
  try {
    const response = await fetch("/api/check", { method: "POST", body });
    const data = await response.json();
    if (response.ok) showReport(data);
    else if (Array.isArray(data.detail)) showFieldErrors(data.detail);
    else $("error").textContent = data.detail;
  } catch {
    $("error").textContent = "The check could not be completed. Please try again.";
  } finally {
    $("submit").disabled = false;
    $("submit").textContent = "Check ID";
  }
});

form.addEventListener("input", (event) => {
  if (event.target.id !== "file") clearResult();
});
$("file").addEventListener("change", (event) => {
  if (event.target.files[0]) setFile(event.target.files[0]);
});
for (const type of ["dragover", "dragleave", "drop"]) {
  $("drop").addEventListener(type, (event) => {
    event.preventDefault();
    $("drop").classList.toggle("over", type === "dragover");
    if (type === "drop" && event.dataTransfer.files[0]) setFile(event.dataTransfer.files[0]);
  });
}

async function chooseScenario(scenario, button) {
  const response = await fetch(`/samples/${scenario.image}`);
  const blob = await response.blob();
  for (const [name, value] of Object.entries(scenario.application)) form.elements[name].value = value;
  setFile(new File([blob], scenario.image, { type: blob.type }));
  $("scenarios").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
}

async function start() {
  const config = await (await fetch("/api/config")).json();
  if (!config.live) {
    $("mode").textContent = "Sample mode: live AI is off, so the sample IDs use readings prepared in advance and no AI is called. The checks on those readings are real.";
    $("mode").hidden = false;
  }
  $("scenarios").replaceChildren(...config.scenarios.map((scenario) => {
    const button = cell("button", scenario.title);
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => chooseScenario(scenario, button));
    return button;
  }));
}
start();
