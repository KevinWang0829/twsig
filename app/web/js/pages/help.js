// The Help page (說明), drawn from model/help.js's view model: one topic after another, its title and its lines as plain
// paragraphs; the rules' levels as label and value figures. Nothing boxed, nothing folded, no controls. DOM only:
// every word comes from the model.
import { h } from "../ui/dom.js";
import { figures } from "../ui/facts.js";

function section(s) {
  return [
    h("h2", null, s.title),
    s.lines.map((line) => h("p", { class: "note" }, line)),
    s.rows.length ? figures(s.rows) : null,
  ];
}

export function render(root, vm) {
  root.append(h("div", { class: "help" }, vm.sections.map(section)));
}
