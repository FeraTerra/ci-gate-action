"""Composite GitHub Action runner for Fera Terra C++23 L3 FIFO backtest & CI regression gate."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from arenatwin.billing_server import _DemoPlaygroundBot
from arenatwin.crash_packs import generate_crash_pack
from arenatwin.markout_analyzer import MarkoutAnalyzer
from arenatwin.proxy_gateway import SimulationSession
from arenatwin.shadow_clob import ArenaShadowClob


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
    bot = _DemoPlaygroundBot(half_spread_ticks=half_ticks)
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
            bot.on_tick(sess, spec, sample.best_bid_usd, sample.best_ask_usd, sample.mid_usd, st.step_idx)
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

    deep_link = f"https://feraterra.app/?scenario={pack}&cancel={int(round(cancel_ms))}&spread={half_ticks}#playground"
    mode_badge = "Strict CI Gate (`Pro/Team`)" if lic_key else "Free C++23 L3 Preview Scorecard"
    md = f"""### Fera Terra C++23 L3 FIFO Execution Scorecard ({mode_badge})

| Metric | Value |
| :--- | :--- |
| **Stress Pack / Symbol** | `{pack}` (`{symbol}`) |
| **Cancel Round-Trip Latency** | `{cancel_ms:.0f} ms` (Half-Spread `{half_ticks}` tick) |
| **Naive Paper PnL (`0ms` / `Touch=Fill`)** | **`${naive_pnl:+.2f}`** |
| **Real C++23 L3 FIFO Net PnL** | **`${real_pnl:+.2f}`** |
| **Backtest Illusion Gap** | **`${gap:+.2f}`** |
| **In-Flight Cancel Snipes / Queue-Blocked Non-Fills** | `{snipes}` snipes · `{qblocks}` queue-blocked |
| **+1s Post-Fill Mean Markout** | `{m1s:+.1f} bps` |

[Inspect Interactive Curve on feraterra.app]({deep_link}) · [Unlock Strict PR Failure Gates (`feraterra ci-gate`)](https://feraterra.app/#pricing)
"""
    append_summary(md)
    print(md)

    if lic_key and (bot_py or bot_cmd):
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
        else:
            cmd.extend(["--bot", bot_py])
        return subprocess.call(cmd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
