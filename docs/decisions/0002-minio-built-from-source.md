# 0002 — Build MinIO from upstream source

- Status: accepted
- Date: 2026-12-11

## Context
The stack requires S3-compatible storage with MinIO in Compose. MinIO stopped publishing
community container images (`minio/minio` is no longer pullable from Docker Hub). Third-party
forks exist but would add an unvetted supplier to the supply chain.

## Decision
`deploy/minio/Dockerfile` compiles `minio` and `mc` from the official Go modules at pinned
pseudo-versions and runs them on `gcr.io/distroless/static-debian12:nonroot` (UID 65532).
CI publishes it as `ghcr.io/<owner>/finance-app-minio`.

## Consequences
- We own MinIO updates: bump `MINIO_VERSION`/`MC_VERSION` (Go pseudo-versions) and rebuild.
- The app only talks S3, so swapping to another S3 server (Garage, SeaweedFS, a cloud bucket)
  needs config changes only.
