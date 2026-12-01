"""The registered rules as pure decisions: slots, per-stock amount, candidate groups, same-open settlement.

Standard library only (the fast commands use it through `daily.view`, which must import neither pandas nor
numpy). `settle` has two modes: exact (`whole_shares` false) repeats the backtest engine's arithmetic
operation for operation; the default mode trades whole shares with floored fees and taxes, sizing each
purchase to the whole shares its amount buys before funding exactly that cost.
"""
from __future__ import annotations

import json
import math

from twsig.backtest.spec import BUY_WAIT, MAX_POS
from twsig.config import CORE_ETF


def free_slots(held, pending) -> int:
    """Free position slots: the cap less the held codes and the waiting purchases not held yet."""
    held, pending = set(held), set(pending)
    return max(0, MAX_POS - len(held) - len(pending - held))


def decide(total, stock_val, share, held, pending, rebuy, entry):
    """Slots and candidate groups at a signal-day close (engine: "candidates, slots and the draw")."""
    held, pending = set(held), set(pending)
    amount = total * share / MAX_POS
    if stock_val >= total * share:
        return {"cap_reached": True, "free": 0, "amount": amount, "rebuy": [], "entry": [],
                "rebuy_slots": 0, "entry_slots": 0, "auto": []}
    free = free_slots(held, pending)
    busy = held | pending
    rb = sorted(set(rebuy) - busy)
    new = sorted(set(entry) - busy - set(rb))
    rebuy_slots = min(free, len(rb))
    entry_slots = min(free - rebuy_slots, len(new))
    auto = []
    if len(rb) <= free:
        auto += rb
    if len(new) <= free - rebuy_slots:
        auto += new
    return {"cap_reached": False, "free": free, "amount": amount, "rebuy": rb, "entry": new,
            "rebuy_slots": rebuy_slots, "entry_slots": entry_slots, "auto": auto}


def fee(amount, settings):
    """Whole-share broker fee: the minimum fee, or the floored percentage; nothing for no trade."""
    if amount <= 0:
        return 0
    return max(settings["fee_min"], math.floor(amount * settings["fee_rate"] * settings["fee_discount"]))


def sell_cost(amount, settings, core):
    """Whole-share cost of a sale: fee plus floored tax (ETF rate for the core)."""
    tax = settings["tax_etf"] if core else settings["tax_stock"]
    return fee(amount, settings) + math.floor(amount * tax)


def _max_shares(budget, price, settings):
    """Largest whole number of shares whose value plus fee fits in `budget`."""
    s = math.floor(budget / price)
    while s > 0 and s * price + fee(s * price, settings) > budget:
        s -= 1
    return max(s, 0)


def _min_sale(short, held, price, settings):
    """Fewest whole core shares whose net proceeds reach `short`, at most `held`."""
    n = max(1, math.ceil(short / price) - 1)
    while n < held and n * price - sell_cost(n * price, settings, True) < short:
        n += 1
    return min(n, held)


def _buy_whole(b, cash, core_shares, core_price, settings, sell_core, add):
    """One whole-share purchase: the whole shares `b["amount"]` buys (value plus fee within the amount), paid
    from cash first and the rest from the fewest 0050 shares whose net proceeds cover it. When cash and all the
    0050 cannot pay for that, the purchase is cut to what they can; a purchase of 0 shares sells nothing.
    Returns the new (cash, core_shares)."""
    o = b["price"]
    s = _max_shares(b["amount"], o, settings)
    can_sell = core_price is not None and core_shares > 0
    if can_sell:
        g = core_shares * core_price
        money = cash + g - sell_cost(g, settings, True)
    else:
        money = cash
    if s * o + fee(s * o, settings) > money:
        s = _max_shares(money, o, settings) if money > 0 else 0
    if s == 0:
        return cash, core_shares
    need = s * o + fee(s * o, settings)
    if cash < need:
        n = _min_sale(need - cash, core_shares, core_price, settings)
        cash += sell_core(n, "fund")
        core_shares -= n
    add("buy", b["code"], s, o, s * o, fee(s * o, settings), b["kind"])
    return cash - need, core_shares


