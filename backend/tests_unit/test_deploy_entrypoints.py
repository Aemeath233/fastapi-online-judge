"""生产入口静态回归（P7-R）：Nginx 回退与 Vue Router 必须一致。

不启动 Nginx：解析真实路由表与真实配置，防止新增页面后再次出现刷新 404。
真实 Nginx 的 `nginx -t`、路由矩阵与浏览器验证见 `DELIVERY_REPORT.md` §11.2。
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROUTER = REPO / "frontend" / "src" / "router" / "index.ts"
NGINX = REPO / "deploy" / "nginx" / "oj.conf"


def _router_prefixes() -> set[str]:
    text = ROUTER.read_text(encoding="utf-8")
    paths = re.findall(r"path:\s*'([^']+)'", text)
    prefixes: set[str] = set()
    for path in paths:
        if path == "/" or "pathMatch" in path:
            continue
        first = path.lstrip("/").split("/", 1)[0]
        if first and not first.startswith(":"):
            prefixes.add(first)
    return prefixes


def _nginx_prefixes() -> set[str]:
    text = NGINX.read_text(encoding="utf-8")
    match = re.search(r"location\s+~\s+\^/\(([^)]+)\)\(/\|\$\)\s*\{", text)
    assert match, "未找到 SPA 回退 location 正则"
    return set(match.group(1).split("|"))


def test_nginx_spa_fallback_matches_router_prefixes() -> None:
    router = _router_prefixes()
    nginx = _nginx_prefixes()
    missing = sorted(router - nginx)
    extra = sorted(nginx - router)
    assert router == nginx, f"Nginx SPA 回退与前端路由不一致：缺少 {missing}，多余 {extra}"
    # 明确覆盖复核指出的页面，避免正则被整体改坏后误判
    for prefix in ("contests", "submissions", "rankings", "profile", "users", "reset-password"):
        assert prefix in nginx


def test_nginx_keeps_api_and_404_boundaries() -> None:
    text = NGINX.read_text(encoding="utf-8")
    assert "location /api/" in text
    assert "proxy_pass $api_upstream" in text
    # 由 Nginx 重建客户端地址，而不是透传客户端自带的转发头
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in text
    # 未知路径与缺失静态资源必须 404，不能全站回退 index.html
    assert "try_files $uri $uri/ =404;" in text
    assert "try_files $uri $uri/ /index.html;" in text
    # 含 %2f 编码分隔符的 .. / %2e 探测同样在回退前拦截
    assert "(^|/|%2f)" in text and "(/|%2f|$)" in text
    # 私有测试数据不能出现在任何静态 root/alias/location 中
    assert re.search(r"(root|alias)\s+[^;]*testdata", text) is None
    assert re.search(r"(?m)^\s*alias\b", text) is None


def test_gitignore_protects_prod_env() -> None:
    text = (REPO / ".gitignore").read_text(encoding="utf-8")
    lines = {line.strip() for line in text.splitlines() if line.strip()}
    assert "deploy/.env.prod" in lines
    assert "deploy/.env.prod.example" not in lines


def test_compose_gates_services_on_one_migration() -> None:
    text = (REPO / "deploy" / "compose.prod.yml").read_text(encoding="utf-8")
    assert "\n  migrate:\n" in text
    assert 'command: ["alembic", "upgrade", "head"]' in text
    assert "condition: service_completed_successfully" in text
    # 迁移失败时 backend 不启动，Dispatcher/Worker/Nginx 又依赖 backend 健康
    assert "FORWARDED_ALLOW_IPS:" in text
    assert "ipv4_address: ${NGINX_IP:-172.28.0.10}" in text
    assert "subnet: ${COMPOSE_SUBNET:-172.28.0.0/24}" in text
    # 恢复切换：测试数据目录可指向持久卷子目录；DATABASE_URL 显式覆盖优先
    assert "TEST_DATA_DIR: ${TEST_DATA_DIR:-/data/testdata}" in text
    assert "DATABASE_URL: ${DATABASE_URL:-}" in text
    assert "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-oj}" in text


def test_build_context_excludes_local_state_and_narrows_frontend_copy() -> None:
    ignore = (REPO / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (
        ".git",
        "**/node_modules",
        "**/.venv",
        "**/dist",
        "**/.env",
        "**/.env.*",
        "backend/data",
        "**/*.log",
    ):
        assert pattern in ignore, pattern

    # Alembic 的 ConfigParser 需要 %% 转义，否则编码后的 URL 在迁移阶段报插值错误
    alembic_env = (REPO / "backend" / "migrations" / "env.py").read_text(encoding="utf-8")
    assert 'replace("%", "%%")' in alembic_env

    frontend = (REPO / "deploy" / "Dockerfile.frontend").read_text(encoding="utf-8")
    assert "COPY frontend/ ./" not in frontend
    assert "COPY frontend/src ./src" in frontend
    assert "pnpm install --frozen-lockfile" in frontend

    backend = (REPO / "deploy" / "Dockerfile.backend").read_text(encoding="utf-8")
    assert "uv sync --frozen --no-dev" in backend
    assert "COPY backend/tests" not in backend
