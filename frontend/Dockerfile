# 第一阶段：安装依赖并编译出静态文件
FROM node:22.24.0-alpine AS build

# pnpm 由 corepack 按 package.json 的 packageManager 字段提供（D-035）；
# corepack 下载 pnpm 和依赖安装都走 npmmirror，与本机配置一致
ENV COREPACK_NPM_REGISTRY=https://registry.npmmirror.com \
    COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    npm_config_registry=https://registry.npmmirror.com
RUN corepack enable

WORKDIR /app

# 先只拷贝依赖清单：代码改动时这一层可以用缓存，不用重新安装依赖
COPY package.json pnpm-lock.yaml ./
# minimumReleaseAge=0：容器内冷安装不拦"发布不足 24 小时"的包（D-036），版本仍由锁文件哈希钉死
RUN pnpm install --frozen-lockfile --config.minimumReleaseAge=0

COPY . .
RUN pnpm run build

# 第二阶段：只保留编译结果和 nginx，不带 node_modules 和源码
# unprivileged 版本以普通用户运行 nginx，容器内监听 8080
FROM nginxinc/nginx-unprivileged:1.28-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080
