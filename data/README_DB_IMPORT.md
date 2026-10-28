# Data import (archived exports)

The `data/pharmacy/`, `data/police/`, and `data/volunteer/` folders contain **completed historical CSV exports** (not used by the scraper code anymore).

## SQLite

- `data/all_datasets.db` — combined archive DB (if present)

## Generic import shape

CSV columns match Google Maps scraper output, e.g.:

`state`, `input_id`, `link`, `title`, `category`, `address`, `phone`, `website`, `place_id`, `cid`, `latitude`, `longitude`, `review_count`, `review_rating`, `status`

Use your database’s CSV import or `python db_store.py import-csv` against `gmaps-output/datasets.db` for new pipeline runs.
