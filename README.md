# late-night-food-map

A production-style FastAPI and vanilla JavaScript portfolio project for finding food places that are still open late at night. The app focuses on one practical question:

**Where can I still eat right now, or after 11 PM, inside a user-defined area?**

Normal Google Maps searches can vary based on viewport, ranking behavior, search phrasing, device context, and the user's current map position. This app makes the search inputs explicit: center coordinates, radius, place type, query date/time, and coverage mode.

## Features

- Choose a map center from browser location, typed coordinates, dragging the center marker, or clicking the map.
- Choose a search radius and supported place type.
- Use late-night presets: `Now`, `23:00`, `00:00`, `00:30`, and `01:00`.
- Use a custom time with an explicit query date.
- Search with either a single center or five-point coverage.
- Query Google Places Nearby Search and fetch Place Details for opening-hours data.
- Filter candidates to places considered open at the requested date/time.
- Show late-night result metadata:
  - `open_after_23`
  - `open_after_midnight`
  - `minutes_until_close`
- Render open places as Google Maps markers and clickable result cards.
- Log searches to SQLite and cache Place Details responses.
- Unit-tested opening-hours, after-midnight, late-night flag, and coverage deduplication logic.

## Architecture

```text
Browser
  |
  |  POST /api/search
  v
FastAPI routes
  |
  v
SearchService
  |-- GooglePlacesClient -> Google Places Nearby Search
  |-- coverage mode -----> single center or five-point search
  |-- CacheService -------> SQLite place_details_cache
  |-- opening_hours ------> current/regular hours filtering
  v
SQLite searches log
```

The frontend loads a browser-restricted Google Maps JavaScript API key through `/api/config`. The backend uses a separate Places API key for Google Places web-service requests. The legacy `GOOGLE_MAPS_API_KEY` variable is still supported as a local-development fallback, but separate keys are recommended so Google Cloud restrictions match each caller.

For `time_mode = "now"`, the app prefers current opening-hours data when Google provides it. For preset and custom times, it evaluates regular opening-hours periods against the selected date and supplied timezone.

## Coverage Mode

The app supports two coverage modes:

- `single_center`: runs one Nearby Search using the selected center and radius.
- `five_point`: runs Nearby Search for the center plus north, south, east, and west offset points.

Five-point coverage is a simple first pass at the original coverage problem: a single map search can miss places because Google's returned candidates are affected by ranking and search context. Offset searches use half the selected radius as the offset distance and use the remaining radius for each offset search, then deduplicate candidates by `place_id`. This creates overlapping search circles so the app can sample nearby areas around the selected center and reduce missed places near ranking or boundary effects.

This is not a polygon search or exhaustive tiling engine. It is intentionally small and easy to understand.

## Late-Night Semantics

Preset and custom searches use the selected date plus the browser timezone sent by the frontend. A custom `00:30` search is evaluated as `00:30` on the selected date.

Result badges are calculated around a late-night window:

- If the query time is before `05:00`, the window is treated as the previous evening through the selected after-midnight time.
- Otherwise, the window starts at `23:00` on the selected date and crosses into the next day.
- `open_after_23` means the place is open at or after the window's 23:00 checkpoint.
- `open_after_midnight` means the place is open at the window's midnight checkpoint, or the query itself is after midnight and the place is open.

Timezone handling is deliberately simple. The frontend sends the browser timezone. If you search an area in another timezone, choose the date/time carefully or call the API directly with the desired IANA timezone.

## Project Structure

```text
app/
  main.py
  config.py
  schemas.py
  api/routes.py
  services/places_api.py
  services/opening_hours.py
  services/cache_service.py
  services/search_service.py
  db/sqlite.py
  db/models.py
  utils/logger.py
frontend/
  index.html
  style.css
  app.js
tests/
  test_opening_hours.py
  test_search_service.py
```

## SQLite Schema

```sql
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    center_lat REAL NOT NULL,
    center_lng REAL NOT NULL,
    radius_meters INTEGER NOT NULL,
    place_type TEXT NOT NULL,
    time_mode TEXT NOT NULL,
    query_time TEXT,
    query_date TEXT,
    timezone TEXT,
    coverage_mode TEXT NOT NULL DEFAULT 'single_center',
    candidate_count INTEGER NOT NULL,
    raw_candidate_count INTEGER NOT NULL DEFAULT 0,
    deduped_candidate_count INTEGER NOT NULL DEFAULT 0,
    open_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS place_details_cache (
    place_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
```
1;1;1
## Local Setup