def settle(cash, core_shares, core_price, core_in, sells, buys, settings):
    """Process one open in the registered order (a)-(d); returns the trades and the new cash and core shares."""
    exact = not settings["whole_shares"]
    fee_rate = settings["fee_rate"]
    buy_keep = 1.0 - fee_rate
    stock_keep = 1.0 - fee_rate - settings["tax_stock"]
    core_keep = 1.0 - fee_rate - settings["tax_etf"]
    core_ok = core_price is not None
    trades = []

    def add(side, code, shares, price, amount, cost, reason):
        trades.append({"side": side, "code": code, "shares": shares, "price": price,
                       "amount": amount, "cost": cost, "reason": reason})

    def sell_core(shares, reason):
        g = shares * core_price
        if exact:
            cost = g * (fee_rate + settings["tax_etf"])
            net = g * core_keep
        else:
            cost = sell_cost(g, settings, True)
            net = g - cost
        add("core_sell", "0050", shares, core_price, g, cost, reason)
        return net

    # (a) trend out: sell all 0050
    if core_ok and not core_in and core_shares > 0:
        cash += sell_core(core_shares, "trend")
        core_shares = 0.0 if exact else 0
    # (b) stock sales, in code order
    for s in sorted(sells, key=lambda x: x["code"]):
        g = s["shares"] * s["price"]
        if exact:
            cost, net = g * (fee_rate + settings["tax_stock"]), g * stock_keep
        else:
            cost = sell_cost(g, settings, False)
            net = g - cost
        add("sell", s["code"], s["shares"], s["price"], g, cost, "exit")
        cash += net
    # (c) purchases in turn: cash first, the shortfall from 0050 (whole shares: `_buy_whole`)
    for b in sorted(buys, key=lambda x: (x["signal_date"], 0 if x["kind"] == "rebuy" else 1, x["code"])):
        o = b["price"]
        if not exact:
            cash, core_shares = _buy_whole(b, cash, core_shares, core_price if core_ok else None, settings,
                                           sell_core, add)
            continue
        if cash >= b["amount"]:
            pay = b["amount"]
            cash -= pay
        else:
            pay = cash
            cash = 0.0
            short = b["amount"] - pay
            if core_ok and core_shares > 0:
                vc = core_shares * core_price
                g = short if vc > short else vc
                sold = g / core_price if vc > short else core_shares
                core_shares = core_shares - g / core_price if vc > short else 0.0
                pay += g * core_keep
                add("core_sell", "0050", sold, core_price, g, g * (fee_rate + settings["tax_etf"]), "fund")
        if pay <= 0.0:
            continue                           # nothing to pay with: no purchase, the order ends
        add("buy", b["code"], pay * buy_keep / o, o, pay, pay * fee_rate, b["kind"])
    # (d) remaining cash into 0050 when the core is in
    if core_ok and core_in:
        if exact:
            if cash > 0:
                add("core_buy", "0050", cash * buy_keep / core_price, core_price, cash, cash * fee_rate, "proceeds")
                core_shares += cash * buy_keep / core_price
                cash = 0.0
        elif cash >= settings["min_order"]:
            s = _max_shares(cash, core_price, settings)
            if s > 0:
                f = fee(s * core_price, settings)
                add("core_buy", "0050", s, core_price, s * core_price, f, "proceeds")
                core_shares += s
                cash -= s * core_price + f
    return {"trades": trades, "cash": cash, "core_shares": core_shares}


# ---- the plan file: what the registered rules say about the account on one day

CORE_NAME = "元大台灣50"
SUBSTITUTE = "回測替代品"            # evidence level of a new candidate: the backtest's stand-in for the user's pick
ENTRY_BASIS = "registrations/完整回測登記.md#候選股票"
IDEA_BASIS, IDEA_LEVEL = "idea", "點子"        # a purchase from the user's own idea
FORMAT = 1


def _first(entries, key):
    """The first non-null `key` of `entries` (None when there is none)."""
    return next((e[key] for e in entries if e.get(key) is not None), None)


