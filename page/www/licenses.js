"use strict";
const $ = id => document.getElementById(id);

function list(id, { source, programs }) {
	$(`${id}-source`).href = source;
	for (const program of programs) {
		const row = document.createElement("li");
		const name = Object.assign(document.createElement("a"), { href: `licenses/${encodeURIComponent(program.file)}`, textContent: `${program.name} ${program.version}`.trim() });
		const cell = document.createElement("span");
		cell.append(name);
		row.append(cell, Object.assign(document.createElement("span"), { textContent: program.license }));
		$(id).append(row);
	}
}

fetch("api/licenses").then(answer => answer.json()).then(({ page, system }) => {
	list("page", page);
	$("system-part").hidden = !system.programs.length; // only on a console
	list("system", system);
	// The commit this console was built from, if that's known
	const known = /^[0-9a-f]{40}$/.test(system.commit) ? `/tree/${system.commit}` : "";
	$("system-code").href = `https://github.com/mpeyfuss/art-console-os${known}`;
}).catch(() => $("status").textContent = "Could not load the licenses. Check the cable, then reload the page.");
