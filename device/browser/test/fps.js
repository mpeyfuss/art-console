// Prints the frame rate and page size to the log every 5 seconds, so device/browser.sh can save them.
let frames = 0, since = performance.now();
requestAnimationFrame(function tick(now) {
	frames++;
	if (now - since >= 5000) {
		console.log(`FPS ${(frames * 1000 / (now - since)).toFixed(1)} at ${innerWidth}x${innerHeight} x${devicePixelRatio}`);
		frames = 0;
		since = now;
	}
	requestAnimationFrame(tick);
});
addEventListener("error", e => console.log("PAGE ERROR " + e.message));
