# Web gateway: both web apps and the only public way to the Core API, over HTTPS (user story NFR-1).
# Build from the repository root:  docker build -f backend/docker/web/Dockerfile -t aegis/web .
FROM node:22-alpine AS website
WORKDIR /src
COPY website/package.json website/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund --fetch-retries 10 --fetch-timeout 600000
COPY website .
RUN npm run build

FROM node:22-alpine AS super_admin
WORKDIR /src
COPY super_admin/package.json super_admin/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund --fetch-retries 10 --fetch-timeout 600000
COPY super_admin .
RUN npm run build

FROM nginxinc/nginx-unprivileged:stable-alpine
COPY backend/docker/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=website /src/dist /usr/share/nginx/website
COPY --from=super_admin /src/dist /usr/share/nginx/super_admin
