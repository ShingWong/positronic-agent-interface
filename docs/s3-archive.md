# S3 WORM Archive — ops runbook

MinIO holds the immutable mail copy; the brain holds the searchable copy.
Postgres (`archive_volumes`) holds only the endpoint registry —
no credentials there.

## Topology

| Instance | API | Console | Data bind | Size | Bucket | Retention |
|---|---|---|---|---|---|---|
| `minio-test` | `:9000` | `:9001` | `/var/lib/minio-test` | 2.0T | `mail-archive-test` | GOVERNANCE 30d |
| `minio-archive` | `:9002` | `:9003` | `/var/lib/minio-archive` | 4.0T | `mail-archive` | COMPLIANCE 7y |

- Docker containers (image `quay.io/minio/minio:latest`,
  `restart unless-stopped`, `server /data --console-address :9001`).
  Data survives container recreate (bind mounts).
- Both buckets: Object Lock enabled at creation + versioning on.
  Lock can only be set at `mb --with-lock` time — to change mode,
  empty the bucket, `rb`, re-`mb`.

## Credentials

- Root user `minioadmin`. Store the root password in a mode-600 secrets file
  outside the repository and rotate regularly.
- PAI runtime env file (mode 600),
  loaded via `EnvironmentFile=` in `positronic-server.service`:
  `POSITRONIC_S3_ENDPOINT` (= `http://127.0.0.1:9002`),
  `POSITRONIC_S3_BUCKET` (= `mail-archive`),
  `POSITRONIC_S3_ACCESS_KEY` / `POSITRONIC_S3_SECRET_KEY`.
- `mc` = apt `minio-client` + symlink `/usr/local/bin/mc`
  (dl.min.io is dead — HTTP 410, do not use).
  Aliases `minio-test` (`:9000`) and `minio-archive` (`:9002`).

## Write path (PAI ingest → S3)

- `positronic_ai/archive.py::archive_mail` — PUTs `envelope.json`
  (sender/subject/date/body/sha256/episode/tau/attachment keys +
  per-attachment sha256) plus raw attachment bytes. Bucket default
  retention applies automatically. Every object written — envelope and
  each attachment — is then read back with `head_object` and the lock is
  **verified**: a mode must be present and `RetainUntilDate` must still
  be in the future. `archived:true` is returned only when the whole set
  is proven immutable, so a bucket that is not Object-Lock enabled (or an
  expired retention) reports `archived:false` with the reason in
  `lock_proof` rather than claiming a compliance archive.
- `server/app.py` `/ingest` — collects raw bytes in the existing
  decode loop, archives after a successful brain write. Duplicates and
  `live=false` skip. Every exception is caught: archival never fails
  an ingest; failures surface as `archive: {archived:false, error}`.
- Key layout: `<brain>/<YYYY>/<MM>/<message-id>-<digest>/envelope.json`
  and `.../attachments/<nn>-<filename>`. The `<YYYY>/<MM>` comes from
  the message's own `Date` header when parseable (archive time
  otherwise), and the leaf carries a digest of the full id, so
  re-archiving the same mail is idempotent instead of silently creating a
  second copy or colliding with a truncated slug. Key segments are
  slugged so no segment can read as `.` or `..` — S3 keys are opaque,
  but `mc cp`/s3fs materialise them as paths. Uploads are bounded at
  8 MiB per attachment and 16 MiB per mail; anything larger is skipped
  and listed in `skipped`. Requires `boto3`
  (`pip install --user --break-system-packages boto3`).

## Procedures

- Health: `curl http://localhost:9000/minio/health/live` (`:9002` likewise);
  from another host use `http://<archive-host>:9000|9002/...`. Anonymous bucket
  listing returns 403 (expected — auth on).
- Verify lock: `mc stat <alias>/<bucket>` (LockConfiguration) and
  `mc retention info <alias>/<bucket>/<key>` per object.
- Rotate root: write new password to your root secrets file, then per container
  `docker stop/rm`, `docker run` with same ports/binds +
  `-e MINIO_ROOT_USER=minioadmin -e MINIO_ROOT_PASSWORD=...`,
  refresh `mc alias set`, update the PAI S3 env file, restart service.
- WORM proof: plain `mc rm` on a locked object only
  writes a delete marker — versions retained; `envelope.json`
  reported `COMPLIANCE, expiring in 2556 days`.

## Warnings

- `mail-archive` is COMPLIANCE: not even root can delete before retention expiry.
  Prove new code against `mail-archive-test` first.
- Historical backfill is NOT automatic — only new ingests archive.
  Backfill writes to compliance are forever; review the batch before running.
