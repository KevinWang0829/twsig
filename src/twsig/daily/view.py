"""The open items of a stored plan: what is still to be done at the next open, from the plan file and the
account book alone. No market data is read, so the list can be redone the moment a trade is recorded.

The module computes no rule: it filters the plan's lines against the book and hands what remains to
`plan.settle`, the one place where a same-open settlement is worked out.

A planned sale is decided lot by lot (per-lot exits differ, so a row may name only some lots of a code). A lot of
the row still on the book counts its shares now; a closed lot (`closed_lots`) counts 0; a lot gone from the book
(a voided entry) adds the shares the plan file gave it (`lot_shares`; an older file: the row's shares less the
lots still held) to what is owed, and the owed shares are listed only up to what the code holds outside the row's
lots, with an issue `changed_since_plan` (the entry was corrected after the plan). Other lots of the code are never
listed by the row. With nothing to list the sale is done when no lot of the row vanished, or when one vanished and
the code was sold out on or after the plan date (voided, entered again and sold); otherwise it disappears, neither
listed nor done: the book says no such holding was ever sold and nothing is left to sell.

Prices are the plan's closes. A held code missing from the plan's `closes` (bought after the plan date) is valued
at the price of its buy event; the other assets are valued at the plan's `others`. An automatic candidate with no
pick event of its own counts as ticked unless the book lists its (code, plan_date) in `unpicks`, and only while a
place is left after the held codes, the waiting purchases and the day's explicit picks (a pick without a price
too), buy-backs before new candidates and then in code order (ruling R30: the plan set `auto` at its close and did
not count a pick made later for the same day); a waiting purchase of the plan's `pending`
likewise is not listed (nor counted in the free slots) once the book lists its (code, signal_date) in `unpicks`,
unless it was bought anyway (then it is done). An idea pick is priced from the plan's `closes`;
without a price it is left out and reported in `issues` as `no_price`.

An idea pick and a candidate pick share the free places: a buy-back or new candidate can be ticked only while a
free place is left, and each kind's places left (`rebuy_left`, `entry_left`) are at most `free`. A purchase asked
for takes its place whether or not the plan has a price for it: a pick reported as `no_price` counts in `free` like
an open purchase (it has no amount, so the allocation and the funding leave it out).
"""
from __future__ import annotations

from twsig.config import CORE_ETF
from twsig.daily import plan as rules

FORMAT = 1
IDEA_BASIS, IDEA_LEVEL = rules.IDEA_BASIS, rules.IDEA_LEVEL
PICK_KINDS = ("entry", "rebuy", "idea")


def _held(bk: dict) -> dict:
    """Shares held per code, from the lots left on the book."""
    out = {}
    for lot in bk["lots"]:
        out[lot["code"]] = out.get(lot["code"], 0) + lot["shares"]
    return out


def _bought(bk: dict, plan_date: str) -> dict:
    """code -> kind of the lots bought for the plan of `plan_date` (0050 is never a purchase of the list)."""
    return {lot["code"]: lot["source"]["kind"] for lot in bk["lots"]
            if lot["source"]["plan_date"] == plan_date and lot["code"] != CORE_ETF}


def _ticked(plan: dict, bk: dict) -> dict:
    """code -> kind of every ticked candidate of the plan's day: picked, automatic (not unpicked) or already bought
    (a lot for this plan, or the code held now whatever its source)."""
    d = plan["date"]
    unp = {(u["code"], u["plan_date"]) for u in bk["unpicks"]}
    out = {code: kind for code, kind in _bought(bk, d).items()}
    held = _held(bk)
    for c in plan["candidates"]:
        if c["code"] in held:
            out.setdefault(c["code"], c["kind"])
    for p in bk["picks"]:
        if p["plan_date"] == d:
            out.setdefault(p["code"], p["kind"])
    autos = _buys(plan, bk)[3]
    for c in plan["candidates"]:
        if c["code"] in autos:
            out.setdefault(c["code"], c["kind"])
    return out


def _auto_order(plan: dict) -> list:
    """The plan's automatic candidates in the order they take the places left: buy-backs first, then code order."""
    return sorted((c for c in plan["candidates"] if c["auto"]), key=lambda c: (c["kind"] != "rebuy", c["code"]))


