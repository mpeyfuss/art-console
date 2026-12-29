// Runs inside an HTML work before its own scripts, so the owner page can turn it into a picture or video.
// The server adds it (device/page/server.py), and www/convert.js talks to it.
//
// It takes over the work's clock. Normally that follows real time. While frames are taken it moves one
// step per frame, however long that takes, so a slow work still makes a smooth video.
"use strict";
(() => {
	const STEP = 1000 / 60; // what a normal screen does. Two steps make one frame of video.
	const real = { frame: requestAnimationFrame.bind(window), now: performance.now.bind(performance), Date, wait: setTimeout.bind(window) };
	const started = Date.now() - real.now();
	let clock = real.now(), last = clock, held = false, stopped = false, ids = 1;
	let frames = new Map();
	const timers = new Map();

	const attempt = (work, ...args) => { try { work(...args); } catch (error) { console.error(error); } };
	const later = every => (work, delay = 0, ...args) => {
		const wait = Math.max(1, Number(delay) || 0);
		timers.set(ids, { at: clock + wait, every: every ? wait : 0, work: typeof work === "function" ? work : new Function(work), args });
		return ids++;
	};
	window.setTimeout = later(false);
	window.setInterval = later(true);
	window.clearTimeout = window.clearInterval = id => { timers.delete(id); };
	window.requestAnimationFrame = work => { frames.set(ids, work); return ids++; };
	window.cancelAnimationFrame = id => { frames.delete(id); };
	performance.now = () => clock;
	const now = () => Math.floor(started + clock);
	window.Date = new Proxy(real.Date, {
		construct: (date, args, target) => Reflect.construct(date, args.length ? args : [now()], target),
		apply: date => new date(now()).toString(),
		get: (date, name) => name === "now" ? now : Reflect.get(date, name),
	});
	// Sharp on any screen, and the same on every computer.
	Object.defineProperty(window, "devicePixelRatio", { get: () => 2, configurable: true });
	// WebGL normally throws its picture away once it's on screen.
	const context = HTMLCanvasElement.prototype.getContext;
	HTMLCanvasElement.prototype.getContext = function (kind, options) {
		return context.call(this, kind, /webgl/.test(kind) ? { ...options, preserveDrawingBuffer: true } : options);
	};

	function step(to) {
		for (let i = 0; i < 2000; i++) {
			let id = 0, next = null;
			for (const [key, timer] of timers) if (timer.at <= to && (!next || timer.at < next.at)) [id, next] = [key, timer];
			if (!next) break;
			clock = Math.max(clock, next.at);
			if (next.every) next.at += next.every;
			else timers.delete(id);
			attempt(next.work, ...next.args);
		}
		clock = to;
		const due = frames;
		frames = new Map();
		for (const work of due.values()) attempt(work, clock);
	}
	(function live() {
		real.frame(live);
		const passed = real.now() - last;
		if (held || passed < STEP - 2) return; // a faster screen would speed some works up
		last += passed;
		step(clock + Math.min(passed, 100));
	})();
	// Let pictures load and promises finish between steps.
	const settle = () => new Promise(done => { const { port1, port2 } = new MessageChannel(); port1.onmessage = () => { port1.close(); done(); }; port2.postMessage(0); });

	// ---------------------------------------------------------------- taking a picture

	const shown = element => {
		const box = element.getBoundingClientRect(), style = getComputedStyle(element);
		return box.width > 1 && box.height > 1 && box.right > 0 && box.bottom > 0 && box.left < innerWidth && box.top < innerHeight
			&& style.visibility !== "hidden" && (!element.checkVisibility || element.checkVisibility({ opacityProperty: true }));
	};
	const parts = () => [...document.querySelectorAll("canvas, img, video, svg")].filter(e => !e.parentElement?.closest("svg") && shown(e));

	async function drawing(svg, box) {
		const copy = svg.cloneNode(true);
		copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
		if (!copy.hasAttribute("viewBox")) copy.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
		copy.setAttribute("width", box.width * 2);
		copy.setAttribute("height", box.height * 2);
		const style = document.createElementNS("http://www.w3.org/2000/svg", "style");
		style.textContent = [...document.querySelectorAll("style")].map(s => s.textContent).join("\n");
		copy.prepend(style);
		const image = new Image();
		image.src = `data:image/svg+xml,${encodeURIComponent(new XMLSerializer().serializeToString(copy))}`;
		await image.decode();
		return image;
	}

	const pages = () => [document.documentElement, document.body];
	/** The part of the page to take: all of it, or only the work if the page is one work and nothing else. */
	function area() {
		const all = parts(), plain = pages().every(e => { const { backgroundColor, backgroundImage } = getComputedStyle(e); return /, 0\)$|^transparent$/.test(backgroundColor) && backgroundImage === "none"; });
		if (all.length !== 1 || !plain) return { x: 0, y: 0, w: innerWidth, h: innerHeight };
		const box = all[0].getBoundingClientRect();
		const x = Math.max(0, box.left), y = Math.max(0, box.top);
		return { x, y, w: Math.min(innerWidth, box.right) - x, h: Math.min(innerHeight, box.bottom) - y };
	}

	const paper = document.createElement("canvas");
	async function picture({ x, y, w: across, h: down }, width, height, type, quality) {
		const scale = Math.min(width / across, height / down);
		paper.width = Math.round(across * scale);
		paper.height = Math.round(down * scale);
		const pen = context.call(paper, "2d", { alpha: false });
		pen.fillStyle = "white"; // what a browser has behind a page
		pen.fillRect(0, 0, paper.width, paper.height);
		for (const element of pages()) {
			pen.fillStyle = getComputedStyle(element).backgroundColor;
			pen.fillRect(0, 0, paper.width, paper.height);
		}
		pen.scale(scale, scale);
		pen.translate(-x, -y);
		for (const element of parts()) {
			const style = getComputedStyle(element), box = element.getBoundingClientRect();
			let { left, top, width: w, height: h } = box;
			const own = [element.naturalWidth || element.videoWidth || element.width, element.naturalHeight || element.videoHeight || element.height];
			const source = element.localName === "svg" ? await drawing(element, box) : element;
			pen.save();
			if (/contain|cover/.test(style.objectFit) && own[0] > 0) {
				pen.beginPath();
				pen.rect(left, top, w, h);
				pen.clip();
				const fit = Math[style.objectFit === "cover" ? "max" : "min"](w / own[0], h / own[1]);
				left += (w - own[0] * fit) / 2;
				top += (h - own[1] * fit) / 2;
				[w, h] = [own[0] * fit, own[1] * fit];
			}
			pen.globalAlpha = Number(style.opacity);
			pen.imageSmoothingEnabled = !/pixelated|crisp/.test(style.imageRendering);
			pen.imageSmoothingQuality = "high";
			try { pen.drawImage(source, left, top, w, h); } catch (error) { if (error.name !== "InvalidStateError") throw error; } // not loaded yet
			pen.restore();
		}
		return new Promise((done, fail) => paper.toBlob(blob => blob ? done(blob) : fail(new Error("empty")), type, quality));
	}

	/** A page that only shows a GIF is that GIF. Its frames can't be read from here, but the file can. */
	async function onlyGif() {
		const all = parts();
		if (all.length !== 1 || all[0].localName !== "img") return null;
		const file = await fetch(all[0].currentSrc).then(answer => answer.blob()).catch(() => null);
		return file && await file.slice(0, 4).text() === "GIF8" ? file : null;
	}

	const say = message => parent.postMessage({ artConsole: true, ...message }, "*");
	const jobs = {
		async count() {
			say({ parts: parts().length });
		},
		async still({ width, height }) {
			say({ still: await picture(area(), width, height, "image/png") });
		},
		async animation({ width, height, count }) {
			const gif = await onlyGif();
			if (gif) return say({ gif });
			const same = area(); // every frame has to be one size
			for (let i = 0; i < count && !stopped; i++) {
				for (let half = 0; half < 2; half++) { step(clock + STEP); await settle(); }
				say({ frame: await picture(same, width, height, "image/jpeg", 0.95), index: i });
			}
			say({ finished: true });
		},
	};
	addEventListener("message", async ({ source, data }) => {
		if (source !== parent || !data?.artConsole) return;
		if (data.stop) return void (stopped = true);
		held = true;
		stopped = false;
		try {
			await jobs[data.take](data);
		} catch (error) {
			console.error(error);
			say({ problem: error.name === "SecurityError" ? "This work uses files from another website, which can't be captured." : "This work could not be captured." });
		} finally {
			held = false;
			last = real.now();
		}
	});
	addEventListener("load", () => real.wait(() => say({
		ready: true,
		width: document.documentElement.scrollWidth,
		height: document.documentElement.scrollHeight,
		text: Boolean(document.body?.innerText.trim()),
	}), 1000));
})();
