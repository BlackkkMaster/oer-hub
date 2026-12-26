# AGENTS.md — OER Hub

## Domain

- The catalog contains `Discipline`, `Material`, `MaterialVersion`, and `Tag`. There is no `Course`, `Semester`, or `Release` model.
- Discipline has a name, description, publication state, and slug. Do not add a discipline code field.
- One discipline represents one department subject. Do not create a separate entry per teacher or semester.
- `Material.discipline` is required. `Material.semester` is an optional positive integer from 1 to 99. Teachers can enter a new number when uploading; no semester catalog or seed data is required.
- Materials without a semester appear under “Общие материалы”. The discipline detail page displays a tree by semester, then optional folder, then material.
- Sort folders and materials in the discipline tree naturally: numeric parts of names are numbers, so “Лекция 2” precedes “Лекция 10”.
- A folder controls the Git path and tree. The material upload form accepts an existing folder or a new name. Tags are optional cross-folder topic labels.
- Store extracted PDF, DOCX, and text content in `Material.search_text` for search. PostgreSQL uses Russian full-text search; SQLite indexes Russian stems in `Material.search_terms`, so inflected forms match. For scans without a text layer run ocr_scans separately with Tesseract rus+eng and Poppler. Avoid synchronous OCR on upload.
- PDFs open in a browser tab through the latest, preview, and historical version URLs. Do not embed PDF previews in the material page. Add `?download=1` to a file URL to force a download.
- Show a material's permanent latest-version URL in a read-only field with a one-click copy button; keep it easy to select manually if browser clipboard access fails.
- On the discipline page, show the Git repository web URL in a read-only field with copy and open controls. Reuse the material link copying behavior and icon.
- In the version history, show both creation and record modification timestamps. Each version has a copy button for its own permanent `/v/<version>/` URL; copy an absolute URL and offer manual copying when clipboard access fails.
- A Git repository belongs to the discipline. Upload paths start with `semN/` or `common/`; the optional material folder follows that prefix. Git push imports infer the semester from `semN`.
- Enable Gitea's LFS server in Docker. Manage a `.gitattributes` block in every discipline repository: binary and unknown file types use Git LFS; known text formats (including TeX, Markdown, HTML, JSON, and source code) remain normal Git files for diffs. The Gitea 1.22 contents API returns an LFS pointer for a stored binary, while its `/media/` API returns the full bytes. Verify pointer OID and size after a site upload, and serve Git-only versions through `/media/`. Ignore root `.gitattributes` and LFS migration commits in material webhooks.
- Existing local binary material versions were recommitted as LFS objects and their `commit_sha` values updated. Earlier Git history still contains the original binary blobs; removing them requires a separate history rewrite and force push, which would invalidate external clones and old commit links.
- `MaterialVersion` is the versioned file. Never serve a historical version from the latest file or the Git `main` branch. Use that version's stored file or commit SHA.
- Published disciplines and materials are public. Drafts are visible to teachers and admins. Teachers and admins can add/edit disciplines and add/update/delete materials; students cannot.
- A visitor with an `@mirea.ru` email may register as a teacher in this prototype. Email confirmation is a future task. No student registration is offered.
- Teacher registration requires surname, given name, patronymic, email, and password. Generate the same Latin username for Django and Gitea from the full name; Gitea stores the password and Django stores an unusable password.
- Start OAuth on the configured OER_HUB_PUBLIC_URL host before creating state, so aliases such as 127.0.0.1 do not lose the session cookie on return to localhost. Default to the home page after login, preserving a validated local next destination. Never cache OAuth redirects. Teacher login begins at `/users/login/` and redirects through Gitea OAuth. Gitea establishes its browser session before returning an authorization code; the callback verifies state, exchanges the code, checks the Gitea account against the existing local teacher and signs into Django. Keep `/users/admin-login/` for the local bootstrap superuser. Configure the OAuth client ID and secret plus `OER_HUB_PUBLIC_URL` in the environment.
- Superuser OAuth is opt-in. Match GITEA_OAUTH_ADMIN_ID, GITEA_ADMIN_USERNAME and the Gitea admin flag to the active staff superuser DJANGO_SUPERUSER_USERNAME. Never match superusers through teacher email or username. Reverify the ID after replacing Gitea.
- Keep several pending OAuth states in the Django session: opening login twice or using multiple tabs must not invalidate an earlier Gitea callback. Consume only the matching state after it returns.
- Logout is a POST to Django. For teacher sessions on the same hostname as Gitea (the local `localhost:8000` / `localhost:3000` setup), clear Gitea's session, remember and CSRF browser cookies as well as the Django session. This removes browser access, though it does not revoke the server-side Gitea session identifier. If hostnames differ, clear Django and show an explicit incomplete-logout warning; never claim both sessions ended. Apply the same logout rules to OAuth admins, including POST /admin/logout/. Local superuser sessions use Django logout only.
- Gitea self-registration is disabled. Teacher profiles use one login. OAuth superusers see their separate Gitea login. The site-wide department label is “Кафедра высшей математики 3”. Do not show the student group in the footer.
- The web interface lets all teacher and admin accounts edit. `sync_gitea` reconciles discipline repositories and collaborator access.
- Only active staff with admin role or superuser status see “Админка” and can reach /admin. Return 404 for everyone else, including nested paths and slashless requests before CommonMiddleware. Only role admins and superusers may delete a discipline from its detail page. The confirmation deletes its Gitea repository first; if that fails (other than an already missing repository), keep the discipline. After deleting the catalog records, remove their local files. Disable discipline deletion inside Django admin so it cannot bypass repository and file cleanup.
- Record the uploading teacher on `Material.created_by` and the author of each version on `MaterialVersion.created_by`. A Gitea push credits the matching local pusher account when present. Display short names as “Фамилия И. О.”. Show only that short name in the middle column of version history, without an “added version” label. Show the latest version's author in the discipline material list. If an older version has no reliable author, say so without guessing.
- Keep material action buttons compact and able to wrap without growing to the height of the material details. Use inline SVG icons for open, download, new version, delete, and copy actions; keep text labels visible.
- Set `GITEA_WEBHOOK_URL` to the Django webhook address reachable from the Gitea container. Repository sync creates the push hook when it is missing.
- Do not add demonstration disciplines or courses automatically. The removed `seed_pilot` command must stay removed unless explicitly requested.
- User-requested local sample data: teacher Муханов Сергей Александрович uses `mukhanov@mirea.ru` and generated username `muhanov.s.a`. Do not store his password in this file or the repository. The uploaded PDF sets cover semesters 1 and 2 of “Линейная алгебра и аналитическая геометрия” and “Математический анализ”, grouped into “Лекции” and “Практические занятия”. The separate “Авторские комплекты” archive includes other subjects and is not part of this import.

