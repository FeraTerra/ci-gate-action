"""Composite GitHub Action runner for Fera Terra C++23 L3 FIFO backtest & CI regression gate."""

from __future__ import annotations

import contextlib
import os
import subprocess
from typing import Any

from arenatwin.crash_packs import generate_crash_pack
from arenatwin.markout_analyzer import MarkoutAnalyzer
from arenatwin.proxy_gateway import SimulationSession
from arenatwin.shadow_clob import ArenaShadowClob


class _ReferenceMakerBot:
    """Parametric two-sided market maker for L3 FIFO Illusion-Gap scorecard previews."""

    def __init__(self, half_spread_ticks: int = 1) -> None:
        self.half_spread_ticks = max(1, min(10, int(half_spread_ticks)))
        self._seeded_claim = False

    def on_tick(
        self,
        sess: Any,
        spec: Any,
        best_bid_usd: float,
        best_ask_usd: float,
    ) -> None:
        if spec.kind == "claim" and not self._seeded_claim:
            with contextlib.suppress(Exception):
                sess.split_claim_position(spec.symbol, 2500.0)
            self._seeded_claim = True
        sess.cancel_all(spec.symbol)
        if best_bid_usd <= 0.0 or best_ask_usd <= 0.0:
            return
        extra = (self.half_spread_ticks - 1) * spec.tick_size
        bid_px = max(spec.tick_size, round(best_bid_usd - extra, 6))
        ask_px = round(best_ask_usd + extra, 6)
        if spec.kind == "claim":
            cap_px = (spec.claim_cap_ticks - 1) * spec.tick_size
            bid_px = min(cap_px - spec.tick_size, bid_px)
            ask_px = min(cap_px, max(bid_px + spec.tick_size, ask_px))
            sz = 180.0
        elif "BTC" in spec.symbol:
            sz = 0.20
        elif "ETH" in spec.symbol:
            sz = 2.0
        else:
            sz = 15.0
        sess.submit_order(symbol=spec.symbol, side="bid", price_usd=bid_px, size=sz, post_only=True)
        sess.submit_order(symbol=spec.symbol, side="ask", price_usd=ask_px, size=sz, post_only=True)


