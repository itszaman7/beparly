# Master-data imports

Apply migrations before serving the new API: `python manage.py migrate`.
The wizard is available at **More → Import data** on Android and web.

All endpoints are under `/api/v1/businesses/<business_id>/imports/` and require
the existing bearer authentication and entity/field permissions. Sessions are
private to the uploading member. The API supports:

- `GET types/`: permitted templates, field guidance and file limits.
- `GET templates/<kind>/?format=xlsx|csv`: downloadable blank template.
- `GET /`: ten most recent personal sessions for recovery.
- `POST /`: multipart `kind`, `file`, and an `X-Command-ID` UUID.
- `GET <session_id>/?page=1`: preview/results, 25 groups per page, problems first.
- `POST <session_id>/process/`: JSON `approved_contacts` (contact UUID strings).
  Each call processes up to 50 independent items. Repeat until `status=completed`.
  A new variant family is one atomic item, including all its rows.
- `GET <session_id>/errors/?format=xlsx|csv`: original rejected rows, source row
  numbers and field errors. Remove `source_row` and `error` before re-uploading.

Upload validation makes no domain writes. Confirmation approves a fixed set of
contact role additions; later batches must send that same set. Processing checks
permissions and current records again, locks the business for each item, and
commits its domain changes, audit records and durable result together. Unexpected
server errors leave the current item pending; resume the session to retry safely.
Successful rows must never be re-created by a retry. New uploads are create-only
and report previously created identities as duplicates.

The original upload is not stored as a public file. Parsed rows and outcomes are
stored in PostgreSQL and included in normal database backups; they have no
automatic expiry. Access is checked again on every read/download. Review a data
retention policy before adding automated pruning.

Excel identifiers are explicit text cells. CSV downloads use UTF-8 with a BOM and
escape formula-like values with a leading apostrophe. The importer recognizes
that protection when a corrected CSV is uploaded again; Excel error workbooks
preserve the original strings directly.
Templates reference existing category paths (`Food/Rice`) and sellable SKUs;
import categories → products/variants → packaging. Contacts and locations are
independent. Opening quantities, balances, cash, images and historical documents
are intentionally not template fields. Creating a shop establishes its usual
zero-balance cash account.

Files are limited to 5 MB and 1,000 data rows. Workbooks are bounded to 25 MB
expanded ZIP content and 200 ZIP entries; macros, external links and formulas are
rejected. Configure any production reverse proxy to accept at least 6 MB for the
multipart import request; application validation retains the 5 MB file limit.
The existing Caddy reverse proxy imposes no smaller upload limit. CORS exposes
`Content-Disposition` and permits the existing `X-Command-ID` header.

Run `python manage.py test imports` against PostgreSQL for concurrency coverage.
The suite also runs on the explicit SQLite test option, skipping the locking test.
Client checks: `pnpm test:imports`, `pnpm exec tsc --noEmit`, `pnpm exec expo lint`,
and `pnpm exec expo export --platform web`. Real Android file-picker/share behavior
and deployed HTTPS downloads must be verified separately from browser preview.
