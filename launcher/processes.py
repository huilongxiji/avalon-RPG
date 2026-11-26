"""按进程身份管理本项目进程，不用命令行子串或未验证的进程组广播。

创建时间用于防止 PID 复用。POSIX 会话成员需在父进程存活时通过
refresh_group 记录；父进程退出后，仍存活的已记录成员作为组身份锚点。
"""

from __future__ import annotations

import math
import os
import signal
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import psutil


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    created: float


@dataclass
class ScanResult:
    processes: list[ProcessIdentity]
    uncertain: bool = False
    message: str = ""


class ProcessControlError(RuntimeError):
    """无法安全确认或结束进程；调用者应显示错误而非宣称已停止。"""


@dataclass
class _Group:
    pgid: int
    sid: int
    members: set[ProcessIdentity] = field(default_factory=set)


_groups: dict[ProcessIdentity, _Group] = {}
_lock = threading.RLock()
_GONE = (psutil.NoSuchProcess, psutil.ZombieProcess, ProcessLookupError)
_DENIED = (psutil.AccessDenied, PermissionError)


def _processes():
    # A fresh PID snapshot avoids process_iter's module-level Process cache being
    # shared by concurrent scan/refresh workers, and never reuses cached identity.
    for pid in psutil.pids():
        try:
            yield psutil.Process(pid)
        except _GONE:
            continue


def _same_user(process: psutil.Process) -> bool:
    if os.name == "posix":
        return process.uids().real == os.getuid()
    return process.username().casefold() == psutil.Process().username().casefold()


def _verified(value: ProcessIdentity) -> psutil.Process | None:
    try:
        process = psutil.Process(value.pid)
        if process.create_time() != value.created or not process.is_running():
            return None
        if process.status() == psutil.STATUS_ZOMBIE:
            return None
        if not _same_user(process):
            return None
        return process
    except _GONE:
        return None


def identity(pid: int) -> ProcessIdentity | None:
    if pid <= 0:
        return None
    try:
        process = psutil.Process(pid)
        value = ProcessIdentity(pid, process.create_time())
        if _verified(value) is None:
            return None
        if os.name == "posix" and os.getpgid(pid) == pid and os.getsid(pid) == pid:
            with _lock:
                _groups.setdefault(value, _Group(pid, pid, {value}))
            refresh_group(value)
        return value
    except (*_GONE, *_DENIED, OSError):
        return None


def alive(value: ProcessIdentity) -> bool:
    try:
        return _verified(value) is not None
    except (*_DENIED, OSError):
        return False


def verify_identity(value: ProcessIdentity) -> psutil.Process | None:
    """Strict identity check for recovery: unreadable is not the same as absent."""
    if (
        type(value.pid) is not int
        or value.pid <= 0
        or type(value.created) not in (int, float)
        or not math.isfinite(value.created)
        or value.created <= 0
    ):
        raise ProcessControlError("进程身份记录无效")
    try:
        return _verified(value)
    except (*_DENIED, OSError):
        raise ProcessControlError("无法读取已记录进程的身份；不会猜测启动或结束进程") from None


def describe_process(value: ProcessIdentity) -> dict[str, object] | None:
    """Capture a command fingerprint without trusting a PID alone.

    The caller stores this only in its private journal, never in public status/logs.
    The process is re-verified after reads to reject PID reuse during inspection.
    """
    process = verify_identity(value)
    if process is None:
        return None
    try:
        result = {"exe": process.exe(), "cmdline": process.cmdline(), "cwd": process.cwd()}
        if not result["exe"] or not result["cmdline"]:
            raise ProcessControlError("已记录进程的命令信息不完整，不能恢复管理")
        return result if verify_identity(value) is not None else None
    except _GONE:
        return None
    except (*_DENIED, OSError):
        raise ProcessControlError("无法读取已记录进程的命令和目录，不能恢复管理") from None


