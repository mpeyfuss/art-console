// The page an owner opens to choose their art. Everything is converted here, on their computer,
// because the console is far slower. The rules match tools/build_collection.py, so change both.
"use strict";

const SCREEN = [720, 480];
const STILL_BOX = [SCREEN[0] * 2, SCREEN[1] * 2]; // sharp when zoomed in
const PIXEL_ART_MAX = 256; // this small, it's scaled with hard edges
const MIN_SECONDS = 120; // short videos repeat up to this, so the console seldom starts one over
const MAX_SECONDS = 600;
const MOTION = /\.(gif|mp4|mov|webm|m4v|mkv)$/i;
const STILLS = /\.(png|jpe?g|webp|bmp|avif)$/i;

const $ = id => document.getElementById(id);
const plain = error => error?.message || "Something went wrong.";

// ------------------------------------------------------------------ the console

async function call(path, options = {}) {
	let answer;
	try {
		answer = await fetch(path, { ...options, headers: { "X-Art-Console": "1", ...options.headers } });
	} catch {
		throw new Error("Could not connect to the console. Check that it is awake and plugged in.");
	}
	const data = await answer.json().catch(() => ({}));
	if (!answer.ok) throw new Error(data.problem || "The request failed.");
	return data;
}
const post = (path, data) => call(path, { method: "POST", body: JSON.stringify(data) });

// Changes go one at a time, so an older answer never replaces a newer one on the page.
let last = Promise.resolve();
function change(path, data) {
	const next = last.then(() => post(path, data)).then(show);
	last = next.catch(() => {});
	return next.catch(async error => {
		say(plain(error), true);
		await load();
	});
}

let problem = "", now = null;
function say(text, bad = false) {
	problem = bad ? text : "";
	$("status").textContent = text;
}

const size = bytes => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;

function show(state) {
	now = state;
	const count = state.works.length;
	const facts = [`${count} ${count === 1 ? "work" : "works"}`, `${size(state.free)} free`];
	if (state.battery !== null) facts.push(`battery ${state.battery}%`);
	say(facts.join(" / "));
	$("version").textContent = `Version ${state.software || "unknown"}`;
	$("check").hidden = !state.updates_from;
	if (state.update_failed && $("update").hidden)
		sayUpdate(`Version ${state.update_failed} was not installed. The console kept the version it had.`);
	$("empty").hidden = count > 0;

	// Keep the rows there already are, so typing in one isn't interrupted.
	const rows = new Map([...$("works").children].map(row => [row.dataset.id, row]));
	state.works.forEach((work, i) => {
		const row = rows.get(work.id) ?? newRow(work.id);
		rows.delete(work.id);
		const image = row.querySelector("img");
		if (work.image && image.getAttribute("src") !== encodeURI(work.image)) image.src = encodeURI(work.image);
		for (const input of row.querySelectorAll("input"))
			if (input !== document.activeElement) input.value = work[input.name];
		row.querySelector(".up").disabled = i === 0;
		row.querySelector(".down").disabled = i === count - 1;
		if ($("works").children[i] !== row) $("works").insertBefore(row, $("works").children[i] ?? null);
	});
	for (const row of rows.values()) row.remove();
}

function newRow(id) {
	const row = $("work").content.firstElementChild.cloneNode(true);
	const form = row.querySelector("form");
	row.dataset.id = id;
	form.addEventListener("submit", event => {
		event.preventDefault();
		document.activeElement.blur();
	});
	form.addEventListener("change", () => {
		if (!form.reportValidity()) return;
		if (form.artist.value) remember(form.artist.value);
		change("api/edit", { id, title: form.title.value, artist: form.artist.value, year: form.year.value });
	});
	const move = by => {
		const ids = now.works.map(work => work.id), at = ids.indexOf(id);
		if (at < 0 || !ids[at + by]) return;
		[ids[at], ids[at + by]] = [ids[at + by], ids[at]];
		change("api/order", { ids });
	};
	row.querySelector(".up").addEventListener("click", () => move(-1));
	row.querySelector(".down").addEventListener("click", () => move(1));
	row.querySelector(".remove").addEventListener("click", async () => {
		const title = now.works.find(work => work.id === id)?.title;
		if (await ask(`Remove ${title}?`, "This deletes it from the console. The original file on your computer is not affected.", "Remove")) change("api/remove", { id });
	});
	return row;
}

