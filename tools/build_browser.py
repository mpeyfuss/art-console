# /// script
# requires-python = ">=3.12"
# ///
"""Pack a small full-screen browser (Cog, on WPE WebKit) for the device: uv run tools/build_browser.py

Batocera has no browser, and its own libraries don't match any that is ready to download. So this
collects Cog and everything it needs from Debian 13 for 64-bit ARM into one folder that runs on
its own, and writes it to build/browser/browser.tar.gz. device/browser.sh puts it on the device.

Packages come from deb.debian.org over HTTPS and each is checked against Debian's own list.
"""

import concurrent.futures as cf
import gzip
import hashlib
import io
import lzma
import posixpath
import re
import tarfile
import urllib.request
from pathlib import Path

BUILD = Path(__file__).resolve().parent.parent / "build/browser"
SITE = "https://deb.debian.org/"
SUITES = [  # later ones win
    ("debian", "trixie"),
    ("debian", "trixie-updates"),
    ("debian-security", "trixie-security"),
]
WANT = """
cog libwpewebkit-2.0-1 libwpebackend-fdo-1.0-1 libgl1-mesa-dri libegl1 libgles2 libgbm1
gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-pulseaudio
xkb-data shared-mime-info fontconfig fontconfig-config fonts-dejavu-core ca-certificates
""".split()
# Asked for by something above, but only to set up or run a whole Debian system.
SKIP = set(
    """
adduser bubblewrap dbus dbus-bin dbus-daemon dbus-session-bus-common dbus-system-bus-common
dbus-user-session dconf-gsettings-backend dconf-service debconf dpkg init install-info iso-codes
libpam-modules libpam-runtime login media-types openssl passwd perl perl-base sensible-utils
sgml-base systemd systemd-sysv tar ucf xdg-dbus-proxy xml-core
""".split()
)
DROP = re.compile(r"usr/(share/(doc|man|info|locale|lintian|bug|gtk-doc|bash-completion|zsh)|include|games)(/|$)")


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def load_index() -> dict[str, dict]:
    packages = {}
    for archive, suite in SUITES:
        text = lzma.decompress(fetch(f"{SITE}{archive}/dists/{suite}/main/binary-arm64/Packages.xz")).decode()
        for block in text.split("\n\n"):
            fields = dict(re.findall(r"^([\w-]+): (.*)$", block, re.MULTILINE))
            if fields:
                fields["url"] = f"{SITE}{archive}/{fields['Filename']}"
                packages[fields["Package"]] = fields
    return packages


def names(field: str) -> list[list[str]]:
    """'a (>= 1) | b, c:any' -> [[a, b], [c]]"""
    return [[re.split(r"[ :(]", alt.strip())[0] for alt in dep.split("|")] for dep in field.split(",") if dep.strip()]


def resolve(packages: dict[str, dict]) -> list[dict]:
    providers: dict[str, list[str]] = {}
    for name, fields in packages.items():
        for [virtual] in names(fields.get("Provides", "")):
            providers.setdefault(virtual, []).append(name)
    todo, chosen = list(reversed(WANT)), {}
    while todo:
        name = todo.pop()
        if name in chosen or name in SKIP:
            continue
        if name not in packages:
            options = providers.get(name)
            if not options:
                raise SystemExit(f"Debian has no package called {name}")
            if not any(o in chosen or o in SKIP for o in options):
                todo.append(options[0])
            continue
        chosen[name] = packages[name]
        for field in ("Pre-Depends", "Depends"):
            for alts in names(packages[name].get(field, "")):
                if not any(a in chosen or a in SKIP for a in alts):
                    todo.append(alts[0])
    return [chosen[n] for n in sorted(chosen)]


def download(package: dict) -> Path:
    file = BUILD / "packages" / posixpath.basename(package["Filename"])
    data = file.read_bytes() if file.exists() else b""
    if hashlib.sha256(data).hexdigest() != package["SHA256"]:
        data = fetch(package["url"])
        if hashlib.sha256(data).hexdigest() != package["SHA256"]:
            raise SystemExit(f"{file.name} doesn't match Debian's checksum")
        file.write_bytes(data)
    return file