def group_snapshot(value: ProcessIdentity) -> dict[str, object]:
    """Serialize already captured members without another full process-table scan.

    Each supervision tick refreshes its own group. Repeating that scan for every
    component whenever any worker journals state causes quadratic work and can
    starve the control loop and goqbot scanner under short polling intervals.
    """
    with _lock:
        group = _groups.get(value)
        members = set(group.members) if group is not None else {value}
        pgid, sid = (group.pgid, group.sid) if group is not None else (value.pid, value.pid)
    live = [member for member in members if verify_identity(member) is not None]
    return {
        "version": 1,
        "pgid": pgid,
        "sid": sid,
        "members": [
            {"pid": member.pid, "created": member.created}
            for member in sorted(live, key=lambda member: (member.pid, member.created))
        ],
    }


def restore_group(value: ProcessIdentity, snapshot: dict[str, object]) -> ScanResult:
    """Restore only journaled identities; a numeric session is never sufficient proof.

    Previously captured detached descendants remain owned by identity. Discovering
    additional session members requires a still-live previously recorded anchor.
    """
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("version") != 1
        or type(snapshot.get("pgid")) is not int
        or snapshot["pgid"] != value.pid
        or type(snapshot.get("sid")) is not int
        or snapshot["sid"] != value.pid
        or not isinstance(snapshot.get("members"), list)
        or len(snapshot["members"]) > 4096
    ):
        return ScanResult([], True, "已记录进程组格式无效，不能恢复管理")
    known = set()
    try:
        for entry in snapshot["members"]:
            if not isinstance(entry, dict) or set(entry) != {"pid", "created"}:
                raise ProcessControlError("已记录进程组成员格式无效")
            member = ProcessIdentity(entry["pid"], entry["created"])
            if member.created < value.created:
                raise ProcessControlError("已记录成员早于原进程创建，不能确认归属")
            if verify_identity(member) is not None:
                known.add(member)
        if verify_identity(value) is not None:
            if os.name == "posix" and (
                os.getpgid(value.pid) != value.pid or os.getsid(value.pid) != value.pid
            ):
                raise ProcessControlError("原进程会话已改变，不能恢复管理")
            known.add(value)
        with _lock:
            _groups[value] = _Group(value.pid, value.pid, known)
        # refresh_group only accepts new session members while an identity anchor
        # is alive; it also tracks descendants of those verified members.
        refresh_group(value)
        with _lock:
            found = set(_groups[value].members)
        live = [member for member in found if verify_identity(member) is not None]
        if not live and os.name == "posix" and _unanchored_group_exists(value):
            return ScanResult([], True, "发现无身份锚点的残留进程组，不能安全恢复或重复启动")
        return ScanResult(sorted(live, key=lambda member: member.pid))
    except (ProcessControlError, *_DENIED, OSError, TypeError, ValueError):
        return ScanResult(
            sorted(known, key=lambda member: member.pid),
            True,
            "部分已记录进程无法核实，不能安全恢复或重复启动",
        )


def _path(value: str, cwd: str | None) -> str | None:
    path = Path(value)
    if not path.is_absolute():
        if cwd is None:
            return None
        path = Path(cwd) / path
    return os.path.normcase(str(path.resolve(strict=False)))


def _config_argument(arguments: list[str]) -> tuple[str | None, bool]:
    """多个配置开关不猜优先级；第二项表示配置语法有歧义。"""
    values: list[str] = []
    malformed = False
    for index, arg in enumerate(arguments):
        if arg in {"-config", "--config"}:
            if index + 1 == len(arguments) or arguments[index + 1].startswith("-"):
                malformed = True
            else:
                values.append(arguments[index + 1])
        elif arg.startswith(("-config=", "--config=")):
            value = arg.split("=", 1)[1]
            if value:
                values.append(value)
            else:
                malformed = True
    return (values[0] if len(values) == 1 else None), malformed or len(values) > 1


