// Turns SVG and HTML works into a picture or a video, because the console can only show those. An SVG
// that doesn't move is drawn straight away. For the rest, the owner watches the work run and chooses.
//
// An HTML work is sent to the console, which serves it from another port. To a browser that's another
// website, so the work's own code can't reach this page or change anything on the console.
"use strict";

const WEB = /\.(svg|html?)$/i;
const FPS = 30;
const MOVES = /<(animate|animateTransform|animateMotion|set)\b|@keyframes|\banimation(-name)?\s*:/i;
const NOTHING = "Nothing here can be captured. If the work is made of text, take a screenshot or a screen recording and add that.";

/** An SVG as a picture that knows its size, which some browsers need to draw it. */
async function readSvg(file) {
	const text = await file.text();
	const root = new DOMParser().parseFromString(text, "image/svg+xml").documentElement;
	if (root.localName !== "svg") throw new Error("Unsupported or damaged SVG.");
	const own = ["width", "height"].map(side => /^\s*[\d.]+(px)?\s*$/.test(root.getAttribute(side) ?? "") ? parseFloat(root.getAttribute(side)) : 0);
	const box = (root.getAttribute("viewBox") ?? "").trim().split(/[\s,]+/).map(Number);
	const [width, height] = box.length === 4 && box[2] > 0 && box[3] > 0 ? box.slice(2) : own;
	if (!(width > 0 && height > 0)) throw new Error("This SVG does not say how big it is.");
	if (!root.hasAttribute("viewBox")) root.setAttribute("viewBox", `0 0 ${width} ${height}`);
	const scale = Math.min(STILL_BOX[0] / width, STILL_BOX[1] / height);
	const size = [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
	root.setAttribute("width", size[0]);
	root.setAttribute("height", size[1]);
	const image = new Image(...size);
	image.src = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(root)], { type: "image/svg+xml" }));
	await image.decode().catch(() => { throw new Error("Unsupported or damaged SVG."); });
	return { image, size, moves: MOVES.test(text) };
}

async function drawSvg({ image, size }) {
	const canvas = Object.assign(document.createElement("canvas"), { width: size[0], height: size[1] });
	const context = canvas.getContext("2d");
	context.drawImage(image, 0, 0, ...size);
	// Safari can miss pictures inside an SVG the first time.
	await new Promise(done => setTimeout(done, 200));
	context.clearRect(0, 0, ...size);
	context.drawImage(image, 0, 0, ...size);
	return toBlob(canvas, "image/png");
}

/** An SVG keeps its own time, so its frames are taken as it plays. */
function svgStage({ image, size }) {
	const scale = Math.min(SCREEN[0] / size[0], SCREEN[1] / size[1]);
	const canvas = Object.assign(document.createElement("canvas"), { width: SCREEN[0], height: SCREEN[1] });
	const context = canvas.getContext("2d", { alpha: false });
	image.className = "stage";
	return {
		element: image,
		still: async () => new File([await drawSvg({ image, size })], "still.png"),
		async animation(count, job, onFrame) {
			const frames = [], [w, h] = size.map(n => n * scale), start = performance.now();
			while (frames.length < count) {
				await new Promise(requestAnimationFrame);
				job.check();
				const due = Math.min(count, Math.floor((performance.now() - start) / 1000 * FPS) + 1);
				if (due <= frames.length) continue;
				context.fillRect(0, 0, ...SCREEN);
				context.drawImage(image, (SCREEN[0] - w) / 2, (SCREEN[1] - h) / 2, w, h);
				const frame = await toBlob(canvas, "image/jpeg", 0.95);
				while (frames.length < due) frames.push(frame); // if this computer can't keep up, one stands for several
				onFrame(frames.length);
			}
			return makeClip(frames);
		},
		close: () => URL.revokeObjectURL(image.src),
	};
}

/** Frames as a video the usual converter takes. They're only packed together here, not encoded. */
async function makeClip(frames) {
	const ffmpeg = await getEngine();
	try {
		await ffmpeg.createDir("/frames");
		await ffmpeg.mount("WORKERFS", { blobs: frames.map((data, i) => ({ name: `${String(i).padStart(5, "0")}.jpg`, data })) }, "/frames");
		if (await ffmpeg.exec(["-y", "-framerate", String(FPS), "-i", "/frames/%05d.jpg", "-c", "copy", "clip.mkv"])) throw new Error("Could not convert this work.");
		return new File([await ffmpeg.readFile("clip.mkv")], "clip.mkv");
	} finally {
		await ffmpeg.deleteFile("clip.mkv").catch(() => {});
		await ffmpeg.unmount("/frames").catch(() => {});
		await ffmpeg.deleteDir("/frames").catch(() => {});
	}
}

