# shellcheck shell=bash disable=SC2029
# Put the browser from tools/build_browser.py on the device. Sourced after common.sh.
BROWSER=/userdata/system/art-browser
BUNDLE="$ROOT/build/browser/browser.tar.gz"

need_browser() {
	[[ -f "$BUNDLE" ]] && return
	echo "The HTML/SVG browser is not built. Run: uv run tools/build_browser.py" >&2
	exit 1
}

install_browser() {
	local sum free
	sum="$(shasum -a 256 "$BUNDLE" | cut -d' ' -f1)"
	remote mkdir -p "$BROWSER"
	rsync -rt -e "ssh ${SSH_OPTS[*]}" "$ROOT/device/browser/open.py" "$HOST:$BROWSER/"
	if [[ "$(remote "cat $BROWSER/root/.bundle 2>/dev/null || true")" == "$sum" ]]; then return; fi

	# The browser is full of links between files, which exFAT cards can't store.
	remote "cd $BROWSER && ln -sfn x link-test && test -L link-test && unlink link-test" || {
		echo "This file system does not support symlinks, which the browser requires:" >&2
		remote "grep ' /userdata ' /proc/mounts" >&2 || true
		exit 1
	}
	# --one-file-system: never follow a mount out of the folder.
	remote 'rm -rf --one-file-system /userdata/system/art-browser/root && mkdir /userdata/system/art-browser/root'
	free="$(remote "df -Pm $BROWSER | tail -1" | awk '{print $4}')"
	if ((free < 900)); then
		echo "Not enough space for the browser: 900 MB needed, $free MB free." >&2
		exit 1
	fi
	echo "Copying the browser ($(du -m "$BUNDLE" | cut -f1) MB, takes a few minutes)"
	remote "tar -xzf - -C $BROWSER/root" <"$BUNDLE"
	remote "mkdir -p $BROWSER/root/art && python3 $BROWSER/open.py --setup && echo $sum >$BROWSER/root/.bundle"
}