def _scan_read[T](read: Callable[[], T]) -> T | None:
    """元数据不可读不等于候选；调用者按已知路径/名称决定是否需要阻止启动。"""
    try:
        return read()
    except _GONE:
        raise
    except (*_DENIED, OSError, ValueError):
        return None


def find_goqbot(executable: Path, config: Path) -> ScanResult:
    """只匹配当前用户的精确程序和精确 -config 参数，不读取配置内容。

    argv[1] 允许 Python/脚本解释器运行临时测试程序。只有存在目标程序的
    路径/名称证据时，读取受限才返回 uncertain；名称永远不用于确认身份。
    Linux 内核线程的空 exe/cmdline，以及完全不可读且无候选证据的进程，
    不阻塞整张进程表。进程表本身不可读仍阻止启动。
    """
    wanted_exe = _path(str(executable), str(Path.cwd()))
    wanted_config = _path(str(config), str(Path.cwd()))
    wanted_names = {os.path.normcase(executable.name), Path(wanted_exe).name}
    process_names = set(wanted_names)
    if psutil.LINUX:
        # Linux comm 最多 15 字节；仅作为权限不足时的保守候选提示。
        process_names.update(name.encode()[:15].decode(errors="ignore") for name in wanted_names)
    matches: set[ProcessIdentity] = set()
    uncertain = False
    missing_config = False
    try:
        for process in _processes():
            candidate = False
            try:
                same_user = _scan_read(lambda process=process: _same_user(process))
                if same_user is False:
                    continue
                # 在读取程序/参数之前记住创建时间，避免扫描途中 PID 被复用。
                created = _scan_read(process.create_time)
                if _scan_read(process.status) == psutil.STATUS_ZOMBIE:
                    continue
                executable_path = _scan_read(process.exe)
                arguments = _scan_read(process.cmdline)
                if executable_path == "" and arguments == []:
                    # Linux root 会看到没有用户态程序和参数的内核线程。
                    continue
                paths = ([executable_path] if executable_path else []) + [
                    arg for arg in (arguments or [])[:2] if arg and not arg.startswith("-")
                ]
                absolute_paths = [path for path in paths if Path(path).is_absolute()]
                resolved = [
                    _scan_read(lambda path=path: _path(path, None)) for path in absolute_paths
                ]
                program_matches = wanted_exe in resolved
                candidate = any(
                    value is None and os.path.normcase(Path(path).name) in wanted_names
                    for path, value in zip(absolute_paths, resolved, strict=True)
                )
                cwd = None
                cwd_read = False
                if not program_matches:
                    relative_paths = [path for path in paths if not Path(path).is_absolute()]
                    if relative_paths:
                        cwd = _scan_read(process.cwd) or None
                        cwd_read = True
                        resolved = [
                            _scan_read(lambda path=path, cwd=cwd: _path(path, cwd))
                            for path in relative_paths
                        ]
                        program_matches = wanted_exe in resolved
                        candidate = candidate or any(
                            value is None and os.path.normcase(Path(path).name) in wanted_names
                            for path, value in zip(relative_paths, resolved, strict=True)
                        )
                if not program_matches and (not executable_path or not arguments):
                    # 名称只用于无法核实路径/参数时的提示，不把其他守护进程的
                    # AccessDenied 提升为全局错误，也不凭名称附着/结束进程。
                    name = _scan_read(process.name)
                    candidate = candidate or (
                        name is not None and os.path.normcase(name) in process_names
                    )
                candidate = candidate or program_matches
                if not candidate:
                    continue
                if arguments is None:
                    uncertain = True
                    continue
                config_arg, ambiguous = _config_argument(arguments)
                if ambiguous:
                    uncertain = True
                    continue
                if config_arg is None:
                    uncertain = True
                    missing_config = missing_config or program_matches
                    continue
                if not Path(config_arg).is_absolute() and not cwd_read:
                    cwd = _scan_read(process.cwd) or None
                actual_config = _scan_read(
                    lambda config_arg=config_arg, cwd=cwd: _path(config_arg, cwd)
                )
                if actual_config is None:
                    uncertain = True
                    continue
                if actual_config != wanted_config:
                    continue
                if not program_matches or same_user is None or created is None:
                    uncertain = True
                    continue
                value = ProcessIdentity(process.pid, created)
                if _verified(value) is not None:
                    matches.add(value)
            except _GONE:
                continue
            except (*_DENIED, OSError, ValueError):
                uncertain = uncertain or candidate
    except (*_DENIED, OSError):
        uncertain = True
    message = (
        "部分候选进程信息无法读取或配置参数有歧义，不能确认是否存在其他实例" if uncertain else ""
    )
    if missing_config:
        message = "发现程序路径匹配但缺少 -config 参数的进程，无法确认配置归属；不会重复启动"
    return ScanResult(sorted(matches, key=lambda item: item.pid), uncertain, message)