def _buys(plan: dict, bk: dict) -> "tuple[list, list, list, set]":
    """(open purchases, done ids, issues, counted automatic candidates): the plan's pending buys, today's picks
    and the automatic candidates that still have a place (ruling R30)."""
    d = plan["date"]
    cand = {c["code"]: c for c in plan["candidates"]}
    unp = {(u["code"], u["plan_date"]) for u in bk["unpicks"]}
    picked = {p["code"]: p for p in bk["picks"] if p["plan_date"] == d}
    sources = {i["id"]: i["source"] for i in bk["ideas"]}
    held = _held(bk)
    todo, done, issues, seen = [], [], [], set()

    def bought(code):
        """A purchase is done once the code is held, whatever the source of the buy."""
        if code in held and code not in seen:
            seen.add(code)
            done.append("buy:" + code)
        return code in held

    def add(code, kind, amount, price, signal_date, name, left, row, idea):
        """`row`: the plan's line the purchase comes from (a waiting purchase or a candidate), whose basis and
        level it carries; a pick of today's plan from an idea has none and is marked as an idea."""
        if kind == "idea" and (row is None or row.get("kind") != "idea"):
            row = {"basis": IDEA_BASIS, "level": IDEA_LEVEL}
        row = row or {}
        seen.add(code)
        if price is None:
            issues.append({"code": code, "status": "no_price"})
            return
        todo.append({"code": code, "kind": kind, "amount": amount, "price": price, "signal_date": signal_date,
                     "name": name, "basis": row.get("basis", ""), "level": row.get("level", ""),
                     "tested": None if kind == "idea" else row.get("tested"), "sessions_left": left,
                     "source": sources.get(idea) if kind == "idea" else None})

    for p in plan["pending"]:
        if p["code"] in seen:
            continue
        if p["code"] in _bought(bk, p["signal_date"]):
            seen.add(p["code"])
            done.append("buy:" + p["code"])
        elif not bought(p["code"]) and (p["code"], p["signal_date"]) not in unp:
            add(p["code"], p["kind"], p["amount"], p["close"], p["signal_date"], p["name"], p["sessions_left"], p,
                p["idea"])
    for code in sorted(_bought(bk, d)):
        if code not in seen:
            seen.add(code)
            done.append("buy:" + code)
    for code in sorted(picked):
        if code not in seen and not bought(code):
            p, c = picked[code], cand.get(code)
            price = c["close"] if c is not None else plan["closes"].get(code)
            add(code, p["kind"], p["amount"], price, d, c["name"] if c else "", None, c, p["idea"])
    autos = set()
    for c in _auto_order(plan):
        if c["code"] in seen or (c["code"], d) in unp or bought(c["code"]):
            continue
        if _free(plan, bk, todo, issues) <= 0:      # the place went to a pick of the day (an idea pick, say)
            continue
        autos.add(c["code"])
        add(c["code"], c["kind"], plan["slots"]["amount"], c["close"], d, c["name"], None, c, None)
    return todo, done, issues, autos


def _asked(todo: list, issues: list) -> set:
    """Every purchase asked for and not held yet: the open purchases and the picks the plan has no price for
    (`_buys` puts a code in one or the other, never both)."""
    return {b["code"] for b in todo} | {i["code"] for i in issues if i["status"] == "no_price"}


def _free(plan: dict, bk: dict, todo: list, issues: list) -> int:
    held = {c for c in _held(bk) if c != CORE_ETF}
    if plan["slots"]["cap_reached"]:
        return 0
    return rules.free_slots(held, _asked(todo, issues))


def _value_price(plan: dict, bk: dict) -> dict:
    """code -> the price a held code is valued at: the plan's close, else the price of its (latest) lot."""
    px = {}
    for lot in bk["lots"]:
        px[lot["code"]] = lot["cost"]
    px.update({c: v for c, v in plan["closes"].items() if v is not None})
    core = plan["core"]["close"]
    if core is not None:
        px[CORE_ETF] = core
    return px