def contents(deb: Path) -> tarfile.TarFile:
    """A .deb is an ar archive with the files in a member called data.tar.*"""
    data, at = deb.read_bytes(), 8
    while at < len(data):
        name, size = data[at : at + 16].decode().strip().rstrip("/"), int(data[at + 48 : at + 58])
        if name.startswith("data.tar"):
            return tarfile.open(fileobj=io.BytesIO(data[at + 60 : at + 60 + size]))
        at += 60 + size + size % 2
    raise SystemExit(f"{deb.name} has no files in it")


def pack(debs: list[Path], out: Path) -> None:
    seen, certificates = set(), []
    part = out.with_suffix(".part")
    with (
        gzip.GzipFile(part, "wb", 6, mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar,
    ):

        def add(name: str, *, data: bytes | None = None, link: str = "", mode: int = 0o644) -> None:
            info = tarfile.TarInfo(name)
            info.mode = mode
            if link:
                info.type, info.linkname = tarfile.SYMTYPE, link
            elif data is None:
                info.type, info.mode = tarfile.DIRTYPE, 0o755
            else:
                info.size = len(data)
            seen.add(name)
            tar.addfile(info, io.BytesIO(data) if data else None)

        for name in "usr usr/bin usr/sbin usr/lib etc dev proc sys tmp run home art var var/cache".split():
            add(name)
        for name in ("bin", "sbin", "lib"):
            add(name, link=f"usr/{name}")

        for deb in debs:
            with contents(deb) as src:
                for m in src:
                    name = posixpath.normpath(m.name)
                    name = re.sub(r"^(bin|sbin|lib)(?=/|$)", r"usr/\1", name)
                    if name.startswith(("/", "..")):
                        raise SystemExit(f"{deb.name} has a file outside its folder: {m.name}")
                    if name == "." or name in seen or DROP.match(name):
                        continue
                    if name.startswith("usr/share/ca-certificates/") and m.isfile():
                        certificates.append(src.extractfile(m).read())
                        continue
                    seen.add(name)
                    m.name, m.uid, m.gid, m.uname, m.gname, m.mtime = name, 0, 0, "root", "root", 0
                    if m.islnk():
                        m.linkname = re.sub(r"^(bin|sbin|lib)(?=/)", r"usr/\1", posixpath.normpath(m.linkname))
                    tar.addfile(m, src.extractfile(m) if m.isfile() else None)

        # What Debian's install scripts would have made. The device does the rest once, in browser.sh.
        for folder in ("etc/ssl", "etc/ssl/certs"):
            if folder not in seen:
                add(folder)
        add("etc/ssl/certs/ca-certificates.crt", data=b"\n".join(certificates))
        add("etc/passwd", data=b"root:x:0:0:root:/home:/bin/false\n")
        add("etc/group", data=b"root:x:0:\n")
        add("etc/nsswitch.conf", data=b"hosts: files dns\n")
        add("etc/hosts", data=b"127.0.0.1 localhost\n")
        add("etc/resolv.conf", data=b"")
    part.replace(out)


def main() -> None:
    (BUILD / "packages").mkdir(parents=True, exist_ok=True)
    packages = resolve(load_index())
    print(f"{len(packages)} packages, {sum(int(p['Size']) for p in packages) / 1e6:.0f} MB to download")
    with cf.ThreadPoolExecutor(6) as pool:
        debs = list(pool.map(download, packages))
    keep = {d.name for d in debs}
    for old in (BUILD / "packages").glob("*.deb"):
        if old.name not in keep:
            old.unlink()
    out = BUILD / "browser.tar.gz"
    pack(debs, out)
    (BUILD / "packages.txt").write_text("".join(f"{p['Package']} {p['Version']}\n" for p in packages))
    print(
        f"{out.relative_to(Path.cwd()) if out.is_relative_to(Path.cwd()) else out}: {out.stat().st_size / 1e6:.0f} MB"
    )


if __name__ == "__main__":
    main()
