# SAMIR LIKE BOT — Neon/Vercel update

## What changed
- Vercel uses Neon PostgreSQL whenever `DATABASE_URL` is configured.
- Local/Termux use continues to use SQLite.
- On the first Neon startup, the bundled `likes_bot.db` is imported once.
  This preserves the existing SAMIR user record, saved accounts, and result cards.
- The migration is protected by a PostgreSQL advisory lock and a migration marker.
- Existing dashboard routes and frontend are preserved.

## Vercel environment variable
Set `DATABASE_URL` to the Neon pooled PostgreSQL connection string.
Environment: Production.
Do not commit the connection string to GitHub.

## Deploy
1. Upload/commit all files in this folder to the GitHub repository connected to Vercel.
2. Confirm `DATABASE_URL` is set for Production in the Vercel project.
3. Redeploy from Vercel.
4. Open `/api/health`; it should report `database: postgresql`.
5. Log in with the existing admin credentials and check the account/result cards.

The first request may take slightly longer because it creates the PostgreSQL tables and imports the bundled SQLite data.
