FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG EXPO_PUBLIC_API_BASE=/api/v1
ARG EXPO_PUBLIC_FIREBASE_API_KEY
ARG EXPO_PUBLIC_LIVE_URL
ARG EXPO_PUBLIC_LOCAL_DEV_LOGIN=false
RUN npm run build:web

FROM node:22-bookworm-slim
WORKDIR /app
ENV PORT=8080 STATIC_DIR=dist NODE_ENV=production
COPY --from=build /app/dist ./dist
COPY scripts/dev-proxy.mjs ./scripts/dev-proxy.mjs
USER node
EXPOSE 8080
CMD ["node", "scripts/dev-proxy.mjs"]
