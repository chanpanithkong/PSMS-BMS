# PSMS frontend — Next.js standalone server. API_URL is read at runtime by the same-origin proxy.
FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:24-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npx next build

FROM node:24-alpine AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S psms && adduser -S psms -G psms
COPY --from=build --chown=psms:psms /app/.next/standalone ./
COPY --from=build --chown=psms:psms /app/.next/static ./.next/static
COPY --from=build --chown=psms:psms /app/public ./public
COPY --from=build --chown=psms:psms /app/tls-proxy.mjs ./tls-proxy.mjs
USER psms
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 CMD wget -qO- http://127.0.0.1:3000/login >/dev/null || exit 1
CMD ["node", "server.js"]
