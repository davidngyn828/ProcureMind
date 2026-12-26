FROM node:24-slim AS build
RUN npm install -g pnpm@11.9.0
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
# Platform binaries are large optional packages: pnpm skips one that times out and
# still succeeds, so wait longer, keep the downloads, and check the compiler runs.
ENV pnpm_config_fetch_timeout=900000 pnpm_config_fetch_retries=5 pnpm_config_network_concurrency=4
RUN --mount=type=cache,id=pnpm,target=/pnpm-store \
    pnpm install --frozen-lockfile --store-dir /pnpm-store && pnpm exec tsc --version
COPY . .
# Rewrites are fixed at build time, so the API address is a build argument.
ARG API_URL=http://api:8010
RUN API_URL=$API_URL pnpm build

FROM node:24-slim
WORKDIR /app
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3010
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
USER node
EXPOSE 3010
CMD ["node", "server.js"]
