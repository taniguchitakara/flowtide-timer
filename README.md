# Flowtide Timer

A Pomodoro-style focus timer in a single web page, with a Mac app wrapper.

- Focus, short-break and long-break sessions with a countdown ring, chime and keyboard shortcuts (Space, R, S).
- The break starts by itself after focus, and the next focus session starts by itself after a break (both can be turned off in Settings).
- Settings, blocked-app list and daily stats are saved (in the browser, or in a file on disk in the Mac app).
- Logs each focus session (task, minutes, completed or not, end time) to a Notion database.
- Mac app only: hides or quits apps you choose while a focus session is counting down.

## Use it in a browser

Open `web/index.html`. Everything except Notion logging and app blocking works offline (two fonts load from Google Fonts when online).

## Mac app

```sh
./build-mac-app.sh        # builds ~/Applications/Flowtide Timer.app
```

The app starts `mac-app/helper.py` (Python 3, standard library only, listens on `127.0.0.1:47831` only). The helper

- serves the page and keeps your settings in `~/Library/Application Support/Flowtide Timer/`,
- hides or quits the apps you selected during focus sessions (macOS asks once for permission to control "System Events"),
- logs to Notion using **your own** integration key, stored in `~/Library/Application Support/Flowtide Timer/notion-token` with owner-only permissions. The page never reads the key back.

Blocking switches off when the session ends, is paused or reset, when the window closes, or after a few minutes without a heartbeat. The browser that shows the timer cannot be blocked.

## Notion setup

1. Create a database with these properties: `Task` (title), `Type` (select with `Focus`, `Short break`, `Long break`), `Minutes` (number), `Ended` (date), `Completed` (checkbox).
2. Put its ID in `NOTION_DB` in `mac-app/helper.py` (with dashes) and `NOTION_DS` in `web/index.html`.
3. Create an integration at <https://www.notion.so/profile/integrations>, connect it to the database (••• → Connections), and paste its secret into Settings → Notion in the app.

The `NOTION_DB` and `NOTION_DS` values in this repo point at the author's own private database; replace them with yours.

## Security notes

The helper rejects requests whose `Host` or `Origin` is not its own loopback address, accepts only installed app names, and only talks to the configured Notion database. Never commit your Notion key.

## Native window (no Chrome or Safari)

Run once in Terminal (needs `xcode-select --install` if `swiftc` is missing):

    bash "$HOME/Applications/Flowtide Timer.app/Contents/Resources/build-native.sh"

This compiles `mac-app/native/FlowtideTimer.swift` into the app, so Flowtide Timer opens in its own window with its own Dock icon. View → Keep on Top (⇧⌘T) pins the window above others.

## Languages

English, Japanese and German, under Settings → Language. To add one, add a column to `WORDS` and its code to `LANGS` in `web/index.html`, plus an option in the `cfgLang` menu.
