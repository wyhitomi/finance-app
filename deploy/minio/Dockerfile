# MinIO stopped publishing community container images in 2025, so we build the
# server (and the `mc` client, used for healthchecks and bucket setup) from the
# official upstream Go modules and run them on a distroless, non-root base.
ARG GO_VERSION=1.25
FROM --platform=$BUILDPLATFORM golang:${GO_VERSION}-alpine AS build
ARG TARGETOS=linux
ARG TARGETARCH=amd64
ARG MINIO_VERSION=v0.0.0-20260212201848-7aac2a2c5b7c
ARG MC_VERSION=v0.0.0-20251106162529-77f82e18b540
ENV CGO_ENABLED=0 GOTOOLCHAIN=auto GOFLAGS=-trimpath
# Cross-compile natively instead of emulating the target architecture.
RUN GOOS=$TARGETOS GOARCH=$TARGETARCH go install "github.com/minio/minio@${MINIO_VERSION}" \
 && GOOS=$TARGETOS GOARCH=$TARGETARCH go install "github.com/minio/mc@${MC_VERSION}" \
 && mkdir -p /out/bin /out/data /out/home \
 && find /go/bin -type f \( -name minio -o -name mc \) -exec cp {} /out/bin/ \;

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/bin/minio /out/bin/mc /usr/local/bin/
COPY --from=build --chown=65532:65532 /out/data /data
COPY --from=build --chown=65532:65532 /out/home /home/nonroot
USER 65532:65532
EXPOSE 9000
VOLUME ["/data"]
ENTRYPOINT ["/usr/local/bin/minio"]
CMD ["server", "/data", "--address", ":9000", "--console-address", ":9001"]
