# A network that inspects HTTPS needs its own certificate to reach npm. compose.yaml can
# pass one in as the secret "build_ca"; without it, nothing changes. It is not kept in the image.

# Build stage: builds the pages, and is thrown away.
FROM node:22.24.0-bookworm-slim AS build
WORKDIR /app
# The package files first, so that npm ci runs again only when they change.
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=build_ca \
    if [ -s /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci
COPY index.html verify.html tsconfig.json vite.config.ts phone-files.mjs ./
COPY src src
COPY public public
RUN npm run build && node phone-files.mjs

# Final stage: nginx and the built files.
FROM nginx:1.30.9-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce
COPY nginx.conf nginx-phone.conf nginx-shared.conf /etc/nginx/
COPY --from=build /app/dist /srv/www
# For the server for phones: the page of the buyer only.
COPY --from=build /app/phone /srv/phone
# Readable whatever the checkout's modes are, because the container runs as another user.
RUN chmod -R u=rwX,go=rX /etc/nginx/nginx*.conf /srv/www /srv/phone
# compose.yaml chooses the user; this is for anyone who runs the image without it.
USER nginx
# Without the image's start scripts: they would change the configuration, which is ours.
ENTRYPOINT []
CMD ["nginx", "-e", "stderr", "-g", "daemon off;"]