1. Create and activate a virtual environment.

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

   On Windows PowerShell:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies.

   ```bash
   pip install -r requirements.txt
   ```

3. Create environment variables.

   ```bash
   cp .env.example .env
   ```

   Recommended local setup:

   ```env
   GOOGLE_MAPS_BROWSER_API_KEY=your_browser_key_for_maps_javascript_api
   GOOGLE_PLACES_API_KEY=your_server_key_for_places_api_new
   ```

   The browser key is returned to the frontend and should be restricted for website usage. The Places key is used only by the FastAPI backend.

   For quick local experiments, the app still accepts a single fallback key:

   ```env
   GOOGLE_MAPS_API_KEY=your_single_dev_key
   ```

## Google Cloud Setup

Create or use a Google Cloud project with billing enabled, then enable:

- Maps JavaScript API
- Places API (New)

Use two API keys for clean restrictions:

1. Browser key for the map

   - Environment variable: `GOOGLE_MAPS_BROWSER_API_KEY`
   - Application restrictions: `Websites`
   - Allowed referrers:

     ```text
     http://localhost:8000/*
     http://127.0.0.1:8000/*
     ```

   - API restrictions:
     - Maps JavaScript API

2. Server key for Places

   - Environment variable: `GOOGLE_PLACES_API_KEY`
   - Application restrictions:
     - local development: `None`
     - production: server IP restriction when possible
   - API restrictions:
     - Places API (New)

If the map does not load, check the browser console for Google Maps errors such as `ApiNotActivatedMapError`, `BillingNotEnabledMapError`, `ApiTargetBlockedMapError`, or `RefererNotAllowedMapError`.

4. Run the app.

   ```bash
   uvicorn app.main:app --reload
   ```

5. Open `http://127.0.0.1:8000`.

## API Example

```bash
curl -X POST http://127.0.0.1:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "center_lat": 40.73061,
    "center_lng": -73.935242,
    "radius_meters": 1500,
    "place_type": "restaurant",
    "time_mode": "custom",
    "query_time": "23:30",
    "query_date": "2026-04-20",
    "timezone": "America/New_York",
    "coverage_mode": "five_point"
  }'
```

Response shape:

```json
{
  "raw_candidate_count": 31,
  "deduped_candidate_count": 18,
  "open_count": 5,
  "searched_at": "2026-04-20T16:10:00.000000+00:00",
  "center_lat": 40.73061,
  "center_lng": -73.935242,
  "radius_meters": 1500,
  "place_type": "restaurant",
  "time_mode": "custom",
  "query_time": "23:30",
  "query_date": "2026-04-20",
  "timezone": "America/New_York",
  "coverage_mode": "five_point",
  "results": [
    {
      "place_id": "ChIJ...",
      "name": "Example Noodles",
      "address": "123 Example St",
      "place_type": "restaurant",
      "open_status": "open",
      "closing_time": "Tue 02:00",
      "closing_time_iso": "2026-04-21T02:00:00-04:00",
      "minutes_until_close": 150,
      "open_after_23": true,
      "open_after_midnight": true,
      "distance_meters": 312,
      "lat": 40.731,
      "lng": -73.934,
      "google_maps_uri": "https://maps.google.com/...",
      "types": ["restaurant", "food", "point_of_interest"]
    }
  ]
}
```

## Development

Run tests:

```bash
pytest
```

Run linting and formatting checks:

```bash
ruff check .
black --check .
```

Format code:

```bash
black .
ruff check . --fix
```

## Limitations

- Coverage mode improves candidate discovery, but it still depends on Google Places Nearby Search and its candidate limits.
- Five-point coverage is not exhaustive. For large or dense areas, a real production system would need a more deliberate tiling strategy.
- Places without usable opening-hours data are excluded because the app cannot verify that they are open.
- Custom-time filtering uses regular opening hours. `Now` can use current opening-hours data when Google provides it.
- The browser timezone may not match the searched location's timezone.
- Use separate browser and server API keys in production. The single-key fallback is only for local convenience.
- The app does not rank by ratings, reviews, popularity, or recommendations. It stays focused on controlled late-night open-status search.
