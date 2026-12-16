FROM node:24-alpine AS builder

ARG NPM_REGISTRY=https://registry.npmmirror.com
WORKDIR /app

RUN corepack enable \
    && pnpm config set registry ${NPM_REGISTRY}

# 必须包含 pnpm-lock.yaml 和 pnpm-workspace.yaml，确保与本地构建完全一致
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .
RUN pnpm build

FROM nginx:alpine
ENV TZ=Asia/Shanghai
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80
