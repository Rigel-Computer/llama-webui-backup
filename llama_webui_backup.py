#!/usr/bin/env python3
"""
llama_webui_backup.py

Backs up the IndexedDB of the llama.cpp WebUI whenever it changes.
Built to run inside a container (see docker/): the browser folders are
mounted read-only, the backups go to a Docker volume, there is no network.
Works with Chromium-based browsers (Edge, Chrome, Brave, ...) and Firefox.

Safety rules:
- Read-only towards the browser: the script never writes into browser folders.
- Backups are private to the current user (folders 0700, files 0600).
- A sudden drop in size (e.g. browser data wiped) marks the previous
  backup as "_keep"; "_keep" backups are never deleted automatically.
"""
import os, re, sys, time, shutil, zipfile, tempfile
from pathlib import Path
from datetime import datetime, timedelta
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver
from watchdog.events import FileSystemEventHandler


def env_int(name, default, minimum, maximum=None):
    raw = os.environ.get(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError:
        sys.exit(f"{name} must be a whole number, got {raw!r}.")
    if value < minimum or (maximum is not None and value > maximum):
        limit = f"between {minimum} and {maximum}" if maximum is not None else f"at least {minimum}"
        sys.exit(f"{name} must be {limit}, got {value}.")
    return value


# --- Settings (environment variables) ---------------------------------------
PORT       = str(env_int("LLAMA_PORT", 8080, 1, 65535))
HOSTS      = ("localhost", "127.0.0.1")
BACKUP_DIR = Path(os.environ.get("LLAMA_BACKUP_DIR", "/backups"))
QUIET      = env_int("LLAMA_BACKUP_QUIET", 30, 1)        # seconds without changes before a backup
RECENT     = env_int("LLAMA_KEEP_RECENT_HOURS", 2, 0)    # keep every backup of the last N hours
GAP        = env_int("LLAMA_SESSION_GAP_MINUTES", 30, 1) # longer without a backup = new session
DAYS       = env_int("LLAMA_KEEP_SESSIONS_DAYS", 90, 1)  # per session: last + newest per hour, for D days
SHRINK     = env_int("LLAMA_SHRINK_PERCENT", 50, 1, 99)  # new size below X % of the last -> keep the last
RESCAN     = env_int("LLAMA_RESCAN", 60, 5)              # seconds between searches for new/recreated folders
# Where the browser folders are mounted, e.g.
#   LLAMA_BROWSER_ROOTS="edge=/browser/edge,firefox=/browser/firefox"
# Labels starting with "firefox" are Firefox profile folders,
# all others Chromium "User Data" folders.
ROOTS      = os.environ.get("LLAMA_BROWSER_ROOTS", "")
# Polling works everywhere; file events from host folders do not reliably
# reach containers under Docker Desktop. On native Linux Docker, 0 is fine.
POLLING    = os.environ.get("LLAMA_POLLING", "1") == "1"
# -----------------------------------------------------------------------------

def browser_roots():
    """Parses LLAMA_BROWSER_ROOTS into ({label: Chromium folder}, {label: Firefox folder})."""
    chromium, firefox = {}, {}
    for entry in filter(None, (e.strip() for e in ROOTS.split(","))):
        label, _, path = entry.partition("=")
        if not label or not path or not Path(path).is_absolute():
            sys.exit(f"LLAMA_BROWSER_ROOTS: expected label=/absolute/path, got {entry!r}.")
        (firefox if label.startswith("firefox") else chromium)[label] = Path(path)
    if not chromium and not firefox:
        sys.exit("LLAMA_BROWSER_ROOTS is empty. Example: edge=/browser/edge")
    return chromium, firefox


def clean(label):
    return "".join(c if c.isalnum() or c in "-_." else "-" for c in label)


# Files that change without the data changing, or that the browser rebuilds:
# LevelDB's LOCK, SQLite's shared-memory index (-shm).
def ignored(name):
    return name == "LOCK" or name.endswith("-shm")


def find_targets():
    """Returns {label: [folder, ...]}.
    Chromium keeps an origin's IndexedDB in one of two forms:
      LevelDB:  http_localhost_8080.indexeddb.leveldb  (+ .indexeddb.blob for binary values)
      SQLite:   a folder named after the origin       (Chrome 150 and later, new data only)
    Every folder of the origin goes into one target, so they are always
    backed up together with the same timestamp."""
    targets = {}
    chromium, firefox = browser_roots()
    for browser, root in chromium.items():
        if not root.is_dir():
            continue
        for idb in [root / "IndexedDB", *root.glob("*/IndexedDB")]:
            if not idb.is_dir():
                continue
            profile = idb.parent.name
            for host in HOSTS:
                # "http_localhost_8080" followed by anything but a digit (port 80 must not match 8080)
                origin = re.compile(rf"http_{re.escape(host)}_{PORT}(?!\d)")
                try:
                    dirs = sorted(d for d in idb.iterdir() if d.is_dir() and origin.match(d.name))
                except OSError:
                    continue
                if dirs:
                    targets[clean(f"{browser}_{profile}_{host}")] = dirs
    for browser, ff in firefox.items():
        if not ff.is_dir():
            continue
        for prof in ff.iterdir():
            store = prof / "storage/default"
            if not store.is_dir():
                continue
            for host in HOSTS:
                # "http+++localhost+8080", optionally "^userContextId=3" for a container tab
                origin = re.compile(rf"http\+\+\+{re.escape(host)}\+{PORT}(\^.*)?$")
                for site in store.iterdir():
                    m = origin.match(site.name)
                    if m and (site / "idb").is_dir():
                        suffix = m.group(1) or ""
                        targets[clean(f"{browser}_{prof.name}_{host}{suffix}")] = [site / "idb"]
    return targets


def snapshot(dirs):
    """Fingerprint (names, sizes, modification times) and total size."""
    sig, total = [], 0
    for base in dirs:
        for p in base.rglob("*"):
            try:
                if p.is_file() and not p.is_symlink() and not ignored(p.name):
                    st = p.stat()
                    sig.append((base.name, str(p.relative_to(base)), st.st_size, st.st_mtime_ns))
                    total += st.st_size
            except OSError:
                pass  # file vanished during the scan
    return tuple(sorted(sig)), total


def private_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass  # e.g. a mount owned by someone else; Windows ignores it anyway


def backups_in(dest_dir):
    return sorted(dest_dir.glob("*.zip"))


def content_size(zpath):
    try:
        with zipfile.ZipFile(zpath) as z:
            return sum(i.file_size for i in z.infolist())
    except (OSError, zipfile.BadZipFile):
        return None


def mark_keep(zpath):
    if zpath.stem.endswith("_keep"):
        return zpath
    kept = zpath.with_name(f"{zpath.stem}_keep.zip")
    zpath.rename(kept)
    print(f"[!] Kept permanently: {kept}", flush=True)
    return kept


def backup_time(z):
    """Timestamp from a name like 2026-11-27_15-13-37.zip (or ..._2.zip), else None."""
    try:
        return datetime.strptime(z.name[:19], "%Y-%m-%d_%H-%M-%S")
    except ValueError:
        return None


def prune(dest_dir, now=None):
    """Thin out regular backups. Kept are:
    1. everything from the last RECENT hours        (operator errors: "just deleted that")
    2. per session: the last backup and the newest  (browser errors and long sessions)
       of each hour, for sessions of the last DAYS days
    3. older sessions: the newest backup per month  (late-noticed partial loss)
    4. always: the newest backup, every "_keep" backup, every file with an unknown name"""
    now = now or datetime.now()
    dated = sorted((t, z) for z in backups_in(dest_dir)
                   if not z.stem.endswith("_keep") and (t := backup_time(z)))
    if not dated:
        return
    keep = {dated[-1][1]}
    sessions, current = [], [dated[0]]
    for prev, item in zip(dated, dated[1:]):
        if item[0] - prev[0] > timedelta(minutes=GAP):
            sessions.append(current)
            current = []
        current.append(item)
    sessions.append(current)

    newest_per_month = {}
    for session in sessions:
        if session[-1][0] >= now - timedelta(days=DAYS):
            keep.add(session[-1][1])
            keep |= set({t.strftime("%Y-%m-%d %H"): z for t, z in session}.values())
        else:
            newest_per_month[session[-1][0].strftime("%Y-%m")] = session[-1][1]
    keep |= set(newest_per_month.values())
    keep |= {z for t, z in dated if t >= now - timedelta(hours=RECENT)}
    for _, z in dated:
        if z not in keep:
            z.unlink()


def copy_with_retry(src, dst, tries=5):
    last_error = None
    for i in range(tries):
        try:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, symlinks=True,
                            ignore=lambda _, names: [n for n in names if ignored(n)])
            return True
        except (OSError, shutil.Error) as e:
            last_error = e
            time.sleep(2 * (i + 1))
    print(f"[!] Copy failed: {src} ({last_error})", flush=True)
    return False