function ask(title, text, yes) {
	$("ask-title").textContent = title;
	$("ask-text").textContent = text;
	$("ask-yes").textContent = yes;
	$("ask").returnValue = "no";
	$("ask").showModal();
	return new Promise(done => $("ask").addEventListener("close", () => done($("ask").returnValue === "yes"), { once: true }));
}

const RESETS = {
	scores: ["Clear scores?", "This deletes all high scores in name that xcopy, Swing and Paper Cut.", "Clear scores"],
	art: ["Remove all art?", "This deletes all art from the console. The original files on your computer are not affected.", "Remove all art"],
	everything: ["Reset everything?", "This deletes all art, scores, your Meet profile and friends, and saved Wi-Fi networks. It cannot be undone.", "Reset everything"],
};
for (const button of document.querySelectorAll("[data-reset]"))
	button.addEventListener("click", async () => {
		if (await ask(...RESETS[button.dataset.reset])) change("api/reset", { what: button.dataset.reset });
	});

async function load() {
	try {
		const state = await call("api/state");
		const kept = problem;
		show(state);
		if (kept && !kept.startsWith("Could not connect")) say(kept, true);
	} catch (error) {
		say(plain(error), true);
	}
}

// ------------------------------------------------------------------ pictures

const toBlob = (canvas, type, quality) => new Promise((done, fail) =>
	canvas.toBlob(blob => blob ? done(blob) : fail(new Error("Could not convert this image.")), type, quality));

function hasTransparency(context, width, height) {
	const data = context.getImageData(0, 0, width, height).data;
	for (let i = 3; i < data.length; i += 4) if (data[i] < 255) return true;
	return false;
}

async function convertStill(file) {
	let picture;
	try {
		picture = await createImageBitmap(file); // turned the right way up, from its EXIF data
	} catch {
		throw new Error("Unsupported or damaged image.");
	}
	let { width, height } = picture;
	const small = Math.max(width, height) <= PIXEL_ART_MAX;
	const fit = Math.min(STILL_BOX[0] / width, STILL_BOX[1] / height);
	const scale = small ? Math.max(1, Math.floor(fit)) : Math.min(1, fit);
	const target = [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];

	// Halving on the way down keeps fine detail that one big step would skip over.
	let source = picture;
	const draw = (w, h, smooth) => {
		const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
		const context = canvas.getContext("2d", { willReadFrequently: true });
		context.imageSmoothingEnabled = smooth;
		context.imageSmoothingQuality = "high";
		context.drawImage(source, 0, 0, w, h);
		source = canvas;
		return context;
	};
	while (width / 2 > target[0] && height / 2 > target[1]) draw(width = Math.round(width / 2), height = Math.round(height / 2), true);
	const context = draw(...target, !small);
	picture.close();
	const png = small || /\.png$/i.test(file.name) || hasTransparency(context, ...target);
	return png ? { "work.png": await toBlob(source, "image/png") } : { "work.jpg": await toBlob(source, "image/jpeg", 0.92) };
}

// ------------------------------------------------------------------ videos

let engine = null;
async function getEngine() {
	if (engine) return engine;
	const ffmpeg = new FFmpegWASM.FFmpeg();
	const base = new URL("ffmpeg/", location.href).href;
	await ffmpeg.load({ coreURL: `${base}ffmpeg-core.js`, wasmURL: `${base}ffmpeg-core.wasm` });
	return engine = ffmpeg;
}
function stopEngine() {
	engine?.terminate();
	engine = null;
}

