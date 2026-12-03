# llama-webui-backup

[English](README.md) · **Deutsch**

Automatische, lokale Sicherung der Chats aus der **llama.cpp-WebUI** - in einem abgeschotteten Container.

Die WebUI von `llama-server` speichert die Chats nicht auf dem Server, sondern nur in der IndexedDB des Browsers, getrennt für jede Adresse und jedes Browser-Profil. Browserdaten gelöscht, Profil zurückgesetzt oder Port gewechselt, und sie sind weg.

Der Wächter kopiert die IndexedDB der WebUI bei jeder Änderung in ein Docker-Volume. Alles bleibt auf dem eigenen Rechner: kein Netz, keine Cloud.

## Was er tut

- sichert nach 30 Sekunden ohne Änderung, und nur wenn sich etwas geändert hat
- erkennt, wenn die Daten stark schrumpfen oder verschwinden, und hebt die letzte gute Sicherung dauerhaft auf (`…_keep.zip`)
- dünnt klug aus: alles aus den letzten 2 Stunden, pro Sitzung die letzte Sicherung und eine pro Stunde für 90 Tage, danach eine pro Monat
- funktioniert mit Edge, Chrome und anderen Chromium-Browsern (LevelDB und der neuere SQLite-Speicher) sowie Firefox

## Benötigt Docker - mit Absicht

Kein Netz, nur lesender Zugriff auf den Browser, kein root, nichts wird in Ordner des Hosts geschrieben: Das gilt nur, weil Docker es erzwingt, und jeder kann es in der compose nachlesen. Eine Variante für den Host gibt es nicht. Umbauen lässt sich das Skript - zu empfehlen ist es nicht.

## Schnellstart

1. Das Volume für die Sicherungen einmalig anlegen:
   ```
   docker volume create llama-webui-backups
   ```
2. In [`docker/compose.example.yml`](docker/compose.example.yml) den Port (`LLAMA_PORT`) und den IndexedDB-Ordner des Browsers eintragen.
3. Starten und ins Log schauen:
   ```
   docker compose -f docker/compose.example.yml up -d --build
   docker compose -f docker/compose.example.yml logs -f
   ```
   Dort sollte `[*] Watching …` erscheinen und kurz danach die erste Sicherung.

Für den Betrieb im eigenen Stack: [Adding it to your own docker-compose.yml](docs/GUIDE.md#adding-it-to-your-own-docker-composeyml).

## Eine Sicherung herausholen

```
docker compose -f docker/compose.example.yml cp webui-backup:/backups D:\Sicherung\llama-webui
```

Wiederherstellen heißt: Browser schließen, den WebUI-Ordner umbenennen, die Sicherung an seine Stelle entpacken. Schritt für Schritt: [Restore](docs/GUIDE.md#restore).

## Sicherheit auf einen Blick

- Container ohne Netz, Sonderrechte und root, schreibgeschütztes Dateisystem
- der Browser-Ordner ist nur lesend eingehängt, der Docker-Socket gar nicht
- Abhängigkeiten mit Prüfsummen festgelegt
- Hinweis: Der Container *sieht* die IndexedDB aller Websites des Profils, kann aber nichts wegschicken und kopiert nur die Ordner der WebUI
- Sicherungen sind Klartext: Kopien lokal halten (externe Platte, NAS), nicht in der Cloud

Details: [Security](docs/GUIDE.md#security).

## Dokumentation

[docs/GUIDE.md](docs/GUIDE.md) (Englisch) - Funktionsweise, Einstellungen, Ordner je Browser und System, Wiederherstellen, JSON-Export, Sicherheit, Grenzen.

## Stand

Getestet unter Linux mit nachgebauten Browser-Ordnern. Noch nicht getestet mit echten Browsern unter Docker Desktop - vor dem ersten echten Einsatz einen Probelauf machen (sichern, herauskopieren, wiederherstellen, prüfen).

## Lizenz

[MIT](LICENSE)