/** Sends the work's files, and runs it in a frame. */
async function htmlStage(files, job) {
	const token = newToken();
	const frame = Object.assign(document.createElement("iframe"), { className: "stage", title: "Preview" });
	frame.setAttribute("sandbox", "allow-scripts allow-same-origin"); // its own site's, not this page's
	const start = files.find(({ path }) => /^index\.html?$/i.test(path)) ?? files[0];
	const total = files.reduce((sum, { file }) => sum + file.size, 0);
	let sent = 0, listen = () => {}, info = null;
	const close = () => {
		removeEventListener("message", hear);
		frame.remove();
		return post("api/work/done", { token }).catch(() => {});
	};
	const hear = event => {
		if (event.source !== frame.contentWindow || !event.data?.artConsole) return;
		if (event.data.ready) {
			info = event.data;
			// A work made for one fixed size, bigger than the screen, is shown whole.
			const over = Math.max(info.width / SCREEN[0], info.height / SCREEN[1]);
			if (over > 1.05 && over < 4 && !frame.style.width) size(info.width, info.height);
			$("convert-text").hidden = !info.text;
		}
		listen(event.data);
	};
	const size = (width, height) => {
		frame.style.width = `${width}px`;
		frame.style.height = `${height}px`;
		frame.style.transform = `translate(-50%, -50%) scale(${Math.min(SCREEN[0] / width, SCREEN[1] / height)})`;
	};
	const tell = message => frame.contentWindow.postMessage({ artConsole: true, ...message }, now.works_at);
	const listenUntil = (job, onData, begin) => new Promise((done, fail) => {
		const watch = setInterval(() => { try { job.check(); } catch (error) { tell({ stop: true }); end(fail)(error); } }, 200);
		const end = finish => value => { clearInterval(watch); listen = () => {}; finish(value); };
		listen = data => data.problem ? end(fail)(new Error(data.problem)) : onData(data, end(done), end(fail));
		begin();
	});
	addEventListener("message", hear);
	try {
		for (const { path, file } of files) {
			await send(`api/work/${token}/${path.split("/").map(encodeURIComponent).join("/")}`, file, loaded => job.progress((sent + loaded) / total));
			job.check();
			sent += file.size;
		}
	} catch (error) {
		await close();
		throw error;
	}
	return {
		element: frame,
		takesQuery: true,
		run(query) {
			info = null;
			$("convert-text").hidden = true;
			frame.removeAttribute("style");
			frame.src = `${now.works_at}/${token}/${start.path.split("/").map(encodeURIComponent).join("/")}${query ? `?${query}` : ""}`;
		},
		async check() {
			if (!info) throw new Error("The work is still loading.");
			const { parts } = await listenUntil({ check() {} }, (data, done) => { if ("parts" in data) done(data); },
				() => tell({ take: "count" }));
			if (!parts) throw new Error(NOTHING);
		},
		still: () => listenUntil(job, (data, done) => { if (data.still) done(new File([data.still], "still.jpg")); },
			() => tell({ take: "still", width: STILL_BOX[0], height: STILL_BOX[1] })),
		async animation(count, job, onFrame) {
			const frames = [];
			const gif = await listenUntil(job, (data, done) => {
				if (data.gif) done(data.gif);
				if (data.finished) done(null);
				if (data.frame) { frames[data.index] = data.frame; onFrame(frames.length); }
			}, () => tell({ take: "animation", width: SCREEN[0], height: SCREEN[1], count }));
			return gif ? new File([gif], "work.gif") : makeClip(frames);
		},
		close,
	};
}

/** Ask what to make of a work, while it plays. Returns a file for the usual converters. */
async function convertWeb(name, files, job) {
	let stage;
	if (/\.svg$/i.test(files[0].path)) {
		const svg = await readSvg(files[0].file);
		if (!svg.moves) return new File([await drawSvg(svg)], "still.png");
		stage = svgStage(svg);
	} else {
		job.say("Loading");
		stage = await htmlStage(files, job);
	}
	const dialog = $("convert"), form = dialog.querySelector("form");
	const busy = on => { for (const input of form.elements) if (input.id !== "convert-cancel") input.disabled = on; };
	$("convert-title").textContent = name;
	$("convert-says").textContent = "";
	$("convert-text").hidden = true;
	$("convert-query").hidden = !stage.takesQuery;
	form.reset();
	busy(false);
	$("convert-stage").replaceChildren(stage.element);
	stage.run?.("");
	const query = () => stage.run?.(form.query.value.trim().replace(/^\?/, ""));
	$("convert-reload").onclick = query;
	$("convert-cancel").onclick = () => dialog.close();
	job.say("Choose how to convert it");
	dialog.showModal();
	try {
		return await new Promise((done, fail) => {
			dialog.onclose = () => { job.stop(); fail(new Error("Canceled.")); };
			form.onsubmit = async event => {
				event.preventDefault();
				if (document.activeElement === form.query) return query();
				busy(true);
				try {
					await stage.check?.();
					const count = Number(form.seconds.value) * FPS;
					$("convert-says").textContent = "Capturing";
					done(form.kind.value === "still" ? await stage.still()
						: await stage.animation(count, job, taken => $("convert-says").textContent = `Capturing: ${Math.round(taken / count * 100)}%`));
				} catch (error) {
					$("convert-says").textContent = plain(error);
					busy(false);
				}
			};
		});
	} finally {
		dialog.onclose = null;
		if (dialog.open) dialog.close();
		$("convert-stage").replaceChildren();
		await stage.close();
	}
}

/** What was dropped: files, and folders with everything in them. */
async function dropped(transfer) {
	const entries = [...transfer.items].map(item => item.webkitGetAsEntry?.()).filter(Boolean);
	if (!entries.some(entry => entry.isDirectory)) return { files: [...transfer.files], folders: [] };
	const open = entry => new Promise((done, fail) => entry.file(done, fail));
	const inside = async (folder, path = "") => {
		const reader = folder.createReader(), found = [];
		// It hands over a hundred at a time.
		for (let some; (some = await new Promise((done, fail) => reader.readEntries(done, fail))).length;)
			for (const entry of some) {
				if (entry.name.startsWith(".") || entry.name === "node_modules") continue;
				if (entry.isDirectory) found.push(...await inside(entry, `${path}${entry.name}/`));
				else found.push({ path: path + entry.name, file: await open(entry) });
			}
		return found;
	};
	const files = [], folders = [];
	for (const entry of entries)
		if (entry.isDirectory) folders.push({ name: entry.name, files: await inside(entry) });
		else files.push(await open(entry));
	return { files, folders };
}
