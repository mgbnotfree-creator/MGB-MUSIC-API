"""Shared `yt-dlp -g` runner — supports cookies (file or env), proxy, and smart node detection."""

import asyncio
import base64
import logging
import os
import shutil
import time

from utils.subprocess_limit import subprocess_slot

logger = logging.getLogger("mgb_music_api.ytdlp")

_COOKIE_FILE_PATH = "/tmp/mgb_yt_cookies.txt"


def _resolve_cookie_file() -> str | None:
    """Return path to cookies.txt from COOKIES_CONTENT env var or local cookies.txt."""
    env_cookies = (os.environ.get("COOKIES_CONTENT") or os.environ.get("YT_COOKIES") or "").strip()
    if env_cookies:
        try:
            content = env_cookies
            if "# Netscape" not in content and "youtube.com" not in content:
                try:
                    decoded = base64.b64decode(content).decode("utf-8", errors="ignore")
                    if "youtube.com" in decoded or "# Netscape" in decoded:
                        content = decoded
                except Exception:
                    pass
            with open(_COOKIE_FILE_PATH, "w", encoding="utf-8") as f:
                f.write(content.replace("\r\n", "\n"))
            return _COOKIE_FILE_PATH
        except Exception as e:
            logger.warning(f"[YT-DLP] Failed writing COOKIES_CONTENT: {e}")

    for candidate in (
        os.environ.get("COOKIES_FILE", "").strip(),
        "cookies.txt",
        "/etc/secrets/cookies.txt",
    ):
        if candidate and os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
            return candidate
    return None


def _extra_ytdlp_args() -> list[str]:
    from config import YTDLP_PLAYER_CLIENTS, YTDLP_POT_URL
    args: list[str] = []

    if shutil.which("node"):
        args += ["--js-runtimes", "node", "--remote-components", "ejs:github"]

    cookie_file = _resolve_cookie_file()
    if cookie_file:
        args += ["--cookies", cookie_file]

    proxy = (os.environ.get("YTDLP_PROXY") or os.environ.get("YT_PROXY") or "").strip()
    if proxy:
        args += ["--proxy", proxy]

    clients = (YTDLP_PLAYER_CLIENTS or "").strip()
    if clients:
        args += ["--extractor-args", f"youtube:player_client={clients}"]
    elif not cookie_file:
        args += ["--extractor-args", "youtube:player_client=android_vr,ios,tv_embedded,web_embedded"]

    if (YTDLP_POT_URL or "").strip():
        args += ["--extractor-args", f"youtubepot-bgutilhttp:base_url={YTDLP_POT_URL.strip()}"]
    return args


async def _run(url: str, selector: str, extra: list[str], timeout: int, tag: str) -> str | None:
    cmd = [
        "yt-dlp",
        *_extra_ytdlp_args(),
        *extra,
        "-f", selector,
        "--no-playlist",
        "--no-warnings",
        "-g",
        url,
    ]
    start = time.time()
    process = None
    try:
        async with subprocess_slot:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        logger.error(f"[{tag}] TIMEOUT after {timeout}s — killing subprocess")
        if process is not None and process.returncode is None:
            try:
                process.kill()
                await process.wait()
            except Exception:
                pass
        return None
    except Exception as e:
        logger.error(f"[{tag}] Exception: {e}")
        return None

    elapsed = round(time.time() - start, 2)
    if process.returncode == 0 and stdout:
        logger.info(f"[{tag}] ✅ ({elapsed}s)")
        return stdout.decode().strip().split("\n")[0]

    err = stderr.decode().strip() if stderr else "no stderr"
    logger.error(f"[{tag}] ❌ exit={process.returncode} ({elapsed}s): {err[-400:]}")
    return None


async def resolve_g(
    url: str,
    selector: str,
    timeout: int = 40,
    tag: str = "YT-DLP",
) -> str | None:
    """Resolve one stream URL with yt-dlp."""
    return await _run(url, selector, [], timeout, tag)