## Catalog workflows

- Keep previous/next navigation inside the same discipline, semester and exact folder. Use active rows in the same natural order and PK tie-break as the tree. The discipline breadcrumb targets #material-<pk>. Reveal that row even inside saved collapsed sections and clear only conflicting filters.
- Offer “Добавить сюда” to editors beside the section and folder ZIP links. Only semester and folder are valid upload URL defaults. On submit, use the posted destination. Preserve changes when switching to batch upload.
- When a Git path exists, check the file extension (case-insensitive) and LFS policy before accepting a new version, restoring an old one or writing to Git. Show the semester, folder and current version link in the upload form. Keep historical downloads available even if a legacy format cannot be republished.

- Home lists up to six populated public subjects and the five latest public version uploads. Keep empty subjects reachable in the full catalog. Only editors see drafts in catalog and search. Use annotated counts and defer extracted text outside full-text views.
- Search accepts q, discipline (slug), semester (number or common) and page. Rank exact titles, partial titles, tags, then other matches. Within each rank order by semester and Material.title_sort before pagination. Refresh the natural key when renaming a material. Escape both highlighted matches and surrounding document text. Keep excerpts, 12 results per page and filters across pagination. Tree filtering matches words in titles, folders and authors locally, with whole numeric tokens. Restore expanded sections by folder name when clearing it. Enter submits the query to full-text search scoped to the current discipline. Share file actions between the tree and results.
- Both upload forms share material_form.html and material_upload.js. Require a single nonempty file up to 50 MiB and validate it server-side. The suggested slug is a preview. Submit a blank value for automatic deduplication and preserve manual entries. Reserve create/search for catalog routes and upload for material routes.
- Migration 0005 adds an optional license. Never infer a license from publication. Teacher metadata edits change title, description, tags and license only. Preserve the URL, file, Git path, authors and version history. Reindex changed text.
- Serve files via permission-checked catalog routes. Do not mount MEDIA_ROOT publicly. Enable the optional developer toolbar only with both DJANGO_DEBUG and DJANGO_DEBUG_TOOLBAR.
- Use static_dev/img/mirea.png, the original transparent university emblem from the provided Word template, in the header and as the favicon. Keep the department name visible on narrow screens.
- Shared styles are in static_dev/css/hub.css. Use the styles and scripts blocks for page-specific assets. Check small screens down to 320px and keyboard controls.

