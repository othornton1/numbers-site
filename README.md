# numbers-site

Weekly statistics tracking for the California Sacramento mission. Areas submit a Google Form weekly;
results land in PostgreSQL; zone leaders validate, correct and submit them through the **Zone Leader Portal**.

## Status
Frontend only (static HTML/CSS/JS, no build step) running against **template data** in the browser.
Backend hooks are defined in `public/js/api.js` and documented in `docs/API.md`.

## Run the frontend
```
python3 -m http.server 8000 -d public     # then open http://localhost:8000
```
The portal (`/portal/`) starts in `mock` mode (`public/js/config.js`): data is generated in `localStorage`
(including the sample Google Form payload run through the same transform the backend will use).
"Reset demo data" in the portal restores it. Set `mode: 'http'` when the API exists.

## Using the portal
Click a cell and type; arrows/Enter move around. Right-click a cell (or Shift+F10) for the calculated monthly, ward history and fill options.
Blank cells are errors; OD is a snapshot stat (monthly = value at end of period, not a sum).

## Layout
```
public/index.html          simple landing page
public/portal/index.html   zone leader portal
public/css/styles.css
public/js/config.js        mode, week start, metric list + form question-id mapping
public/js/util.js          date helpers
public/js/icons.js         inline SVG icon set
public/js/transform.js     form payload -> portal entry
public/js/validation.js    all validation rules (pure functions)
public/js/api.js           mock adapter + HTTP adapter (backend hooks)
public/js/mock-data.js     template zones/areas/wards and sample payload (placeholders, not real)
public/js/portal.js        portal UI
docs/API.md                REST contract the frontend expects
TODO.md                    roadmap
```
Real zone/stake structure and zone-leader emails must stay **out of the repo** (see `.gitignore`).
