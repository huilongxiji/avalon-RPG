"""Bounded loopback probes, independent of API business authentication."""

from __future__ import annotations

import json
import socket
import urllib.request
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from .models import Service


class HealthProbe:
    def __init__(self, timeout: float = 1.0) -> None:
        self.timeout = timeout
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def probe(self, service: Service) -> dict:
        if service.unavailable_reason:
            return {"ok": False, "reason": service.unavailable_reason}
        checks = service.checks or ((service.health, service.health_service, service.health_kind),)
        for url, expected, kind in checks:
            if not url:
                continue
            try:
                with self.client.open(url, timeout=self.timeout) as response:
                    if kind == "html":
                        if (
                            response.status != 200
                            or response.headers.get_content_type() != "text/html"
                        ):
                            return {"ok": False, "reason": "网站未返回正常页面"}
                        continue
                    body = json.loads(response.read(65536))
                    if not isinstance(body, dict):
                        return {"ok": False, "reason": "健康响应格式不正确"}
                    if kind == "onebot":
                        connected = body.get("connected")
                        if type(connected) is not int or connected <= 0:
                            return {"ok": False, "reason": "尚无 OneBot 连接"}
                    elif body.get("ok") is not True or expected and body.get("service") != expected:
                        return {"ok": False, "reason": "组件健康检查未通过"}
            except HTTPError as exc:
                detail = (
                    "尚无 OneBot 连接"
                    if kind == "onebot" and exc.code == 503
                    else f"HTTP {exc.code}"
                )
            except URLError as exc:
                if isinstance(exc.reason, ConnectionRefusedError):
                    detail = "连接被拒绝，服务尚未监听"
                elif isinstance(exc.reason, TimeoutError):
                    detail = "连接超时"
                else:
                    detail = type(exc.reason).__name__
            except (OSError, ValueError) as exc:
                detail = type(exc).__name__
            else:
                continue
            address = urlsplit(url)
            return {
                "ok": False,
                "reason": f"{service.key} {address.hostname}:{address.port} 健康检查失败：{detail}",
            }
        return {"ok": True, "reason": "健康检查通过"}


def ensure_ports_free(services: list[Service]) -> None:
    for service in services:
        if service.key == "goqbot":
            continue
        for url in dict.fromkeys(
            url for url, _, _ in service.checks or ((service.health, "", ""),) if url
        ):
            address = urlsplit(url)
            try:
                connection = socket.create_connection((address.hostname, address.port), timeout=0.3)
            except OSError:
                continue
            connection.close()
            raise RuntimeError(
                f"{service.key} 端口 {address.hostname}:{address.port} 已被占用；不会接管或结束该端口的其他进程"
            )
