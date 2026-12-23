# A network that inspects HTTPS needs its own certificate to reach npm. compose.yaml can
# pass one in as the secret "build_ca"; without it, nothing changes. It is not kept in the image.

# Build stage: has the TypeScript compiler, and is thrown away.
FROM node:22.24.0-bookworm-slim AS build
WORKDIR /app
# The package files first, so that npm ci runs again only when they change.
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=build_ca \
    if [ -s /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci
COPY tsconfig.json ./
COPY src src
# Only src is copied, so tests are not part of the image.
RUN npx tsc

# Final stage: the compiled program and its production packages only.
FROM node:22.24.0-bookworm-slim
ENV NODE_ENV=production
WORKDIR /app
COPY package.json package-lock.json ./
# Readable whatever the checkout's modes are, because the container runs as another user.
RUN chmod 644 package.json package-lock.json
RUN --mount=type=secret,id=build_ca \
    if [ -s /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci --omit=dev && npm cache clean --force
COPY --from=build /app/build build
# compose.yaml chooses the user; this is for anyone who runs the image without it.
USER node
# Node itself is the first process, so that it receives Docker's stop signal.
CMD ["node", "build/src/main.js"]
