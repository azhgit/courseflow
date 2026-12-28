# CourseFlow frontend: static build served by nginx, which also forwards /api to the backend
FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

FROM nginx:1.29-alpine

# PORT              port nginx listens on
# BACKEND_URL       backend address; use a fully qualified name, nginx ignores search domains
# CLIENT_IP_SOURCE  nginx variable that holds the real client IP. Use $http_x_real_ip only
#                   behind an edge proxy that always overwrites X-Real-IP (Railway does).
ENV PORT=80 \
    BACKEND_URL=http://courseflow-backend:8000 \
    CLIENT_IP_SOURCE=\$remote_addr \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    NGINX_ENVSUBST_FILTER="^(PORT|BACKEND_URL|CLIENT_IP_SOURCE|NGINX_LOCAL_RESOLVERS)$"

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template

EXPOSE ${PORT}

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget --quiet --tries=1 --spider "http://127.0.0.1:${PORT}/" || exit 1
