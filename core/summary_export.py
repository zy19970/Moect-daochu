"""Manual, single-file Markdown export using the existing Moect exporter."""
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from wx4 import WECHAT_TIME_ZONE
from .exporting import export_session, markdown_escape
from .version import APP_NAME


def time_range(now=None, period="today", start=None, end=None):
    now = (now or datetime.now(WECHAT_TIME_ZONE)).astimezone(WECHAT_TIME_ZONE).replace(microsecond=0)
    midnight = now.replace(hour=0, minute=0, second=0)
    if period in ("today", "3d", "7d"):
        first = midnight - timedelta(days={"today": 0, "3d": 2, "7d": 6}[period])
        last = now
    elif period == "yesterday":
        first, last = midnight - timedelta(days=1), midnight - timedelta(seconds=1)
    elif period == "custom":
        def parse(value):
            if not isinstance(value, str) or "T" not in value:
                raise ValueError("请选择完整的起止时间")
            result = datetime.fromisoformat(value)
            if result.tzinfo is not None:
                raise ValueError("自定义时间应为北京时间")
            return result.replace(tzinfo=WECHAT_TIME_ZONE, microsecond=0)
        first, last = parse(start), parse(end)
    else:
        raise ValueError("不支持的时间范围")
    if first > last:
        raise ValueError("开始时间不能晚于结束时间")
    return int(first.timestamp()), int(last.timestamp())


def normalize_blacklists(value):
    if not isinstance(value, dict):
        return {}
    return {key: list(dict.fromkeys(item for item in items if isinstance(item, str) and item))
            for key, items in value.items() if isinstance(key, str) and isinstance(items, list)}


def sessions_in_range(archive, bounds, *, requested=None, check=lambda: None):
    """Keep archive order and blacklisted sessions; never rely on last_time."""
    start, end = bounds
    rows = []
    for session in archive.sessions():
        check()
        if requested is not None and session['username'] not in requested:
            continue
        if archive.has_messages_in_range(session['username'], start, end, cancel=check):
            rows.append(session)
    return rows


def stamp(value):
    return datetime.fromtimestamp(value, WECHAT_TIME_ZONE).strftime("%Y-%m-%d %H:%M:%S")


def write_summary(archive, sessions, bounds, output, assets, check, progress, *, demo=False, requested_at=None):
    """Stage all sessions, then publish a single complete file. No deduplication."""
    start, end = bounds
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    now = requested_at or datetime.now(WECHAT_TIME_ZONE)
    options = {"format": "md", "start": start, "end": end, "kind": "all",
               "quick_export": True, "include_system_messages": True,
               "allow_remote_media": False, "include_avatars": False, "demo": demo}
    total = 0
    with tempfile.TemporaryDirectory(prefix=".summary_", dir=output) as temp:
        root = Path(temp)
        combined = root / "summary.md"
        with combined.open("w", encoding="utf-8", newline="\n") as writer:
            writer.write("# 微信聊天记录汇总\n\n")
            if demo:
                writer.write("演示数据（虚构）\n\n")
            writer.write(f"导出请求时间：{now.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                         f"消息范围：{stamp(start)} 至 {stamp(end)}（北京时间 UTC+8）\n\n"
                         f"会话数量：{len(sessions)}\n\n")
            for index, session in enumerate(sessions):
                check()
                with tempfile.TemporaryDirectory(prefix="session_", dir=root) as child:
                    record = export_session(archive, session, options, Path(child), assets,
                                            lambda _: check(), check)
                    total += record["count"]
                    name = markdown_escape(str(session["display"]).replace("\n", " ").replace("\r", " "))
                    writer.write(f"## {index + 1}. {name}\n\n"
                                 f"会话类型：{'群聊' if session.get('is_group') else '个人或其他会话'}\n\n")
                    if record["count"]:
                        with Path(record["path"]).open(encoding="utf-8") as reader:
                            # Match the exact upstream header even for names containing newlines.
                            heading = '# ' + markdown_escape(session['display']) + '\n'
                            heading += ('演示数据 · ' if demo else '') + '由 ' + APP_NAME + ' 导出\n\n'
                            heading = heading.replace('\r\n', '\n').replace('\r', '\n')
                            if reader.read(len(heading)) != heading:
                                raise ValueError('原有 Markdown 导出格式已变化，请检查汇总兼容性。')
                            while True:
                                check()
                                chunk = reader.read(65536)
                                if not chunk:
                                    break
                                writer.write(chunk)
                    else:
                        writer.write("此时间范围内无消息。\n\n")
                progress(index + 1, total)
            writer.write(f"\n消息总数：{total}\n")
        check()
        stem = "微信消息汇总_" + now.strftime("%Y-%m-%d_%H-%M-%S") + ("_演示" if demo else "")
        # Keep previous exports; random suffix also prevents concurrent task collisions.
        target = output / (stem + "_" + uuid4().hex[:8] + ".md")
        while target.exists():
            target = output / (stem + "_" + uuid4().hex[:8] + ".md")
        os.rename(combined, target)
    return {"name": "微信消息汇总", "path": str(target), "format": "md", "count": total,
            "start_time": start, "end_time": end}
