# Version 0.4.0: dependency security

Checked on 2026-12-25 against the versions in `uv.lock` and `frontend/package-lock.json`.

| Check | Result |
| --- | --- |
| `npm audit --audit-level=high` | 0 vulnerabilities |
| `scripts/audit_dependencies.py`, packages in the Docker image | 1 open advisory (Pillow, moderate) |
| `scripts/audit_dependencies.py`, optional extras | the same one and 1 more (LightGBM, high) |
| Packages in the image against `uv.lock` | 50 of 50 have the locked version |

**Two advisories are open.** Neither has a fixed release. They are accepted until 2027-02-28,
which is not the same as solved.

## CVE-2026-137940, Pillow 13.0.0

- **Valid:** yes. It is listed as GHSA-rr9w-vmjp-9cg9, moderate, CVSS 4.0 score 5.7. All versions
  before 13.1.0 are affected.
- **Effect:** An integer division in `ImageMath` on a crafted image can crash the process.
- **Where it comes from:** ReportLab, which writes the PDF report.
- **Fixed version:** The fix is merged upstream (pull request 10641) for 13.1.0. The latest release
  on PyPI is 13.0.0.
- **Exposure here:** The application opens no images. It accepts CSV and Parquet uploads only and
  never loads `ImageMath`. `tests/test_dependency_audit.py` creates a PDF report and checks that
  the module is not loaded.
- **Alternatives:** Older Pillow versions are affected too. ReportLab needs Pillow, so removing it
  means replacing the PDF writer. That is not justified for code that is never reached.
- **Next step:** update as soon as 13.1.0 is out. The gate enforces this, because an exception
  stops working when a fixed release exists.

## CVE-2026-92786, LightGBM 4.7.0

- **Severity:** high (GHSA-fhjh-xqqj-cjf5). No fixed release.
- **Effect:** needs a crafted model file.
- **Where it comes from:** EconML, in the optional `causal` extra. Neither the Docker image nor CI
  installs it.
- **Exposure here:** The application loads no model files.
- **Recommendation:** do not install the `causal` extra where model files from others are loaded.

## Release gate

Before 0.4.0 the audit step had `continue-on-error`, so it failed and CI stayed green. Now:

| Advisory | Package in the image | Package only in an extra |
| --- | --- | --- |
| Critical, high, or without a rating | CI fails, no exception possible | dated exception needed |
| Moderate or low | dated exception needed | dated exception needed |

An exception has a reason and an expiry date, and becomes invalid when a fixed release appears.
`npm audit` fails CI from high upwards.

## Docker image

The old Dockerfile resolved versions during the build, so the image could contain other versions
than the tested ones. It now runs `uv sync --frozen`, which also checks the hashes in the lock.
The base images are pinned by tag, not by digest, and system packages were not scanned. The
container runs as the user `app`, not as root.

## Not covered

The API has no login (see `docs/LIMITATIONS.md`). This check covers known advisories in
dependencies. It is not a penetration test.
