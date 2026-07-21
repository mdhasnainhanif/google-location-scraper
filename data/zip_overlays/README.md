# ZIP micro-targeting overlays

Google Maps county searches often stop around ~120 listings.
For dense counties we search by ZIP instead (same approach that made AZ large-scale).

## Files

| File | Purpose |
|------|---------|
| `{ST}_exclude_counties.txt` | County names skipped (covered by ZIPs), e.g. `Denver County` |
| `{ST}_zips.txt` | 5-digit ZIPs (one per line) |
| `{ST}_full_queries.txt` | Optional full hand-curated query list (replaces generated file) |

## Rebuild (recommended)

```powershell
cd "C:\Users\wajiz.pk\OneDrive\Desktop\hasnain\scraper\google-maps-scraper"

# 1) Build ZIP overlays for dense counties (uses data/zip_county_geo.csv)
python build_zip_overlays.py

# 2) Regenerate query .txt files (pharmacies + drug store terms)
#    --keep-existing = safe while another state scrape is running
python generate_usa_pharmacy_queries.py --keep-existing

# 3) Force re-scrape thin states
.\scrape_force_states.ps1 -States AK,CO,CT,DE
```

Arizona keeps `AZ_full_queries.txt` (curated); builder will not overwrite it.

Query generator expands every location with:
- `pharmacies in ...`
- `drug store in ...`

Then `postprocess_pharmacies.py` dedupes by Place ID and keeps Pharmacy / Drug store.
