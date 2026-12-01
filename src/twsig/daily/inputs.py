"""The user's input file: settings, holdings (one row per purchase), sold stocks and ideas.

The format is defined in docs/每日狀態格式.md. `load` checks everything and reports every problem with
its position (e.g. `holdings[1].price`); nothing is guessed or corrected.
"""
from __future__ import annotations

import datetime
import json
import math
import re
from pathlib import Path

DEFAULT_SETTINGS = {"trend_rule": False, "stock_share": 0.2}
TOP = ("settings", "holdings", "sold", "ideas")
FIELDS = {"holdings": ("code", "buy_date", "shares", "price"),
          "sold": ("code", "sell_date"),
          "ideas": ("code", "date", "source", "reason", "wrong_if")}
OPTIONAL = ("id",)                      # an optional text label of a row, echoed in the state
_CODE = re.compile(r"^\S+$")


class InputError(ValueError):
    """The input file has problems; `problems` lists them, one line each, with their positions."""

    def __init__(self, problems: list):
        super().__init__("\n".join(problems))
        self.problems = list(problems)


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def is_date(x) -> bool:
    if not isinstance(x, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
        return False
    try:
        datetime.date.fromisoformat(x)
    except ValueError:
        return False
    return True


def _check_field(key: str, v) -> "str | None":
    if key == "code":
        return None if isinstance(v, str) and _CODE.match(v) else "must be a non-empty text without spaces"
    if key in ("buy_date", "sell_date", "date"):
        return None if is_date(v) else "must be a date YYYY-MM-DD"
    if key in ("shares", "price"):
        return None if _number(v) and v > 0 else "must be a number > 0"
    return None if isinstance(v, str) else "must be text"        # source, reason, wrong_if


def _check_settings(s, out: list) -> None:
    if not isinstance(s, dict):
        out.append("settings: must be an object")
        return
    if "trend_rule" in s and not isinstance(s["trend_rule"], bool):
        out.append("settings.trend_rule: must be true or false")
    if "stock_share" in s and not (_number(s["stock_share"]) and 0 <= s["stock_share"] <= 1):
        out.append("settings.stock_share: must be a number from 0 to 1")
    out.extend(f"settings.{k}: unknown key" for k in s if k not in DEFAULT_SETTINGS)


def _check_list(name: str, rows, out: list) -> None:
    if not isinstance(rows, list):
        out.append(f"{name}: must be a list")
        return
    for i, row in enumerate(rows):
        at = f"{name}[{i}]"
        if not isinstance(row, dict):
            out.append(f"{at}: must be an object")
            continue
        for key in FIELDS[name]:
            if key not in row:
                out.append(f"{at}.{key}: missing")
            else:
                msg = _check_field(key, row[key])
                if msg:
                    out.append(f"{at}.{key}: {msg}")
        if "id" in row and not isinstance(row["id"], str):
            out.append(f"{at}.id: must be text")
        out.extend(f"{at}.{k}: unknown key" for k in row if k not in FIELDS[name] + OPTIONAL)


def check(obj) -> list:
    """Every problem of an already-parsed input object, in file order (empty: valid)."""
    if not isinstance(obj, dict):
        return ["file: must be a JSON object"]
    out = [f"{k}: unknown key" for k in obj if k not in TOP]
    if "settings" in obj:
        _check_settings(obj["settings"], out)
    if "holdings" not in obj:
        out.append("holdings: missing")
    for name in FIELDS:
        if name in obj:
            _check_list(name, obj[name], out)
    return out


def load(path) -> dict:
    """The input file at `path` with defaults filled in: {settings, holdings, sold, ideas}.

    Raises `InputError` (a ValueError) listing every problem with its position."""
    try:
        obj = json.loads(Path(path).read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        raise InputError(["file: not UTF-8"]) from None
    except json.JSONDecodeError as e:
        raise InputError([f"file: not valid JSON (line {e.lineno} column {e.colno}: {e.msg})"]) from None
    return from_obj(obj)


def from_obj(obj) -> dict:
    """An already-parsed input object, checked (`InputError` listing every problem) and with the defaults
    filled in: {settings, holdings, sold, ideas}, exactly as `load` gives it for a file holding `obj`."""
    problems = check(obj)
    if problems:
        raise InputError(problems)
    return {"settings": {**DEFAULT_SETTINGS, **obj.get("settings", {})},
            "holdings": obj["holdings"], "sold": obj.get("sold", []), "ideas": obj.get("ideas", [])}
