# Supplier Quality Management (Streamlit)

Python/Streamlit rewrite of the static HTML dashboard.

## Run (Windows)
1. Install Python 3.10+ (tick "Add to PATH").
2. Double-click `run_app.bat`  (or: `pip install -r requirements.txt` then `streamlit run app.py`).
3. Browser opens at http://localhost:8501

## Layout
- `sqm/ui.py`, `sqm/style.css` – look of the approved HTML dashboard (cards, KPI tiles, tables, charts)
- `app.py` – Streamlit UI (Overview, Quality Performance, SCAR, Issue Tracking, Supplier Detail, AI Insights, Reports, Data & Settings)
- `sqm/core.py` – schema, import validation, filters, KPI, scorecard, alerts, rule-based insights (pure Python)
- `sqm/reports.py` – weekly / monthly / quarterly reports
- `sqm/excel_io.py` – Excel import (+ photos on the Defects sheet), template, Excel/PDF export
- `sqm/store.py` – saves real data to `data/sqm_data.json` (sample data and photos are never saved)
- `tests/test_core.py` – `python tests/test_core.py`; `python tests/smoke_app.py` runs every page in the real Streamlit test runner

## Rules kept from the HTML version
App starts empty; sample data only by explicit button and always labelled SAMPLE DATA; no invented data; FACT / HYPOTHESIS / RECOMMENDATION separated; CAUTION on small samples;
proposed owner/date are "Proposed: needs SQE review and approval"; nothing is sent or approved automatically; no AI service – rules only.

## Notes
- Defect photos: put the picture on the same row of the Defects sheet; kept for the current session only.
- Streamlit >= 1.58 is needed (clickable HTML tables and exports built on click).
