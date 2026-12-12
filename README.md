# SAMIR LIKE BOT — Flask + Termux

This is the **Likes Bot** project. It uses the Info Bot's hosting pattern (`Flask` listening on `0.0.0.0`) only as a reference. It does not include or run the Info Bot.

## What it does
- Hosts the dashboard and API together on port `5004`.
- Prints your phone's Wi-Fi/LAN IP and the exact Chrome URL; copies it if Termux:API clipboard support is installed.
- Admin login (`SAMIR` by default), create/disable user accounts, per-user UID lists and send history.
- Add/remove UIDs, search saved UIDs by full or partial UID, send one UID manually, or send all saved UIDs.
- Sends UIDs sequentially with a 10-second pause between them.
- Imports comma-separated UIDs from `accounts.txt` into the owner's account list on first start. Dashboard additions/removals for the owner are also written back to `accounts.txt`, so the text file stays current for future restarts.
- Starts one automatic batch at server startup (after importing `accounts.txt`), then repeats 20 hours after the previous batch completes. The first startup can therefore call the likes API immediately for every imported UID.
- Displays `LikesGivenByAPI`, `LikesafterCommand`, `LikesbeforeCommand`, `UID`, `PlayerRegion`, `PlayerNickname`, `status`, and any API error.

## Run on Android (Termux)

1. Extract this ZIP into your Download folder, for example `Download/AUTO/samir_like_bot_termux/`.
2. In Termux, grant storage access if you need to access Downloads:

   ```bash
   termux-setup-storage
   ```

3. Enter the extracted project folder. Termux's shared-storage shortcut is usually:

   ```bash
   cd ~/storage/downloads/AUTO/samir_like_bot_termux
   ```

   If you extracted it directly into `Download`, adjust the folder name accordingly.

4. Run the launcher once:

   ```bash
   bash start-termux.sh
   ```

   It installs Flask, creates `.env` from `.env.example`, and stops so you can set your admin password.

5. Edit `.env` and set a strong `ADMIN_PASSWORD` and a long random `SESSION_SECRET`. For example:

   ```bash
   nano .env
   ```

   Save, then run:

   ```bash
   bash start-termux.sh
   ```

6. The terminal prints a URL such as `http://192.168.1.5:5004/`. Open that exact URL in Chrome on the same phone. If opening from another device, it must be on the same Wi-Fi network.

7. Log in with username `SAMIR` and the password you placed in `.env`. Keep Termux open; closing it stops the server and scheduler. Press `CTRL+C` to stop it.

Optional clipboard support: install the Termux:API app and run `pkg install termux-api`; the launcher will then try to copy the URL automatically.

## Add UIDs

You can add UIDs from the dashboard, or place them in `accounts.txt` separated by commas, for example:

```text
3180550250,2401753719,1696963541
```

The file is imported into the owner's account list on first startup after `.env` has a configured admin password. When you add or remove UIDs from the SAMIR owner dashboard, `accounts.txt` is automatically updated too. The database (`likes_bot.db`) also retains the accounts and is the primary persistent store. Back up both files. To force a fresh import later, stop the app, delete `likes_bot.db`, and restart (this also deletes local users and send history).

## API endpoints

- `GET /api/health` — server health check
- `POST /api/login` — dashboard login
- `GET /api/me` — current user's accounts and results (login required)
- `POST /api/accounts/add` — add UID (login required)
- `POST /api/accounts/remove` — remove UID (login required)
- `GET /api/accounts/search?uid=<digits>` — search saved UIDs by full or partial UID (login required)
- `POST /api/send` — send likes to one UID (login required)
- `POST /api/run-now` — send all saved UIDs (login required)
- `POST /api/logout` — logout
- Admin-only: `GET /api/admin/users`, `POST /api/admin/users/create`, `POST /api/admin/users/toggle`

## Important

- This is LAN hosting, not public internet hosting. For public access, deploy behind a properly secured production server/VPS with HTTPS; do not expose the Flask development server directly to the internet.
- The automatic schedule runs only while Termux and this process remain alive. Android battery optimization may stop background processes; disable battery optimization for Termux if needed.
- Keep `.env` and `likes_bot.db` private. Never upload `.env` or share your admin password/session secret.
- The API endpoint/key are configurable with `LIKE_API_BASE` and `LIKE_API_KEY` in `.env`. Only use the likes API in ways permitted by the game and service provider.


## Vercel deployment (dashboard/API routing fix)

This ZIP adds `vercel.json` and `api/index.py` so Vercel forwards dashboard requests to the Flask app. In Vercel, set the project Root Directory to `AUTO` (if the repository contains the AUTO folder), then add these Environment Variables:

- `ADMIN_USERNAME` = `SAMIR`
- `ADMIN_PASSWORD` = a strong password you choose
- `SESSION_SECRET` = a long random secret (keep it private)
- `ADMIN_UID` = your admin UID
- `LIKE_API_BASE` = `https://www.silent-codex-api.shop`
- `LIKE_API_KEY` = your API key

Redeploy after adding the variables. Do not upload a real `.env` file or share secrets.

**Important Vercel limitation:** Vercel Functions are serverless. This project currently uses SQLite and an in-process 20-hour background thread; `/tmp` storage is temporary and the thread is not kept alive between invocations. Therefore this Vercel patch fixes API routing/login integration, but does NOT make account data durable or the 20-hour scheduler reliable on Vercel. For production, move SQLite data to a persistent database (such as managed Postgres) and run scheduled sends using a supported scheduled job/always-on worker. The Termux deployment continues to use the local SQLite database and scheduler.

## Vercel deployment notes (important)

- The account-add route does not attempt to write `accounts.txt` on Vercel; the deployment filesystem is read-only.
- The server enforces a maximum of 5 saved UIDs for each normal user. Admin accounts are exempt.
- Sending likes updates the saved result for each UID; it does not clear the saved UID list. A UID is removed only through the Remove action.
- Set `SESSION_SECRET` to a long random secret in Vercel Project Settings → Environment Variables, then redeploy.
- **Persistent storage is still required for reliable production data retention.** This build uses SQLite under `/tmp` on Vercel, which is temporary and may be reset or isolated between serverless instances. Connect a persistent database before relying on saved users, UIDs, or sending history.
- Vercel serverless functions do not run the in-process 20-hour background thread. A separately hosted worker or a scheduled endpoint backed by persistent storage is required for reliable automatic sending.