def _mix(cash, core, stocks, other) -> dict:
    """Each part's share of the total; a share below 1e-12 in size (float residue of sums) is exactly 0.0."""
    total = cash + core + stocks + other
    if total <= 0:
        return {"stocks": 0.0, "core": 0.0, "cash": 1.0, "other": 0.0}
    out = {"stocks": stocks / total, "core": core / total, "cash": cash / total, "other": other / total}
    return {k: 0.0 if abs(v) < 1e-12 else v for k, v in out.items()}


def build(plan: dict, bk: dict, next_session: str) -> dict:
    """The open items for the open of `next_session`; `bk` is the book now (`ledger.book(events)`, no `asof`)."""
    d, settings = plan["date"], plan["settings"]
    core_out = bool(plan["core"]["out_next_month"] if next_session[:7] != d[:7] else plan["core"]["out_same_month"])
    held = _held(bk)
    lot_shares = {lot["lot"]: lot["shares"] for lot in bk["lots"]}
    skipped_keys = {(s["code"], s["plan_date"]) for s in bk["skips"]}

    closed = set(bk["closed_lots"])
    sold_on = {x["code"]: x["sell_date"] for x in bk["sold"]}
    sells, done, skipped, changed = [], [], [], []
    for s in plan["sells"]:
        code = s["code"]
        n = sum(lot_shares.get(x, 0) for x in s["lots"])          # shares left in the row's own lots
        vanished = [x for x in s["lots"] if x not in lot_shares and x not in closed]
        fill = 0
        if vanished:
            at_plan = s.get("lot_shares")
            if at_plan is not None:
                owed = sum(at_plan.get(x, 0) for x in vanished)
            else:                                      # an older plan file: what the row had, less what is left
                owed = max(0, s["shares"] - n)
            fill = min(owed, held.get(code, 0) - n)    # never more than the code holds outside the row's lots
            fill = max(fill, 0)
        n += fill
        if n <= 0:
            if not vanished or (code in sold_on and sold_on[code] >= d):
                done.append("sell:" + code)            # every lot of the row is sold down, or voided and sold out
            continue                                   # else a voided lot and nothing left: nothing to list or tick off
        if (code, d) in skipped_keys:
            skipped.append("sell:" + code)
        elif code not in bk["managed"]:
            if fill > 0:                               # a lot of the row was voided and entered again
                changed.append({"code": code, "status": "changed_since_plan"})
            sells.append({**s, "shares": n, "price": s["close"]})
    todo, bought, issues, _ = _buys(plan, bk)
    done += bought

    core_close = plan["core"]["close"]
    core_shares = held.get(CORE_ETF, 0)
    res = rules.settle(bk["cash"], core_shares, core_close, not core_out, sells,
                       [{"code": b["code"], "kind": b["kind"], "amount": b["amount"], "price": b["price"],
                         "signal_date": b["signal_date"]} for b in todo], {**settings, "whole_shares": True})
    by_sell = {s["code"]: s for s in sells}
    by_buy = {b["code"]: b for b in todo}
    items, core_item = [], {}
    for t in res["trades"]:
        code = t["code"]
        if t["side"] == "sell":
            s = by_sell[code]
            extra = {"name": s["name"], "basis": s["basis"], "level": s["level"], "tested": s["tested"],
                     "signal_date": s["signal_date"], "sessions_left": None, "source": None}
            items.append({"id": "sell:" + code, "action": "sell", "code": code, **_money(t), **extra})
        elif t["side"] == "buy":
            b = by_buy[code]
            extra = {"name": b["name"], "basis": b["basis"], "level": b["level"], "tested": b["tested"],
                     "signal_date": b["signal_date"], "sessions_left": b["sessions_left"], "source": b["source"]}
            items.append({"id": "buy:" + code, "action": "buy", "code": code, **_money(t), **extra})
        else:
            # whole shares never sell and buy 0050 at one open (`plan.settle`): one `core` line, the
            # several fundings of purchases added up
            if core_item:
                for k in ("shares", "amount", "cost"):
                    core_item[k] += t[k]
                continue
            trend = t["reason"] == "trend"
            core_item.update({"id": "core", "action": "sell" if t["side"] == "core_sell" else "buy", "code": CORE_ETF,
                              **_money(t), "name": plan["core"]["name"],
                              "basis": "rules.trend" if trend else "rules.core",
                              "level": plan["core"]["level"] if trend else "", "tested": None,
                              "signal_date": d, "sessions_left": None, "source": None})
            items.append(core_item)

    px = _value_price(plan, bk)
    other = float(sum(o["value"] for o in plan["others"]))
    stocks_now = sum(n * px[c] for c, n in held.items() if c != CORE_ETF)
    core_now = core_shares * px.get(CORE_ETF, 0.0)
    now = _mix(bk["cash"], core_now, stocks_now, other)
    stocks_after = stocks_now
    for it in items:
        if it["code"] == CORE_ETF:
            continue
        stocks_after += it["amount"] if it["action"] == "buy" else -it["shares"] * px.get(it["code"], it["price"])
    after_core = res["core_shares"] * (core_close if core_close is not None else px.get(CORE_ETF, 0.0))
    after = _mix(res["cash"], after_core, max(stocks_after, 0.0), other)

    ticked = _ticked(plan, bk)
    free = _free(plan, bk, todo, issues)
    # a kind's places left never exceed the free places: an idea pick takes a free place too
    left = {k: max(0, min(free, plan["slots"][k + "_slots"] - sum(1 for v in ticked.values() if v == k)))
            for k in ("rebuy", "entry")}
    cands = []
    for c in plan["candidates"]:
        cands.append({**c, "picked": c["code"] in ticked,
                      "can_pick": can_pick(plan, bk, c["code"], c["kind"]) is None})
    return {"format": FORMAT, "plan_date": d, "final": plan["final"], "provisional": plan["provisional"],
            "for_open": next_session, "core_out": core_out, "items": items,
            "est_cost": float(sum(i["cost"] for i in items)), "has_sells": any(i["action"] == "sell" and i["reason"] == "exit" for i in items),
            "shaken_out_share": plan["shaken_out_share"], "done": done, "skipped": skipped, "candidates": cands,
            "slots": {"free": free, "rebuy_left": left["rebuy"], "entry_left": left["entry"],
                      "amount": plan["slots"]["amount"]},
            "allocation": {"now": now, "after": after}, "actions": plan["actions"],
            "issues": list(plan["issues"]) + changed + issues}