async function convertMotion(file, job) {
	job.say("Loading converter");
	const ffmpeg = await getEngine();
	job.check();
	let log = [], length = 0;
	const onLog = ({ message }) => { log.push(message); if (log.length > 400) log.shift(); };
	const onProgress = ({ time }) => { if (length) job.progress(Math.min(1, time / 1e6 / length) * 0.8); };
	const run = async (...args) => {
		log = [];
		const code = await ffmpeg.exec(["-hide_banner", "-y", ...args]);
		job.check();
		if (code) {
			console.error(log.join("\n"));
			throw new Error("Could not convert this video.");
		}
	};
	ffmpeg.on("log", onLog);
	ffmpeg.on("progress", onProgress);
	const made = ["once.mp4", "work.mp4", "poster.jpg"];
	const input = `/in/input${file.name.match(/\.\w+$/)[0].toLowerCase()}`;
	try {
		// Read from the computer as it goes, not all into memory.
		await ffmpeg.createDir("/in");
		await ffmpeg.mount("WORKERFS", { blobs: [{ name: input.slice(4), data: file }] }, "/in");
		await ffmpeg.exec(["-hide_banner", "-i", input]); // fails, because nothing is asked for, after describing it
		job.check();
		const about = log.join("\n");
		const stream = about.match(/Stream #0.*Video:.*?(\d{2,5})x(\d{2,5})/);
		if (!stream) throw new Error("Unsupported or damaged video.");
		const time = about.match(/Duration: (\d+):(\d+):([\d.]+)/);
		let seconds = time ? time[1] * 3600 + time[2] * 60 + +time[3] : 0;
		if (seconds > MAX_SECONDS) throw new Error("Videos can be up to 10 minutes long.");
		const sound = /Stream #0.*Audio:/.test(about);
		const flags = Math.max(stream[1], stream[2]) <= PIXEL_ART_MAX ? "neighbor" : "lanczos";
		// A loop of only a few frames can't keep its timing at 30 fps, so encode a couple of seconds.
		const lead = seconds > 0 && seconds < 1 ? Math.ceil(2 / seconds) : 1;
		length = seconds *= lead;
		job.say("Converting");
		await run("-stream_loop", String(lead - 1), "-i", input, "-map", "0:v:0", "-map", "0:a:0?",
			"-vf", `scale=${SCREEN[0]}:${SCREEN[1]}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=${flags},fps=30,format=yuv420p`,
			"-t", String(MAX_SECONDS),
			"-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "main", "-maxrate", "8M", "-bufsize", "8M",
			...(sound ? ["-c:a", "aac", "-b:a", "128k", "-ac", "2"] : ["-an"]), "-movflags", "+faststart", "once.mp4");
		length = 0;
		const repeats = seconds > 0 && seconds < MIN_SECONDS ? Math.ceil(MIN_SECONDS / seconds) - 1 : 0;
		if (repeats) await run("-stream_loop", String(repeats), "-i", "once.mp4", "-c", "copy", "-movflags", "+faststart", "work.mp4");
		else await ffmpeg.rename("once.mp4", "work.mp4");
		await run("-i", "work.mp4", "-frames:v", "1", "-q:v", "2", "poster.jpg");
		const files = {};
		for (const name of ["work.mp4", "poster.jpg"]) files[name] = new Blob([await ffmpeg.readFile(name)]);
		return files;
	} finally {
		ffmpeg.off("log", onLog);
		ffmpeg.off("progress", onProgress);
		if (engine) {
			for (const name of made) await ffmpeg.deleteFile(name).catch(() => {});
			await ffmpeg.unmount("/in").catch(() => {});
			await ffmpeg.deleteDir("/in").catch(() => {});
		}
	}
}

// ------------------------------------------------------------------ adding

const remember = artist => { try { localStorage.artist = artist; } catch {} };
const remembered = () => { try { return localStorage.artist || ""; } catch { return ""; } };

const send = (path, blob, onProgress) => new Promise((done, fail) => {
	const request = new XMLHttpRequest(); // fetch can't say how much was sent
	request.open("PUT", path);
	request.setRequestHeader("X-Art-Console", "1");
	request.upload.addEventListener("progress", event => onProgress(event.loaded));
	request.addEventListener("load", () => {
		if (request.status === 200) return done();
		let said;
		try { said = JSON.parse(request.responseText).problem; } catch {}
		fail(new Error(said || "Upload failed."));
	});
	request.addEventListener("error", () => fail(new Error("Connection lost. Check the cable and try again.")));
	request.send(blob);
});

const newToken = () => [...crypto.getRandomValues(new Uint8Array(8))].map(n => n.toString(16).padStart(2, "0")).join("");

let adding = Promise.resolve(), waiting = 0;
/** Convert and add one file, or a web work made of several. */
function add(file, web = null) {
	const row = document.createElement("li");
	const name = Object.assign(document.createElement("span"), { className: "name", textContent: file.name });
	const says = Object.assign(document.createElement("span"), { className: "says", textContent: "Waiting" });
	const stop = Object.assign(document.createElement("button"), { textContent: "Cancel" });
	row.append(name, says, stop);
	$("queue").append(row);
	let stopped = false, running = false;
	const job = {
		say: text => says.textContent = text,
		progress: part => row.style.setProperty("--done", part),
		check: () => { if (stopped) throw new Error("Canceled."); },
		stop: () => stopped = true,
	};
	stop.addEventListener("click", () => {
		if (stop.textContent === "Dismiss") return row.remove();
		stopped = true;
		if (running) stopEngine();
		else row.remove();
	});

	waiting++;
	adding = adding.then(async () => {
		if (stopped) return;
		running = true;
		try {
			const source = web ? await convertWeb(file.name, web, job) : file;
			const files = MOTION.test(source.name) ? await convertMotion(source, job) : await convertStill(source);
			job.check();
			running = false;
			stop.hidden = true;
			job.say("Uploading");
			const token = newToken();
			const total = Object.values(files).reduce((sum, blob) => sum + blob.size, 0);
			let sent = 0;
			for (const [part, blob] of Object.entries(files)) {
				await send(`api/files/${token}/${part}`, blob, loaded => job.progress(0.8 + 0.2 * (sent + loaded) / total));
				sent += blob.size;
			}
			const title = file.name.replace(/\.[a-z]\w+$/i, "").replace(/[_\s]+/g, " ").trim();
			show(await post("api/add", { token, title, artist: remembered() }));
			row.remove();
		} catch (error) {
			if (stopped) return row.remove();
			// After running out of memory the converter can't be used again.
			stopEngine();
			row.classList.add("failed");
			job.say(error instanceof Error && !/memory|RuntimeError/i.test(`${error.name} ${error.message}`) ? plain(error) : "This file is too large to convert in the browser.");
			stop.hidden = false;
			stop.textContent = "Dismiss";
		}
	}).finally(() => waiting--);
}

function addAll(files, folders = []) {
	for (const { name, files: inside } of folders) {
		if (inside.some(({ path }) => /^index\.html?$/i.test(path))) add({ name }, inside);
		else say(`${name} has no index.html, so it is not an HTML work. To add art from a folder, drop the files themselves.`, true);
	}
	for (const file of files) {
		if (/\.update$/i.test(file.name)) installUpdate(file);
		else if (MOTION.test(file.name) || STILLS.test(file.name)) add(file);
		else if (WEB.test(file.name)) add(file, [{ path: file.name, file }]);
		else say(`${file.name} is not a supported file type.`, true);
	}
}

// ------------------------------------------------------------------ updates

// The console has no internet, so this page downloads the update and passes it on. The console checks
// the signature.
const RESTART = 6 * 60 * 1000; // long enough for three tries, and the old version again
let latest = null;

function sayUpdate(text, { offer = false, done = 0 } = {}) {
	$("update-says").textContent = text;
	$("install").hidden = !offer;
	$("update").style.setProperty("--done", done);
	$("update").hidden = false;
}

const download = file => fetch(now.updates_from + file, { cache: "no-store", referrerPolicy: "no-referrer" });

/** Look for a newer version. quiet: only speak up if there is one. */
async function lookForUpdate(quiet = false) {
	if (updating || !now?.updates_from) return;
	$("check").disabled = true;
	if (!quiet) sayUpdate("Checking for updates");
	try {
		// A console with a pre-release is offered those too
		const lists = now.software.includes("-") ? ["latest.json", "test.json"] : ["latest.json"];
		const found = await Promise.all(lists.map(async list => {
			const answer = await download(list);
			if (answer.status === 404) return null; // none published yet
			if (!answer.ok) throw new Error();
			return answer.json();
		}));
		if (updating) return;
		latest = found.filter(update => update && update.build > now.build).sort((a, b) => a.build < b.build ? 1 : -1)[0] ?? null;
		if (latest && latest.version === now.update_failed) sayUpdate(`Version ${latest.version} was not installed. The console kept the version it had. You can try again.`, { offer: true });
		else if (latest) sayUpdate([`Version ${latest.version} is available (${size(latest.size)}).`, latest.notes].filter(Boolean).join(" "), { offer: true });
		else if (!quiet) sayUpdate("This is the latest version.");
	} catch {
		if (!quiet && !updating) sayUpdate("Could not check for updates. Check your internet connection.");
	} finally {
		$("check").disabled = updating;
	}
}
$("check").addEventListener("click", () => lookForUpdate());

/** The update's file, from the internet to this computer. */
async function fetchUpdate(update) {
	const offline = new Error("Could not download the update. Check your internet connection and try again.");
	const answer = await download(encodeURIComponent(update.file)).catch(() => null);
	if (!answer?.ok) throw offline;
	let got = 0;
	const count = new TransformStream({ transform(piece, out) {
		got += piece.length;
		sayUpdate(`Downloading version ${update.version}`, { done: got / update.size });
		out.enqueue(piece);
	} });
	const file = await new Response(answer.body.pipeThrough(count)).blob().catch(() => { throw offline; });
	if (file.size !== update.size) throw offline;
	return file;
}

let updating = false, leaving = false;
const KEEP = "Keep the cable connected. The console restarts when it is done. Your art, scores and friends are kept.";
/** Install a file the owner chose, or the update that was found. */
async function installUpdate(file, found = null) {
	if (updating) return;
	if (waiting) return sayUpdate("Wait until your art is added, then try again.");
	updating = true;
	waiting++; // stops the regular checks, and warns before the page is closed
	$("pick").disabled = $("check").disabled = $("install").disabled = true;
	try {
		if (found) {
			if (!await ask(`Install version ${found.version}?`, KEEP, "Install")) return;
			file = await fetchUpdate(found);
		}
		const start = new Uint8Array(await file.slice(0, 8192).arrayBuffer());
		const update = await post("api/update/check", { start: btoa(String.fromCharCode(...start)) });
		if (!found && !await ask(`Install version ${update.version}?`, [update.notes, KEEP].filter(Boolean).join(" "), "Install")) return;
		await send("api/update", file, sent => sent < file.size
			? sayUpdate(`Installing version ${update.version}`, { done: sent / file.size })
			: sayUpdate("Checking the update", { done: 1 }));
		sayUpdate("Restarting the console. This takes about a minute.");
		const state = await restarted();
		if (!state) return sayUpdate("The console has not come back. Check the cable. If its screen stays dark, hold the power button to turn it off, then turn it on again.");
		if (state.build !== update.build) return show(state), sayUpdate(`Version ${update.version} did not start, so the console went back to the version before.`);
		try { sessionStorage.updated = update.version; } catch {}
		leaving = true;
		location.reload(); // the new version has its own page
	} catch (error) {
		sayUpdate(plain(error), { offer: Boolean(found) });
	} finally {
		updating = false;
		waiting--;
		$("pick").disabled = $("check").disabled = $("install").disabled = false;
	}
}

/** The console's state once it's up for good, or nothing if it doesn't come back. */
async function restarted() {
	const end = Date.now() + RESTART;
	while (Date.now() < end) {
		await new Promise(done => setTimeout(done, 2000));
		const state = await call("api/state", { signal: AbortSignal.timeout(5000) }).catch(() => null);
		if (state?.settled) return state;
	}
}

$("install").addEventListener("click", () => installUpdate(null, latest));
$("pick").addEventListener("click", () => $("update-file").click());
$("update-file").addEventListener("change", event => {
	const [file] = event.target.files;
	if (file) installUpdate(file);
	event.target.value = "";
});
try {
	if (sessionStorage.updated) sayUpdate(`Updated to version ${sessionStorage.updated}.`);
	delete sessionStorage.updated;
} catch {}

$("files").addEventListener("change", event => {
	addAll([...event.target.files]);
	event.target.value = "";
});
for (const type of ["dragenter", "dragover"])
	addEventListener(type, event => { event.preventDefault(); $("drop").classList.add("over"); });
addEventListener("dragleave", event => { if (!event.relatedTarget) $("drop").classList.remove("over"); });
addEventListener("drop", event => {
	event.preventDefault();
	$("drop").classList.remove("over");
	dropped(event.dataTransfer).then(({ files, folders }) => addAll(files, folders)).catch(error => say(plain(error), true));
});
addEventListener("beforeunload", event => { if (waiting && !leaving) event.preventDefault(); });

load().then(() => lookForUpdate(true));
// It notices when the console is unplugged, and when it's back.
setInterval(() => { if (!document.hidden && !waiting) load(); }, 10000);