def _capture_descendants(value: ProcessIdentity) -> set[ProcessIdentity]:
    process = _verified(value)
    if process is None:
        return set()
    result = {value}
    try:
        children = process.children(recursive=True)
    except _GONE:
        return set()
    for child in children:
        try:
            candidate = ProcessIdentity(child.pid, child.create_time())
            if _verified(candidate) is not None:
                result.add(candidate)
        except _GONE:
            continue
    return result


def _session_matches(value: ProcessIdentity, group: _Group) -> bool:
    try:
        return (
            _verified(value) is not None
            and os.getpgid(value.pid) == group.pgid
            and os.getsid(value.pid) == group.sid
        )
    except (*_GONE, *_DENIED):
        return False


def refresh_group(value: ProcessIdentity) -> None:
    """父进程存活期间定期调用，记住其组成员和后代，便于退出后安全回收。"""
    if os.name != "posix":
        # Windows 没有 POSIX 会话，保留可验证的进程树身份即可。
        try:
            descendants = _capture_descendants(value)
        except (*_GONE, *_DENIED, OSError):
            return
        with _lock:
            group = _groups.setdefault(value, _Group(value.pid, value.pid, {value}))
            group.members.update(descendants)
        return
    with _lock:
        group = _groups.get(value)
    if group is None:
        try:
            if (
                _verified(value) is None
                or os.getpgid(value.pid) != value.pid
                or os.getsid(value.pid) != value.pid
            ):
                return
        except (*_GONE, *_DENIED, OSError):
            return
        with _lock:
            group = _groups.setdefault(value, _Group(value.pid, value.pid, {value}))
    with _lock:
        known = set(group.members)
    if not any(_session_matches(member, group) for member in known):
        return
    found: set[ProcessIdentity] = set()
    try:
        for process in _processes():
            try:
                if os.getpgid(process.pid) != group.pgid or os.getsid(process.pid) != group.sid:
                    continue
                member = ProcessIdentity(process.pid, process.create_time())
                if member.created >= value.created and _verified(member) is not None:
                    found.add(member)
            except (*_GONE, *_DENIED, OSError):
                continue
    except (*_DENIED, OSError):
        pass
    for member in known | found:
        try:
            found.update(_capture_descendants(member))
        except (*_GONE, *_DENIED, OSError):
            continue
    # 扫描期间锚点也可能退出；失去全部原锚点后不接纳新见到的数字组成员。
    if any(_session_matches(member, group) for member in known):
        with _lock:
            group.members.update(found)


def _protected() -> set[int]:
    try:
        return {os.getpid(), *(parent.pid for parent in psutil.Process().parents())}
    except (*_GONE, *_DENIED):
        # 无法确认调用者的祖先进程时，宁可不发任何终止信号。
        raise ProcessControlError("无法确认调用者进程树，已取消进程结束操作") from None