def write_output(key: str, val: str) -> None:
    out_path = os.environ.get("GITHUB_OUTPUT", "")
    if out_path:
        with open(out_path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={val}\n")


def append_summary(md: str) -> None:
    sum_path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if sum_path:
        with open(sum_path, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")


def run_builtin_scorecard(pack: str, cancel_ms: float, half_ticks: int) -> tuple[float, float, float, int, int, float, str]:
    pack_spec, steps = generate_crash_pack(name=pack, seed=42, steps=60)
    bot = _ReferenceMakerBot(half_spread_ticks=half_ticks)
    with ArenaShadowClob() as clob:
        spec = clob.register_market(
            symbol=pack_spec.symbol,
            venue=pack_spec.venue,
            kind=pack_spec.kind,
            tick_size=pack_spec.tick_size,
            lot_size=pack_spec.lot_size,
            initial_price_usd=steps[0].mid_usd,
            maker_fee_bps=pack_spec.maker_fee_bps,
            taker_fee_bps=pack_spec.taker_fee_bps,
            claim_cap_ticks=pack_spec.claim_cap_ticks,
        )
        sess = SimulationSession(
            clob,
            order_latency_ms=20.0,
            cancel_latency_ms=cancel_ms,
            virtual_clock=True,
            seed=42,
        )
        for st in steps:
            sess.advance_virtual_clock_to(st.offset_ms)
            bids = [(lvl.price_usd, lvl.size) for lvl in st.bids]
            asks = [(lvl.price_usd, lvl.size) for lvl in st.asks]
            sample = clob.sync_shadow_book(
                spec.market_id,
                bids,
                asks,
                fair_value_usd=st.fair_value_usd,
                ts_ms=st.offset_ms,
                funding_delta_phi=int(getattr(st, "funding_delta_phi", 0)),
            )
            sess.harvest_engine_fills()
            bot.on_tick(sess, spec, sample.best_bid_usd, sample.best_ask_usd)
            sess.advance_virtual_clock_to(st.offset_ms + 22.0)
            for sw in st.sweeps:
                norm_side = "bid" if sw.side.lower() in ("buy", "bid") else "ask"
                clob.execute_tape_sweep(
                    spec.market_id,
                    norm_side,
                    sw.price_usd,
                    sw.size,
                    is_toxic_sniper=sw.is_toxic_sniper,
                )
                sess.notify_market_print(spec.market_id, norm_side, sw.price_usd, sw.size)
                sess.harvest_engine_fills()
        total_dur_ms = steps[-1].offset_ms + 500.0
        sess.advance_virtual_clock_to(total_dur_ms)
        rep = MarkoutAnalyzer().analyze(
            spec_by_mid={spec.market_id: spec},
            orders=sess.all_orders,
            real_fills=sess.real_fills,
            naive_fills=sess.naive_fills,
            price_samples=clob.price_samples,
            venue=spec.venue,
            scenario_name=pack,
            tier="action",
            duration_ms=total_dur_ms,
            order_latency_ms=20.0,
            cancel_latency_ms=cancel_ms,
            symbols=[spec.symbol],
            funding_pnl_usd=clob.cumulative_funding_pnl_usd,
            liquidation_events=clob.liquidation_events,
        )
    m1s = next((m.mean_markout_bps for m in rep.markout_curve if m.horizon_ms == 1000), 0.0)
    return (
        rep.real_fifo_net_pnl_usd,
        rep.naive_paper_net_pnl_usd,
        rep.backtest_illusion_gap_usd,
        rep.cancel_lag_snipes,
        rep.queue_blocked_non_fills,
        m1s,
        spec.symbol,
    )


def _fmt_usd(val: float) -> str:
    if abs(val) < 0.005:
        return "+$0.00"
    return f"-${abs(val):,.2f}" if val < 0.0 else f"+${val:,.2f}"


def main() -> int:
    pack = os.environ.get("FT_PACK", "polymarket_news_shock").strip() or "polymarket_news_shock"
    cancel_ms = float(os.environ.get("FT_CANCEL_MS", "140") or "140")
    half_ticks = max(1, min(6, int(float(os.environ.get("FT_SPREAD_TICKS", "1") or "1"))))
    bot_py = os.environ.get("FT_BOT", "").strip()
    bot_cmd = os.environ.get("FT_BOT_CMD", "").strip()
    min_pnl = os.environ.get("FT_MIN_PNL", "-500.0").strip()
    max_snipes = os.environ.get("FT_MAX_SNIPES", "10").strip()
    lic_key = os.environ.get("FERATERRA_LICENSE_KEY", "").strip()

    real_pnl, naive_pnl, gap, snipes, qblocks, m1s, symbol = run_builtin_scorecard(pack, cancel_ms, half_ticks)
    write_output("real_pnl", f"{real_pnl:.2f}")
    write_output("naive_pnl", f"{naive_pnl:.2f}")
    write_output("illusion_gap", f"{gap:.2f}")

    deep_link = f"https://feraterra.app/tearsheet?scenario={pack}&cancel_ms={int(round(cancel_ms))}&order_ms=20&spread={half_ticks}"
    mode_badge = "Strict CI Gate (`Pro/Team`)" if lic_key else "Free C++23 L3 Preview Scorecard"
    md = f"""### Fera Terra C++23 L3 FIFO Execution Scorecard ({mode_badge})

| Metric | Value |
| :--- | :--- |
| **Stress Pack / Symbol** | `{pack}` (`{symbol}`) |
| **Cancel Round-Trip Latency** | `{cancel_ms:.0f} ms` (Half-Spread `{half_ticks}` tick) |
| **Naive Paper PnL (`0ms` / `Touch=Fill`)** | **`{_fmt_usd(naive_pnl)}`** |
| **Real C++23 L3 FIFO Net PnL** | **`{_fmt_usd(real_pnl)}`** |
| **Backtest Illusion Gap** | **`{_fmt_usd(gap)}`** |
| **In-Flight Cancel Snipes / Queue-Blocked Non-Fills** | `{snipes}` snipes · `{qblocks}` queue-blocked |
| **+1s Post-Fill Mean Markout** | `{m1s:+.1f} bps` |

[Open Shareable L3 Tearsheet on feraterra.app]({deep_link}) · [Unlock Strict PR Failure Gates (`feraterra ci-gate`)](https://feraterra.app/#pricing)
"""
    append_summary(md)
    print(md)

    if lic_key:
        cmd = [
            "feraterra",
            "ci-gate",
            "--pack",
            pack,
            "--cancel-latency-ms",
            str(cancel_ms),
            "--min-fifo-pnl",
            min_pnl,
            "--max-cancel-snipes",
            max_snipes,
        ]
        if bot_cmd:
            cmd.extend(["--bot-cmd", bot_cmd])
        elif bot_py:
            cmd.extend(["--bot", bot_py])
        return subprocess.call(cmd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
