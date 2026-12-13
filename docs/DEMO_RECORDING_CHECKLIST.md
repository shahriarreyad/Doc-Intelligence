# Demo recording checklist

Work through this list before you record [DEMO_RECORDING_GUIDE.md](DEMO_RECORDING_GUIDE.md).

The demo runs against a **separate database** (`documind_demo`) and a **separate file volume** (`demo_storage`). Your normal `documind` database and its uploads are never touched, and resetting the demo cannot delete them.

## 1. Environment (10 minutes before)

- [ ] Docker Desktop is running (`docker info` answers).
- [ ] The base services are up: `docker compose up -d db redis`.
- [ ] No other app is using ports 3000 or 8001. The other project's ports, 8000 and 8080, can stay as they are.

## 2. Start a clean demo environment

The commands below run from the repository root in **Git Bash**.

```sh
sh scripts/reset_demo_db.sh
```

This script:
1. stops api and worker;
2. drops and recreates `documind_demo` only;
3. empties the demo file volume;
4. starts api, worker and frontend on the demo database;
5. waits until `http://localhost:8001/readyz` answers.

<details><summary>PowerShell equivalent</summary>

```powershell
$demo = @("-f", "docker-compose.yml", "-f", "docker-compose.demo.yml")
docker compose @demo stop api worker
docker compose exec -T db dropdb -U documind --if-exists documind_demo
docker compose exec -T db createdb -U documind documind_demo
docker compose @demo rm -f api worker
docker volume rm -f docintelligence_demo_storage
docker compose @demo up -d api worker frontend
curl.exe -s http://localhost:8001/readyz
```
</details>

- [ ] `curl -s http://localhost:8001/readyz` returns `"status":"ready"`.

## 3. Seed the background documents (off camera)

```sh
DEMO_PASSWORD="$(grep '^BOOTSTRAP_ADMIN_PASSWORD=' .env | cut -d= -f2-)" python scripts/demo_dry_run.py --seed
```

This uploads `sample_receipt.png`, `sample_receipt.tiff`, `sample_financial_data.csv` and `sample_invoice_inconsistent.pdf`, then stops.

- [ ] The script reports 4 documents processed.
- [ ] The dashboard shows 4 documents: 3 processed, 1 needs review.

> To rehearse the **whole** flow automatically, run the script without `--seed`. It uploads every sample, runs the comparisons and the correction, and writes `demo-assets/verified_results.json`. Reset again (step 2) before you record, because the live uploads must be new.

## 4. Browser

- [ ] Open http://localhost:3000 and log in as `admin@documind.local` with the local admin password **before** recording. Never show `.env` or a terminal that prints it.
- [ ] Use a private or clean browser profile: no bookmarks bar, no extensions, no personal tabs.
- [ ] Window at 1920×1080, browser zoom 100% (or 110% if text looks small in the recording).
- [ ] Open these tabs in order: Dashboard, Upload, Verification.
- [ ] Have the `demo-assets/` folder open in File Explorer, so you can drag files onto the drop zone.

## 5. Recording setup

- [ ] Windows notifications off (Focus / Do not disturb); close chat and email apps.
- [ ] Microphone level checked; quiet room.
- [ ] The recorder captures only the browser window (or the full screen with nothing private visible).
- [ ] Do one full rehearsal using the guide's timings, then reset and re-seed (steps 2–3).

## 6. While recording

- [ ] Wait for each upload to show Completed or Needs review before you click into it (about 2 seconds each).
- [ ] If something goes wrong, use the fallback written in that scene of the guide. Don't improvise features that aren't in it.
- [ ] Don't claim the search is "true semantic" or that an LLM was used: neither is true for this setup.

## 7. Afterwards

- [ ] Watch the whole recording: every value shown should match `docs/SAMPLE_DATA_GUIDE.md`.
- [ ] Check that no password, `.env`, API key or personal data appears on screen.
- [ ] Switch back to your normal database:

```sh
docker compose up -d api worker
```

(The demo database stays until the next reset. It is harmless to leave.)

## Hosted fallback

If the local stack is unavailable, the free hosted demo is at https://documind-frontend-lxyj.onrender.com. Use it only as a fallback:
- It sleeps after 15 idle minutes, and the first request then takes about a minute.
- With 0.1 CPU, a receipt image takes about a minute to process (a digital PDF takes about 12 s).

Open it a few minutes in advance and keep it awake. Expect it to contain whatever was uploaded there earlier, not the clean seeded state.
