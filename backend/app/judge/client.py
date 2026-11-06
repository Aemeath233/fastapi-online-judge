"""go-judge REST 客户端（锁定的 v1.14.0 协议：/run、/file、/version）。

所有与沙箱的交互集中在 Worker 侧；API 进程只负责业务读写。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("app.judge.client")


class JudgeUnavailable(RuntimeError):
    """go-judge 不可达、超时或返回 5xx：可重试的基础设施错误。"""


class JudgeProtocolError(RuntimeError):
    """请求/响应结构不符合锁定版本协议：通常属于配置或基础设施错误。"""


@dataclass(slots=True)
class FileError:
    name: str
    type: str
    message: str | None = None


@dataclass(slots=True)
class JudgeResult:
    status: str
    error: str | None = None
    exit_status: int = 0
    time_ns: int = 0
    memory_bytes: int = 0
    run_time_ns: int = 0
    files: dict[str, str] = field(default_factory=dict)
    file_ids: dict[str, str] = field(default_factory=dict)
    file_errors: list[FileError] = field(default_factory=list)
    proc_peak: int = 0

    @property
    def accepted(self) -> bool:
        return self.status == "Accepted" and self.exit_status == 0

    def file_error(self, name: str) -> FileError | None:
        for item in self.file_errors:
            if item.name == name:
                return item
        return None


class GoJudgeClient:
    """一个 Worker 任务一个实例；缓存的 fileId 在任务结束时统一删除。"""

    def __init__(
        self,
        base_url: str | None = None,
        auth_token: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        settings = get_settings()
        self._client = httpx.AsyncClient(
            base_url=(base_url or settings.judge_url).rstrip("/"),
            timeout=timeout_seconds or settings.judge_http_timeout_seconds,
            headers={"Authorization": f"Bearer {auth_token or settings.judge_auth_token}"},
        )
        self._owned_files: set[str] = set()

    async def __aenter__(self) -> GoJudgeClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.cleanup()

    async def version(self) -> str:
        try:
            response = await self._client.get("/version")
        except httpx.HTTPError as exc:
            raise JudgeUnavailable(f"go-judge 不可达: {exc}") from exc
        if response.status_code != 200:
            raise JudgeUnavailable(f"go-judge /version 返回 {response.status_code}")
        text = response.text.strip()
        try:
            data = response.json()
        except ValueError:
            return text
        if isinstance(data, dict):
            return str(
                data.get("buildVersion") or data.get("version") or data.get("Version") or text
            )
        return str(data)

    async def run(self, request: dict[str, Any]) -> JudgeResult:
        try:
            response = await self._client.post("/run", json=request)
        except httpx.TimeoutException as exc:
            raise JudgeUnavailable("go-judge 请求超时") from exc
        except httpx.HTTPError as exc:
            raise JudgeUnavailable(f"go-judge 请求失败: {exc}") from exc
        if response.status_code in (401, 403):
            raise JudgeUnavailable("go-judge 鉴权失败（检查 JUDGE_AUTH_TOKEN）")
        if response.status_code >= 500:
            raise JudgeUnavailable(f"go-judge 返回 {response.status_code}")
        if response.status_code != 200:
            raise JudgeProtocolError(
                f"go-judge /run 返回 {response.status_code}: {response.text[:200]}"
            )
        payload = response.json()
        if not isinstance(payload, list) or not payload:
            raise JudgeProtocolError("go-judge /run 响应不是非空数组")
        item = payload[0]
        if not isinstance(item, dict):
            raise JudgeProtocolError("go-judge /run 结果不是对象")
        return _parse_result(item)

    async def upload_file(self, name: str, content: bytes) -> str:
        try:
            response = await self._client.post("/file", files={"file": (name, content)})
        except httpx.HTTPError as exc:
            raise JudgeUnavailable(f"go-judge 上传文件失败: {exc}") from exc
        if response.status_code != 200:
            raise JudgeUnavailable(f"go-judge /file 返回 {response.status_code}")
        payload = response.json()
        file_id = payload.get("fileId") if isinstance(payload, dict) else payload
        if not isinstance(file_id, str) or not file_id:
            raise JudgeProtocolError(f"go-judge /file 响应无 fileId: {payload!r}")
        self._owned_files.add(file_id)
        return file_id

    async def download_file(self, file_id: str) -> bytes:
        try:
            response = await self._client.get(f"/file/{file_id}")
        except httpx.HTTPError as exc:
            raise JudgeUnavailable(f"go-judge 下载文件失败: {exc}") from exc
        if response.status_code != 200:
            raise JudgeProtocolError(f"go-judge /file/{file_id} 返回 {response.status_code}")
        return response.content

    async def delete_file(self, file_id: str) -> None:
        try:
            response = await self._client.delete(f"/file/{file_id}")
        except httpx.HTTPError:
            logger.warning("judge_cache_delete_failed", file_id=file_id)
            return
        finally:
            self._owned_files.discard(file_id)
        if response.status_code >= 500:
            logger.warning("judge_cache_delete_rejected", file_id=file_id)
            return
        if response.status_code not in (200, 204, 404):
            logger.warning("judge_cache_delete_unexpected", file_id=file_id)

    async def list_files(self) -> dict[str, str]:
        try:
            response = await self._client.get("/file")
        except httpx.HTTPError as exc:
            raise JudgeUnavailable(f"go-judge 文件列表失败: {exc}") from exc
        if response.status_code != 200:
            raise JudgeUnavailable(f"go-judge /file 返回 {response.status_code}")
        payload = response.json()
        return payload if isinstance(payload, dict) else {}

    async def cleanup(self) -> None:
        """尽力删除本次任务创建/缓存的全部 fileId，避免缓存泄漏。"""
        for file_id in list(self._owned_files):
            await self.delete_file(file_id)
        await self._client.aclose()


def _parse_result(item: dict[str, Any]) -> JudgeResult:
    file_errors = [
        FileError(
            name=str(err.get("name", "")),
            type=str(err.get("type", "")),
            message=err.get("message"),
        )
        for err in item.get("fileError") or []
        if isinstance(err, dict)
    ]
    return JudgeResult(
        status=str(item.get("status", "")),
        error=item.get("error"),
        exit_status=int(item.get("exitStatus", 0)),
        time_ns=int(item.get("time", 0)),
        memory_bytes=int(item.get("memory", 0)),
        run_time_ns=int(item.get("runTime", 0)),
        files=dict(item.get("files") or {}),
        file_ids=dict(item.get("fileIds") or {}),
        file_errors=file_errors,
        proc_peak=int(item.get("procPeak", 0) or 0),
    )


def create_client() -> GoJudgeClient:
    """测试通过 monkeypatch 此工厂注入替身；生产路径始终是真实客户端。"""
    return GoJudgeClient()
