# Overlap: Bucket List Match

Two people each write a private bucket list. Overlap reveals only the dreams they share (even when worded differently), then turns each match into a do-it-together plan with progress tracking.

## Run it in VS Code

1. Install Python 3.9 or newer (check with `python --version`).
2. Open this folder in VS Code (File > Open Folder).
3. Open the terminal (Ctrl + `) and run:

   ```
   python server.py
   ```

4. Open http://localhost:8000

No `pip install` or `npm install` is needed. The backend uses only the Python standard library and SQLite. The database file `overlap.db` is created automatically on first run.

To test with two people on one computer, use two different browsers (or one normal and one private window).

## How to use it

1. Person 1 enters a name and taps **Create our room**. They get a six-letter code.
2. Person 2 enters their own name and the code under **Join your partner**.
3. Each person adds dreams on **My list**. Your partner cannot see your unmatched dreams.
4. **Matches** shows the dreams you share, including similar wording. Tap **Plan it together** to start a plan.
5. In a plan, tick steps, add your own, set a date and budget, and write notes. Both of you see the same plan.
6. **Progress** shows overall completion and every plan.

Signing back in on another device: use **Join your partner** with the same name and code.

## Project structure

```
overlap/
  server.py          backend: API, matching, plans, progress, static file server
  static/
    index.html       page markup
    style.css        design (light and dark themes, responsive)
    app.js           frontend logic
  overlap.db         created on first run (SQLite)
```

## API (all JSON)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | /api/rooms | Create a room `{name}` |
| POST | /api/join | Join or sign back in `{name, code}` |
| GET | /api/state | Everything the app needs: items, matches, progress |
| POST | /api/items | Add a dream `{text, category}` |
| DELETE | /api/items/:id | Remove one of your dreams |
| POST | /api/plans | Start a plan for a match `{mine_id, theirs_id}` |
| GET | /api/plans/:id | Read a plan |
| PUT | /api/plans/:id | Save steps, date, budget, notes |

Requests after sign-in send `Authorization: Bearer <token>`.

## How matching works

Each dream is lowercased, stripped of filler words, and reduced to word stems. Known synonyms and places are grouped (for example Tokyo and Japan, hiking and trekking, lessons and learn). Two dreams count as a match when enough of their words line up, and small typos are tolerated. Matches are one-to-one, and once a plan exists the pair stays locked.

Tune it in `server.py`: `MATCH_MIN`, `GROUPS` and `PHRASES`.

## Deploying

### Vercel

1. Import this repository into Vercel.
2. Create or connect a PostgreSQL database (for example, through the Neon integration in the Vercel Marketplace).
3. Add its pooled connection URL as `DATABASE_URL` in the Vercel project's environment variables for the environments you use, then redeploy.

Vercel uses serverless functions, so the local SQLite database is not persistent there. The app uses PostgreSQL when `DATABASE_URL` (or `POSTGRES_URL`) is set. Do not deploy the API without configuring one.

### Other Python hosts

Any host that runs Python works (Render, Railway, a VPS).

- Set `HOST=0.0.0.0` and `PORT` as the host requires.
- Set `OVERLAP_DB` to a path on persistent storage so data survives restarts.
- Put it behind HTTPS (most hosts do this for you).

## Notes

- The room code is the shared secret. Anyone with the code and the partner's name can sign in as them, so share it privately.
- There are no passwords or emails. This keeps the project small. Add accounts if you need them.