def backup(dest_dir, dirs):
    """Writes one ZIP (0600) and returns its path, or None on failure."""
    private_dir(dest_dir)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    zpath, n = dest_dir / f"{stamp}.zip", 1
    while zpath.exists() or zpath.with_name(f"{zpath.stem}_keep.zip").exists():
        n += 1
        zpath = dest_dir / f"{stamp}_{n}.zip"
    part = zpath.with_name(zpath.name + ".part")
    with tempfile.TemporaryDirectory() as tmp:
        for src in dirs:
            if not copy_with_retry(src, Path(tmp) / src.name):
                return None
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as z:
            for f in Path(tmp).rglob("*"):
                if f.is_file() and not f.is_symlink():
                    z.write(f, f.relative_to(tmp))
    os.replace(part, zpath)  # a ZIP is either complete or not there at all
    return zpath


class Target(FileSystemEventHandler):
    def __init__(self, label, dirs):
        self.label, self.dirs = label, dirs
        self.dest = BACKUP_DIR / label
        self.watches = {}                             # folder -> (watch, inode)
        self.last_event = time.monotonic() - QUIET    # initial backup at start
        self.last_sig = None
        self.missing = False
        existing = backups_in(self.dest) if self.dest.is_dir() else []
        self.last_size = content_size(existing[-1]) if existing else None

    def on_any_event(self, event):
        if not event.is_directory and not ignored(Path(str(event.src_path)).name):
            self.last_event = time.monotonic()        # every change restarts the clock

    def vanished(self):
        """All folders of this target are gone, e.g. site data cleared."""
        if self.missing:
            return
        self.missing = True
        existing = backups_in(self.dest) if self.dest.is_dir() else []
        print(f"[!] {self.label}: WebUI data disappeared from the browser.", flush=True)
        if existing:
            mark_keep(existing[-1])

    def tick(self, now):
        if self.missing or self.last_event is None or now - self.last_event < QUIET:
            return                                    # browser still writing: wait
        self.last_event = None
        sig, size = snapshot(self.dirs)
        if sig == self.last_sig:
            return                                    # nothing new: no new ZIP
        if self.last_size and size < self.last_size * SHRINK / 100:
            existing = backups_in(self.dest)
            print(f"[!] {self.label}: size dropped from {self.last_size} to {size} bytes.", flush=True)
            if existing:
                mark_keep(existing[-1])               # last good state: never deleted
        zpath = backup(self.dest, self.dirs)
        if zpath is None:
            self.last_event = now                     # try again later
            return
        self.last_sig, self.last_size = sig, size
        prune(self.dest)
        print(f"[+] {self.label}: {zpath.name}", flush=True)


