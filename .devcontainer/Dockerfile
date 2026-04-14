# 使用 devcontainer.json 指定的 base image
FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

# 移除 VS Code Dev Container 自動加的壞掉 Yarn source
RUN rm -f /etc/apt/sources.list.d/yarn.list \
    && rm -f /etc/apt/sources.list.d/yarn.repo \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
    git curl sudo bash ca-certificates \
    && rm -rf /var/lib/apt/lists/*