def _money(t: dict) -> dict:
    return {"shares": t["shares"], "price": t["price"], "amount": t["amount"], "cost": t["cost"],
            "reason": t["reason"]}


def can_pick(plan: dict, bk: dict, code: str, kind: str) -> "str | None":
    """None when `code` can be ticked as `kind` for this plan, otherwise the reason (one English line)."""
    if kind not in PICK_KINDS:
        return f"kind {kind!r} is not one of {', '.join(PICK_KINDS)}"
    ticked = _ticked(plan, bk)
    if kind in ("rebuy", "entry"):
        c = next((c for c in plan["candidates"] if c["code"] == code), None)
        if c is None:
            return f"{code} is not a candidate of the plan"
        if c["kind"] != kind:
            return f"{code} is a {c['kind']} candidate, not {kind} (kind mismatch)"
        if code in ticked:
            return f"{code} is already picked"
        if sum(1 for v in ticked.values() if v == kind) >= plan["slots"][kind + "_slots"]:
            return f"no slot left for {kind}"
        todo, _, issues, _ = _buys(plan, bk)
        if _free(plan, bk, todo, issues) <= 0:         # the place may have gone to an idea pick
            return "no free slot"
        return None
    if code not in {i["code"] for i in bk["ideas"]}:
        return f"{code} is not an idea on the book"
    if code in _held(bk):
        return f"{code} is held"
    todo, _, issues, _ = _buys(plan, bk)
    if code in ticked or code in _asked(todo, issues):
        return f"{code} is already picked or pending"
    if plan["slots"]["cap_reached"]:
        return "the stock cap is reached"
    if _free(plan, bk, todo, issues) <= 0:
        return "no free slot"
    return None