- Keep primary reading and upload actions visible. Use native details for Git, version history and secondary management actions. Keyboard users must be able to open menus with Enter and dismiss with Escape. Registration is in the footer and account actions are under the signed-in name.

## Recovery and reader tools

- Material.objects excludes trashed rows. Use all_objects for slug uniqueness, sync exclusions, restoration and discipline cleanup. Explicitly filter deleted_at on reverse joins, counts and MaterialVersion queries. Trash preserves Git and all historical URLs, but site links must return 404 until restored. Admin discipline deletion remains permanent.
- Version restoration is a teacher POST guarded by the expected current version. Append a new patch, reindex and publish through the normal LFS path. Use open_version for internal reads, never close an internal FileResponse (Django request_finished closes DB connections). Only compare UTF-8 text up to 200 KB and 2000 lines.
- Archives include the current versions for a semester or exact folder, up to 512 MiB total. Count successful GET attachment responses including archive members, not inline PDF or HEAD. Count card views separately. Keep counters, activity and trash teacher-only.
- Batch uploads are sequential with JS. Keep per-file status and distinguish saved files from Git warnings. Browser preferences use localStorage for theme and reader-scoped IDs (100 favorites, 10 recent, optional history), sessionStorage for tree expansion. Include direct file clicks from the tree and search in local history only when enabled. Resolve IDs through the public active catalog via POST.
- Keep reconciliation idempotent and verify LFS content before import. See docs/sync.md and docs/ops.md. Never use live catalog volumes for smoke tests. Apply migrations through 0007 (natural title sorting) on upgrade and rebuild images for segno and WhiteNoise.

## URLs

- Public paths: `/catalog/`, `/catalog/<slug>/`, `/catalog/<slug>/materials/<material_slug>/`, `.../latest/`, `.../preview/`, and `.../v/<version>/`.
- Internal route names are `catalog:discipline_list`, `discipline_detail`, `discipline_create`, and `discipline_edit`. The browser URL contains no `course` segment.

## Stack and work

- Django 5.2, Python >=3.12, PostgreSQL in production, SQLite in development, Gitea, Redis, Bootstrap 5, Docker Compose.
- Work from `oer-hub/`. Django project is in `oer_hub/`.
- Keep `oer_hub/media/` out of git. In upload tests use a temporary `MEDIA_ROOT`.
- Use readable Latin slugs for Russian discipline and material names.
- Slugs are generated from names on the server and autofilled in create forms. Teachers may edit them. Explain that a slug is the URL segment and that changing an existing discipline slug breaks old links.
- Use class based views and role mixins. Format and lint with Ruff, double quotes, 88 character lines.
- Do not commit or push unless explicitly requested.

## Verification

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
cd oer_hub && ../.venv/bin/python manage.py makemigrations --check --dry-run
cd oer_hub && ../.venv/bin/python manage.py test
```

CI runs only Ruff and Django tests on Python 3.12 with SQLite. Keep browser and production smoke checks manual.

Browser check with Node, Playwright and Chrome installed: run `.venv/bin/python oer_hub/manage.py test catalog.browser_checks` from the repository root. Use BROWSER_CHANNEL=chromium for bundled Chromium. The test uses a disposable database and mocks the outbound Git upload. Run `.venv/bin/python scripts/load_catalog.py` for isolated in-process timing. The production smoke test uses a random Compose project and destroys only its own volumes.

The production smoke test also provisions a temporary Gitea admin, exercises a real signed webhook and two LFS-backed PDFs, simulates a missed update, reconciles twice, and compares historical bytes again after backup restoration. Run scripts/check_gitea.py only through scripts/smoke_prod.py. Keep the Compose webhook allowlist scoped to web-dev and web-prod.