def facts(state: dict, bk: dict, cands: dict, extra_closes: dict) -> dict:
    """The day's facts the rules decide on, from the daily state, the account book (`ledger.book`), the
    candidates (`daily.candidates.build`, same date) and the closes of other assets (`extra.closes`)."""
    if cands["date"] != state["date"]:
        raise ValueError(f"the candidates are for the date {cands['date']}, the state for {state['date']}")
    core, settings = CORE_ETF, bk["settings"]
    holding = {e["input"].get("id"): e for e in state["stocks"] if e["role"] == "holding"}
    by_code = {}
    for e in state["stocks"]:
        by_code.setdefault(e["code"], []).append(e)
    values, shares, priced, issues, lots_of = {}, {}, {}, set(), {}
    for lot in bk["lots"]:
        e = holding.get(lot["lot"])
        if e is None or e["code"] != lot["code"]:
            raise ValueError(f"the state has no holding entry for lot {lot['lot']} ({lot['code']})")
        code = lot["code"]
        px = e["close"] if e["close"] is not None else lot["cost"]
        values[code] = values.get(code, 0.0) + lot["shares"] * px
        shares[code] = shares.get(code, 0) + lot["shares"]
        priced[code] = priced.get(code, True) and e["close"] is not None
        lots_of.setdefault(code, []).append((lot, e))
        if e["status"] != "ok":
            issues.add((code, e["status"]))
    closes = {c: (_first(by_code[c], "close") if priced[c] else values[c] / shares[c]) for c in values}
    for i in bk["ideas"]:                  # the close of every active idea (a held code keeps its own entry)
        if i["code"] not in closes:        # an entry with as_of has a stale close: it never prices a purchase
            c = _first([e for e in by_code.get(i["code"], []) if e["role"] == "idea" and e["as_of"] is None],
                       "close")
            if c is not None:
                closes[i["code"]] = c
    core_val = values.get(core, 0.0)
    stock_val = sum(v for c, v in values.items() if c != core)

    others = []
    for o in bk["others"]:
        x = extra_closes.get(o["key"])
        if x is not None and o["shares"] is not None:
            v = o["shares"] * x["close"]
        else:
            v = o["value"] if o["value"] is not None else 0.0
        others.append({"key": o["key"], "name": o["name"], "value": float(v)})
    other_val = sum((o["value"] for o in others), 0.0)

    held = sorted(c for c in values if c != core)
    names = {x["code"]: x["name"] for x in cands["ranking"] + cands["entry"]}
    sessions = cands["sessions"]
    pending = []
    for p in bk["picks"]:
        if p["plan_date"] not in sessions[-BUY_WAIT:-1]:
            continue                   # today's pick is the view's; an older one has expired
        if p["code"] in values:
            continue                   # held: bought, whatever the buy's source (pending never overlaps held)
        age = len(sessions) - 1 - sessions.index(p["plan_date"])
        mine = by_code.get(p["code"], [])
        px = _first([e for e in mine if e["as_of"] is None], "close")    # a stale close never prices a purchase
        pending.append({"code": p["code"], "name": _first(mine, "name") or names.get(p["code"])
                        or cands.get("names", {}).get(p["code"], ""),
                        "kind": p["kind"], "amount": p["amount"], "signal_date": p["plan_date"],
                        "close": px if px is not None else cands["closes"].get(p["code"]),
                        "sessions_left": BUY_WAIT - age, "idea": p["idea"]})
    pending.sort(key=lambda x: (x["signal_date"], x["code"]))

    sells = []
    for code in held:
        if code in bk["managed"]:
            continue
        hit = [(lot, e) for lot, e in lots_of[code]       # data_behind: the exit of the last day its market reaches
               if e["status"] in ("ok", "data_behind") and e["exit"] is not None
               and e["exit"]["breached_on"] is not None]
        if not hit:
            continue
        e = hit[0][1]
        n = sum(lot["shares"] for lot, _ in hit)
        sells.append({"code": code, "name": e["name"], "market": e["market"], "lots": [lot["lot"] for lot, _ in hit],
                      "shares": n, "lot_shares": {lot["lot"]: lot["shares"] for lot, _ in hit}, "close": e["close"], "amount": n * e["close"],
                      "signal_date": min(x["exit"]["breached_on"] for _, x in hit),
                      "breached_at_entry": any(x["exit"]["breached_at_entry"] for _, x in hit), "tested": e["tested"],
                      "as_of": e["as_of"]})

    rebuy = sorted({e["code"] for e in state["stocks"] if e["role"] == "sold" and e["status"] == "ok"
                    and e["rebuy"] is not None and e["rebuy"]["met_today"]})
    trend = state["market"]["trend"]
    core_close = _first([e for _, e in lots_of.get(core, [])], "close")
    return {"date": state["date"], "cash": bk["cash"], "core_val": core_val, "stock_val": stock_val,
            "other_val": other_val, "total": bk["cash"] + core_val + stock_val + other_val,
            "held": held, "pending": pending, "rebuy": rebuy, "entry": [c["code"] for c in cands["entry"]],
            "core_out_same": bool(settings["trend_rule"] and trend["out"]),
            "core_out_next": bool(settings["trend_rule"] and trend["out_if_month_ends_today"]),
            "core_close": core_close if core_close is not None else cands["core_close"],
            "core_shares": shares.get(core, 0), "closes": closes, "others": others,
            "issues": [{"code": c, "status": s} for c, s in sorted(issues)], "sells": sells}