def _signal(value: ProcessIdentity, *, force: bool, protected: set[int]) -> bool:
    try:
        process = _verified(value)
        if process is None:
            return False
        if value.pid in protected:
            raise ProcessControlError("拒绝结束管理程序自身或其祖先进程")
        if force:
            process.kill()
        elif os.name == "nt":
            # 对 CREATE_NEW_PROCESS_GROUP 的控制台程序优先发中断；不支持时退回
            # Windows 的进程终止。POSIX 使用 SIGTERM，宽限期后才会强制结束。
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT)
            except (OSError, ValueError):
                process.terminate()
        else:
            process.terminate()
        return True
    except _GONE:
        return False
    except (*_DENIED, OSError):
        raise ProcessControlError("权限不足，无法结束已确认的项目进程") from None


def _pending(values: set[ProcessIdentity] | list[ProcessIdentity]) -> list[ProcessIdentity]:
    try:
        return [value for value in values if _verified(value) is not None]
    except (*_DENIED, OSError):
        raise ProcessControlError("无法确认项目进程是否已经退出") from None


def terminate(identities: list[ProcessIdentity], grace: float = 10) -> None:
    """只结束仍匹配身份的进程及已确认后代；先请求退出，超时再强制结束。"""
    if not identities:
        return
    protected = _protected()
    targets = set(identities)
    if any(value.pid in protected and alive(value) for value in targets):
        raise ProcessControlError("拒绝结束管理程序自身或其祖先进程")
    deadline = time.monotonic() + max(0.0, grace)
    sent: set[ProcessIdentity] = set()
    while True:
        for root in identities:
            refresh_group(root)
            with _lock:
                if group := _groups.get(root):
                    targets.update(group.members)
        for value in list(targets):
            try:
                targets.update(_capture_descendants(value))
            except (*_DENIED, OSError):
                raise ProcessControlError("无法完整确认项目进程树，结束操作未完成") from None
        for value in targets - sent:
            _signal(value, force=False, protected=protected)
            sent.add(value)
        remaining = _pending(targets)
        if not remaining:
            return
        if time.monotonic() >= deadline:
            break
        time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
    for value in remaining:
        _signal(value, force=True, protected=protected)
    deadline = time.monotonic() + 2.0
    while _pending(remaining) and time.monotonic() < deadline:
        time.sleep(0.02)
    if _pending(remaining):
        raise ProcessControlError("仍有已确认的项目进程未退出")


def _unanchored_group_exists(value: ProcessIdentity) -> bool:
    """仅作告警检查；无身份锚点绝不结束新发现的组成员。"""
    try:
        # 明确看到 PID 被新进程占用时，那个新组不是原组。
        if psutil.Process(value.pid).create_time() != value.created:
            return False
    except _GONE:
        pass
    except _DENIED:
        raise ProcessControlError("无法确认原父进程身份") from None
    try:
        for process in _processes():
            try:
                if (
                    os.getpgid(process.pid) == value.pid
                    and os.getsid(process.pid) == value.pid
                    and _same_user(process)
                ):
                    if process.status() != psutil.STATUS_ZOMBIE:
                        return True
            except _GONE:
                continue
    except (*_DENIED, OSError):
        raise ProcessControlError("原父进程已退出，且无法确认残留进程组归属") from None
    return False


def terminate_group(pid: int, created: float, grace: float = 10) -> None:
    """结束新会话组；已退出父进程必须有先前记录的成员作为身份锚点。

    无锚点时不能把后来复用的数字 PGID 当作旧组。此函数不使用 killpg。
    """
    value = ProcessIdentity(pid, created)
    refresh_group(value)
    with _lock:
        group = _groups.get(value)
        members = set(group.members) if group else {value}
    terminate(list(members), grace)
    if os.name == "posix" and _unanchored_group_exists(value):
        raise ProcessControlError("原父进程已退出且没有已记录的存活成员，不能安全结束未知进程组")
    with _lock:
        _groups.pop(value, None)