def sync(observer, targets):
    """Adds new targets, re-attaches recreated folders, notices vanished ones."""
    found = find_targets()
    for label, dirs in found.items():
        t = targets.get(label)
        if t is None:
            t = targets[label] = Target(label, dirs)
        t.dirs = dirs
        if t.missing:
            print(f"[*] {label}: WebUI data is back.", flush=True)
            t.missing = False
        for d in dirs:
            try:
                inode = d.stat().st_ino
            except OSError:
                continue
            old = t.watches.get(d)
            if old and old[1] == inode:
                continue
            if old:
                try:
                    observer.unschedule(old[0])
                except Exception:
                    pass
            t.watches[d] = (observer.schedule(t, str(d), recursive=True), inode)
            t.last_event = time.monotonic() - QUIET   # check right away
            print(f"[*] Watching {label}: {d}", flush=True)
        for d in [d for d in t.watches if d not in dirs]:
            try:
                observer.unschedule(t.watches.pop(d)[0])
            except Exception:
                pass
    for label, t in targets.items():
        if label not in found:
            t.vanished()


def main():
    browser_roots()                                   # fail early on a bad setting
    created = not BACKUP_DIR.exists()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if created:
        private_dir(BACKUP_DIR)

    observer, targets = (PollingObserver() if POLLING else Observer()), {}
    observer.start()
    print(f"[*] Backups to: {BACKUP_DIR}", flush=True)
    next_scan = 0.0
    try:
        while True:
            now = time.monotonic()
            if now >= next_scan:
                sync(observer, targets)
                if not targets:
                    print(f"[ ] No WebUI data for port {PORT} yet (is LLAMA_PORT right, was the WebUI "
                          f"opened in this browser?). Looking again in {RESCAN} s.", flush=True)
                next_scan = now + RESCAN
            for t in targets.values():
                t.tick(now)
            time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        observer.stop()
        observer.join()


if __name__ == "__main__":
    main()