def basis_level(kind: str, rules: dict) -> dict:
    """{"basis", "level"} of a purchase of `kind` (design 六, 「每一項的依據」): the one table for candidates and
    waiting purchases."""
    basis, level = {"rebuy": ("rules.exit.rebuy", rules["exit"]["rebuy_level"]), "entry": (ENTRY_BASIS, SUBSTITUTE),
                    "idea": (IDEA_BASIS, IDEA_LEVEL)}[kind]
    return {"basis": basis, "level": level}


def build(state: dict, bk: dict, cands: dict, extra_closes: dict, rules: dict) -> dict:
    """The plan file (format 1) for the state's date: sales, slots, candidates and the values they rest on."""
    if state["rules_version"] != rules["version"]:
        raise ValueError(f"the state was built with rules {state['rules_version']}, not {rules['version']}")
    f = facts(state, bk, cands, extra_closes)
    settings = bk["settings"]
    d = decide(f["total"], f["stock_val"], settings["stock_share"], f["held"], [p["code"] for p in f["pending"]],
               f["rebuy"], f["entry"])
    sold = {e["code"]: e for e in state["stocks"] if e["role"] == "sold"}
    entry = {c["code"]: c for c in cands["entry"]}
    candidates = []
    for code in d["rebuy"]:
        e = sold[code]
        candidates.append({"code": code, "name": e["name"], "market": e["market"], "kind": "rebuy",
                           "close": e["close"], "rank_pct": (e["revenue"] or {}).get("rank_pct"),
                           **basis_level("rebuy", rules),
                           "tested": e["tested"], "auto": code in d["auto"]})
    for code in d["entry"]:
        c = entry[code]
        candidates.append({"code": code, "name": c["name"], "market": "twse", "kind": "entry", "close": c["close"],
                           "rank_pct": c["rank_pct"], **basis_level("entry", rules), "tested": True,
                           "auto": code in d["auto"]})
    pending_codes = {p["code"] for p in f["pending"]}
    return {
        "format": FORMAT, "date": f["date"], "final": state["final"], "provisional": state["provisional"],
        "rules_version": rules["version"], "data_through": state["data_through"], "settings": dict(settings),
        "totals": {"cash": f["cash"], "core": f["core_val"], "stocks": f["stock_val"], "other": f["other_val"],
                   "total": f["total"]},
        "core": {"code": CORE_ETF, "name": CORE_NAME, "close": f["core_close"], "shares": f["core_shares"],
                 "out_same_month": f["core_out_same"], "out_next_month": f["core_out_next"],
                 "level": rules["trend"]["level"]},
        "sells": [{**s, "basis": "rules.exit", "level": rules["exit"]["level"]} for s in f["sells"]],
        "held": f["held"],
        "pending": [{**p, **basis_level(p["kind"], rules)} for p in f["pending"]],
        "slots": {"max": MAX_POS, "held": len(f["held"]), "pending": len(pending_codes - set(f["held"])),
                  "free": d["free"], "cap_reached": d["cap_reached"], "amount": d["amount"],
                  "rebuy_slots": d["rebuy_slots"], "entry_slots": d["entry_slots"]},
        "candidates": candidates,
        "actions": sorted(cands.get("actions") or [], key=lambda a: (a["code"], a["market"], a["kind"], a["date"])),
        "issues": f["issues"], "closes": f["closes"], "others": f["others"],
        "shaken_out_share": rules["exit"]["shaken_out_share"],
    }


def dumps(p: dict) -> str:
    """The file form of the plan: canonical JSON (sorted keys, UTF-8, no NaN) with a trailing newline."""
    return json.dumps(p, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
