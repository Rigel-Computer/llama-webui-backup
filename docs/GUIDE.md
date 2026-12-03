# llama-webui-backup - Guide

Everything beyond the quick start in the [README](../README.md): how the watcher works, configuration, setup in your own stack, restore and security details.

## How it works

1. **Find:** looks in the mounted browser folders for the WebUI's data (`localhost` and `127.0.0.1` on your port). The search repeats every 60 seconds, so a folder the browser deleted and recreated is picked up again.
2. **Watch:** [`watchdog`](https://pypi.org/project/watchdog/) checks the folders for changes.
3. **Debounce:** the browser writes constantly while you chat. A backup is only taken after 30 seconds without changes.
4. **Copy:** locked files are retried several times. The `LOCK` file and SQLite's `-shm` file are skipped, symbolic links are not followed.
5. **Deduplicate:** if nothing changed since the last backup, no new ZIP is written.
6. **Store:** both browser folders (`.leveldb` and, if present, `.blob`) go into **one** ZIP per browser profile, so they always match. ZIPs are written completely or not at all.
7. **Protect against loss:** if the data shrinks below half of the last backup, or disappears entirely, the last backup before that is renamed to `…_keep.zip`. Such backups are never deleted automatically.
8. **Thin out:** back up often, clean up smartly. Kept are
   - every backup of the last 2 hours - so a chat you deleted by mistake a minute ago can still be recovered,
   - per session (a new one starts after 30 minutes without a backup) the last backup and the newest of each hour, for 90 days,
   - after that, the newest backup per month - for a partial loss noticed only much later,
   - always: the newest backup and every `…_keep.zip`.

   The main job is protecting against the browser losing data. Protection against your own mistakes comes on top.

Works with Chromium-based browsers (Edge, Chrome, Chromium, Brave, Vivaldi, Opera) and Firefox, on Windows, macOS and Linux hosts. Not covered: Snap/Flatpak browsers and Safari.

## Setup with the example file

1. Create the backup volume once:
   ```
   docker volume create llama-webui-backups
   ```
2. Adjust [`docker/compose.example.yml`](../docker/compose.example.yml): your port (`LLAMA_PORT`), your browser folder (see [Which folder to mount](#which-folder-to-mount)) and, on a Linux host, the `UID` build argument (`id -u`).
3. Start it, from the repository root:
   ```
   docker compose -f docker/compose.example.yml up -d --build
   docker compose -f docker/compose.example.yml logs -f
   ```
   You should see `[*] Watching edge_Default_localhost: …` and shortly after that the first backup.

To add it to your own `docker-compose.yml`, copy the service and the `volumes` block and point `build.context` to your clone of this repository. The watcher then starts and stops together with your stack.

`${LOCALAPPDATA}` is filled in by Docker Compose when you run it from PowerShell or cmd.

## Adding it to your own docker-compose.yml

Usually the watcher should run as part of your existing stack. Put the repository folder next to your `docker-compose.yml`:

```
your-stack/
├── docker-compose.yml
└── llama-webui-backup/        <- this repository
    ├── llama_webui_backup.py
    ├── requirements.txt
    └── docker/Dockerfile
```

Then add this service and the `volumes` block (Edge on Windows, profile `Default`, port 8080):

```yaml
services:
  # ... your existing services ...

  webui-backup:
    build:
      context: ./llama-webui-backup        # repository folder, relative to your compose file
      dockerfile: docker/Dockerfile        # relative to the context
    restart: unless-stopped
    network_mode: none
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    environment:
      LLAMA_PORT: "8080"
      LLAMA_BROWSER_ROOTS: "edge=/browser/edge"
      TZ: Europe/Berlin
    volumes:
      - type: bind                         # read: the browser folder, read-only
        source: ${LOCALAPPDATA}/Microsoft/Edge/User Data/Default/IndexedDB
        target: /browser/edge/Default/IndexedDB
        read_only: true
      - type: volume                       # write: the backup volume
        source: llama-webui-backups
        target: /backups

volumes:
  llama-webui-backups:
    external: true
```

Things to know:

- **`build.context`** is the folder Docker builds the image from; `COPY` in the Dockerfile looks there. The path counts from your compose file.
- **Top-level `volumes:`** declares the named volume for the whole project; the service only mounts it (`source` = which volume, `target` = where it appears in the container). If your compose file already has a top-level `volumes:` block, add the two lines there instead of a second block.
- **`external: true`** means you manage the volume (`docker volume create`), not Compose. Compose never creates or deletes it, and its name stays exactly `llama-webui-backups`, without the project name in front.
- **No network:** `network_mode: none` replaces any `networks:` entry; do not add the service to your networks.
- **`${LOCALAPPDATA}`** only exists in Windows shells (PowerShell, cmd). From WSL or Git Bash, write the path out: `C:/Users/<name>/AppData/Local/Microsoft/Edge/User Data/Default/IndexedDB`.

Start only this service: `docker compose up -d --build webui-backup`.

## Getting backups out

Inside the volume, backups always live at

```
/backups/<browser>_<profile>_<host>/<timestamp>.zip
```

e.g. `/backups/edge_Default_localhost/2026-11-27_15-13-37_keep.zip`. One command copies them to your disk; the files then belong to you, not to root:

```
# all backups, e.g. to an external drive
docker compose -f docker/compose.example.yml cp webui-backup:/backups D:\Backup\llama-webui

# a single backup
docker compose -f docker/compose.example.yml cp webui-backup:/backups/edge_Default_localhost/2026-11-27_15-13-37_keep.zip .
```

This works while the container is stopped, as long as it exists. If only the volume is left:

```
docker run --rm -v llama-webui-backups:/b:ro -v D:\Backup\llama-webui:/out alpine cp -a /b/. /out/
```

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLAMA_PORT` | `8080` | WebUI port as shown in the browser's address bar |
| `LLAMA_BROWSER_ROOTS` | - (required) | where the browser folders are mounted, e.g. `edge=/browser/edge,firefox=/browser/firefox`; labels starting with `firefox` are Firefox profile folders, all others Chromium "User Data" folders |
| `LLAMA_BACKUP_QUIET` | `30` | seconds without changes before a backup |
| `LLAMA_KEEP_RECENT_HOURS` | `2` | keep every backup of the last N hours |
| `LLAMA_SESSION_GAP_MINUTES` | `30` | longer than this without a backup starts a new session |
| `LLAMA_KEEP_SESSIONS_DAYS` | `90` | per session, keep the last backup and the newest of each hour for this many days; older: one per month |
| `LLAMA_SHRINK_PERCENT` | `50` | if the data drops below this percentage of the last backup, that backup is kept permanently |
| `LLAMA_RESCAN` | `60` | seconds between searches for new or recreated folders |
| `LLAMA_POLLING` | `1` | `1` = check folders regularly (needed with Docker Desktop on Windows/macOS, where file events from the host do not reliably reach containers); `0` = file events, fine on native Linux Docker |
| `LLAMA_BACKUP_DIR` | `/backups` | backup folder inside the container |

Invalid values stop the watcher with a message instead of being guessed.

## Which folder to mount

Mount the browser profile's IndexedDB folder read-only, keeping the profile name in the target path (`/browser/<label>/<profile>/IndexedDB`).

The paths below are guidelines: browser versions, profiles and portable installations can differ. To find the WebUI's folders by name on Windows (Explorer search rarely looks into the hidden `AppData`):

```powershell
Get-ChildItem "$env:LOCALAPPDATA","$env:APPDATA" -Recurse -Directory -ErrorAction SilentlyContinue |
  Where-Object Name -match 'localhost.8080' | Select-Object FullName
```

| Browser | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Edge | `%LOCALAPPDATA%\Microsoft\Edge\User Data\<Profile>\IndexedDB` | `~/Library/Application Support/Microsoft Edge/<Profile>/IndexedDB` | `~/.config/microsoft-edge/<Profile>/IndexedDB` |
| Chrome | `%LOCALAPPDATA%\Google\Chrome\User Data\<Profile>\IndexedDB` | `~/Library/Application Support/Google/Chrome/<Profile>/IndexedDB` | `~/.config/google-chrome/<Profile>/IndexedDB` |
| Firefox | `%APPDATA%\Mozilla\Firefox\Profiles\<profile>\storage\default` | `~/Library/Application Support/Firefox/Profiles/<profile>/storage/default` | `~/.mozilla/firefox/<profile>/storage/default` |

`<Profile>` is usually `Default` or `Profile 1`. Inside, Chromium browsers keep the WebUI's data in one of two forms:

- **LevelDB:** `http_localhost_<port>.indexeddb.leveldb`, plus `….indexeddb.blob` for binary values (files, images) if an app stores them as such.
- **SQLite** (Chrome 150 and later, for data created since then or after site data was cleared): a folder starting with `http_localhost_<port>`, one file per database.

The watcher picks up every folder starting with `http_localhost_<port>` (or `http_127.0.0.1_<port>`) and backs them up together. Firefox uses `storage/default/http+++localhost+<port>/idb`; the folder only exists once the WebUI has been opened in that profile. In a container tab it is called `…+<port>^userContextId=<n>` and gets its own backups. Firefox Portable keeps its profile under `…\FirefoxPortable\Data\profile`.

## Restore

1. Stop the watcher: `docker compose … stop webui-backup`.
2. Copy the backup out (see [Getting backups out](#getting-backups-out)). After a loss, start with the newest `…_keep.zip`.
3. **Close the browser completely.** Edge often keeps running in the background: check Task Manager, or disable Startup boost and background apps in Edge settings.
4. **Rename** the current WebUI folder(s), e.g. to `….leveldb.old`. Do not delete them.
5. Unzip the backup into the `IndexedDB` folder.
6. Start the browser, open the WebUI at **the same address as before**, then start the watcher again.

If one backup does not work, try the next older one.

## JSON export

The ZIP backups protect against total loss. For readable, browser-independent data, paste [`export_llamaui.js`](../export_llamaui.js) into the browser console (F12 → Console) on the WebUI page. It downloads all data from the `LlamaUi` database as JSON. Binary attachments are not included.

Read the code before pasting it. It is short, reads only the local database and sends nothing over the network. Never paste console code you do not understand - that is a common trick to take over accounts.

## Security

The design assumes one user per browser profile: the person in front of the browser is the person whose chats are backed up.

**The container**

- no network (`network_mode: none`), no capabilities, `no-new-privileges`, read-only file system, unprivileged user
- the browser folder is mounted read-only; the script never writes into it
- the Docker socket is not mounted
- no shell commands, no `eval`, no execution of data it reads
- `watchdog` is installed with `--require-hashes`, so a changed package on PyPI is rejected; the Dockerfile explains how to pin the base image to a digest

**What to be aware of**

- **The container sees more than the WebUI.** The mounted `IndexedDB` folder holds the databases of *all* websites in that browser profile (e.g. web mail, messengers, note apps). Cookies, passwords and history are not in it. The container cannot send any of it anywhere, and the script copies only the WebUI folders. A narrower mount (only `http_localhost_<port>.indexeddb.leveldb`) is possible, but Docker then fails to start when the folder is missing, and the mount goes stale when the browser recreates the folder.
- **Backups are plaintext.** They contain your complete chats. Inside the volume they are readable only by the container user (`0700`/`0600`). On a Linux host, Docker volumes live under `/var/lib/docker/volumes`, readable only by root. On Windows and macOS they live in Docker Desktop's virtual disk.
- **The volume survives a lot, but not everything.** `docker compose down -v`, `docker volume prune` and `docker system prune --volumes` leave it alone (it is external and named). `docker volume rm llama-webui-backups`, `docker volume prune -a`, uninstalling Docker Desktop or its "Clean / Purge data" and factory reset remove it. So: copy the backups out regularly to a second place - an external drive or a NAS on your own network.
- **Keep the backups local.** Do not put the copied-out backups into a cloud service unless they are encrypted end to end. On Windows, check whether OneDrive backs up Documents and Desktop, and copy them somewhere else.
- **Docker is a strong boundary, not an absolute one.** Access to the Docker socket equals root on the host, and `privileged` or broad mounts tear the boundary down. This compose file uses none of that.

## Updating dependencies

```
pip install pip-tools
echo "watchdog" > requirements.in
pip-compile --generate-hashes --output-file requirements.txt requirements.in
```

Then rebuild the image (`docker compose … up -d --build`).

## Limitations

- **Copies are made while the browser is running.** The quiet period reduces the risk of catching a write in progress but cannot rule it out. That is what the many versions are for.
- **A ZIP restores the whole folder.** Single chats cannot be extracted, and an Edge backup does not fit into Firefox.
- **The shrink check works on file sizes.** A wiped or recreated database is caught reliably. A partial loss is not always: the database frees the space only later, sometimes growing briefly first. The long history (sessions for 90 days, then monthly) covers that case.
- **Docker Desktop on Windows** reads host files through its file sharing. Whether that always works with files locked by a running Edge depends on the system; retries and versions cover for it.

## Tips

- Always use the same address, e.g. **always** `localhost:8080`, never alternating with `127.0.0.1`.
- Optionally run `await navigator.storage.persist()` in the console to ask the browser not to evict the data on its own.
- Rehearse a restore once, before anything is lost.

## Status

The script is tested on Linux with simulated browser folders and `watchdog` 7.1.1, with and without polling: initial backup, backup after a change, `.blob` folder appearing later, SQLite-style folder, shrink and wipe detection (including across a restart), folder recreated by the browser, session-based thinning, permissions, invalid settings. The compose file passes `docker compose config`. Not yet tested: building and running the image, and real browsers under Docker Desktop. Do a trial run before relying on it: back up, copy out, restore, check.
