# llama-webui-backup

**English** · [Deutsch](README_DE.md)

Automatic, local backups of your **llama.cpp WebUI** chats - in a locked-down container.

The WebUI of `llama-server` does not keep your chats on the server. They live only in the browser's IndexedDB, separately for every address and every browser profile. Clear your browser data, reset a profile or switch ports, and they are gone.

This watcher copies the WebUI's IndexedDB into a Docker volume whenever the chats change. Everything stays on your machine: no network, no cloud.

## What it does

- backs up after 30 seconds without changes, and only if something changed
- detects when the data shrinks sharply or disappears, and keeps the last good backup permanently (`…_keep.zip`)
- thins out smartly: everything from the last 2 hours, per session the last backup and one per hour for 90 days, then one per month
- works with Edge, Chrome and other Chromium browsers (LevelDB and the newer SQLite storage) and Firefox

## Requires Docker - on purpose

No network, read-only access to the browser, no root, nothing written to host folders: these properties only hold because Docker enforces them, and anyone can check them in the compose file. There is no host variant. You can adapt the script yourself - it is not recommended.

## Quick start

1. Create the backup volume once:
   ```
   docker volume create llama-webui-backups
   ```
2. In [`docker/compose.example.yml`](docker/compose.example.yml), set your port (`LLAMA_PORT`) and your browser's IndexedDB folder.
3. Start and check the log:
   ```
   docker compose -f docker/compose.example.yml up -d --build
   docker compose -f docker/compose.example.yml logs -f
   ```
   You should see `[*] Watching …` and shortly after that the first backup.

To run it as part of your own stack, see [Adding it to your own docker-compose.yml](docs/GUIDE.md#adding-it-to-your-own-docker-composeyml).

## Getting a backup out

```
docker compose -f docker/compose.example.yml cp webui-backup:/backups D:\Backup\llama-webui
```

Restoring means: close the browser, rename the WebUI folder, unzip the backup in its place. Step by step: [Restore](docs/GUIDE.md#restore).

## Security at a glance

- container without network, capabilities or root, read-only file system
- the browser folder is mounted read-only; the Docker socket is not mounted
- dependencies pinned with hashes
- note: the container can *see* the IndexedDB of all websites in the profile, but can send nothing anywhere and copies only the WebUI's folders
- backups are plaintext: keep copies local (external drive, NAS), not in the cloud

Details: [Security](docs/GUIDE.md#security).

## Documentation

[docs/GUIDE.md](docs/GUIDE.md) - how it works, configuration, folders per browser and OS, restore, JSON export, security, limitations.

## Status

Tested on Linux with simulated browser folders. Not yet tested with real browsers under Docker Desktop - do a trial run (back up, copy out, restore, check) before relying on it.

## License

[MIT](LICENSE)
