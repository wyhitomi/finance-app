FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Edge image: Caddy serving the built PWA and proxying the API.
FROM caddy:2-alpine
RUN addgroup -S -g 10001 caddy-app && adduser -S -u 10001 -G caddy-app caddy-app \
 && mkdir -p /data /config && chown -R 10001:10001 /data /config
COPY --from=build /app/dist /srv
COPY caddy/Caddyfile caddy/frontend.caddy /etc/caddy/
USER 10001:10001
EXPOSE 80 443
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8081/caddy-health"]
