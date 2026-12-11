# pg_dump/pg_restore 16 + restic (built from the official Go module), non-root.
ARG GO_VERSION=1.25
FROM --platform=$BUILDPLATFORM golang:${GO_VERSION}-alpine AS restic
ARG TARGETOS=linux
ARG TARGETARCH=amd64
ARG RESTIC_VERSION=v0.20.0
ENV CGO_ENABLED=0 GOTOOLCHAIN=auto GOFLAGS=-trimpath
RUN GOOS=$TARGETOS GOARCH=$TARGETARCH go install "github.com/restic/restic/cmd/restic@${RESTIC_VERSION}" \
 && mkdir -p /out && find /go/bin -type f -name restic -exec cp {} /out/ \;

FROM postgres:16-alpine
COPY --from=restic /out/restic /usr/local/bin/restic
COPY backup.sh restore.sh restore-check.sh backup-loop.sh /usr/local/bin/
USER postgres
ENV HOME=/tmp RESTIC_CACHE_DIR=/tmp/restic-cache
HEALTHCHECK --interval=5m --timeout=10s --start-period=10m \
  CMD ["sh", "-c", "test -f /tmp/last-success && test $(( $(date +%s) - $(cat /tmp/last-success) )) -lt $(( (${BACKUP_INTERVAL_HOURS:-24} + 2) * 3600 ))"]
ENTRYPOINT []
CMD ["backup-loop.sh"]
