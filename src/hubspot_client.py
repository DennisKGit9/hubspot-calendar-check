"""Retrieve actual busy periods, never infer them from unbookable slots."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from .config import Config


@dataclass(frozen=True)
class BusyPeriod:
    start: datetime
    end: datetime


def _extract_busy(data: dict) -> list[tuple[int, int]]:
    users = data.get("allUsersBusyTimes") if isinstance(data, dict) else None
    if not isinstance(users, list) or not users:
        raise RuntimeError("Missing or empty allUsersBusyTimes; cannot establish calendar availability")
    out = []
    for user in users:
        if not isinstance(user, dict):
            raise RuntimeError("Invalid busy-time user record")
        if user.get("isOffline") is True:
            raise RuntimeError("HubSpot reports an offline calendar user; check calendar connection")
        arrays = [user[k] for k in ("busyTimes", "busyTimesUnmerged") if k in user]
        if not arrays or any(not isinstance(a, list) for a in arrays):
            raise RuntimeError("Missing or malformed busy-time arrays")
        for entry in (arrays[0] or next((a for a in arrays if a), [])):
            try:
                start, end = int(entry["start"]), int(entry["end"])
                if end <= start or start < 0:
                    raise ValueError("invalid interval")
                datetime.fromtimestamp(start / 1000, tz=timezone.utc)
                datetime.fromtimestamp(end / 1000, tz=timezone.utc)
            except (KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
                raise RuntimeError("Malformed busy period; refusing incomplete snapshot") from exc
            out.append((start, end))
    return out


def fetch_busy_periods(config: Config, session: requests.Session | None = None,
                       *, allow_empty: bool = False) -> list[BusyPeriod]:
    sess = session or requests.Session()
    token = os.environ.get("HUBSPOT_ACCESS_TOKEN", "").strip()
    headers = {"Accept": "application/json", "User-Agent": "Mozilla/5.0",
               "Referer": f"{config.referer_base.rstrip('/')}/{config.hubspot_slug}",
               "Origin": config.referer_base.rstrip("/")}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(3):
        try:
            seen = set()
            for month in range(config.months_ahead):
                if token:
                    url = ("https://api.hubapi.com/scheduler/2026-09/meetings/meeting-links/"
                           "book/availability-page/" + quote(config.hubspot_slug, safe=""))
                    params = {"monthOffset": month, "timezone": config.timezone}
                else:
                    url = config.availability_url(month)
                    params = None
                response = sess.get(url, params=params, headers=headers, timeout=30)
                if response.status_code != 200:
                    raise RuntimeError(f"HubSpot returned HTTP {response.status_code} for month {month}")
                data = response.json()
                users = data.get("allUsersBusyTimes") if isinstance(data, dict) else None
                print(f"Month {month}: response keys={sorted(data) if isinstance(data, dict) else type(data).__name__}; "
                      f"busy users={len(users) if isinstance(users, list) else 'missing'}")
                if isinstance(users, list):
                    for i, user in enumerate(users):
                        if isinstance(user, dict):
                            counts = {k: len(user[k]) if isinstance(user.get(k), list) else 'missing/invalid'
                                      for k in ("busyTimes", "busyTimesUnmerged")}
                            print(f"  User {i}: offline={user.get('isOffline')}; counts={counts}")
                seen.update(_extract_busy(data))
            if not seen and not allow_empty:
                raise RuntimeError("Zero raw busy periods across all months; refusing to publish without explicit override")
            return [BusyPeriod(datetime.fromtimestamp(a / 1000, tz=timezone.utc),
                               datetime.fromtimestamp(b / 1000, tz=timezone.utc))
                    for a, b in sorted(seen)]
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            print(f"HubSpot attempt {attempt + 1}/3 failed: {type(exc).__name__}: "
                  f"{str(exc) if isinstance(exc, RuntimeError) else 'request or JSON decoding failed'}")
            if attempt == 2:
                raise RuntimeError("HubSpot snapshot unavailable after three attempts; check calendar connection or authenticated API") from exc
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")
