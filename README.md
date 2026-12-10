# Fera Terra Order-Book Backtest & CI Gate (`ci-gate-action` `v1.3.3`)

[![Dogfood CI](https://github.com/FeraTerra/ci-gate-action/actions/workflows/ci.yml/badge.svg)](https://github.com/FeraTerra/ci-gate-action/actions/workflows/ci.yml)
[![PyPI - feraterra](https://img.shields.io/pypi/v/feraterra?label=PyPI%20feraterra)](https://pypi.org/project/feraterra/)

**Catch queue-starvation non-fills and cancel-window adverse selection snipes on every pull request before deploying Polymarket or Hyperliquid trading bots.**

Standard `touch = fill` paper-trading checks ignore resting FIFO queue depth (`queue_ahead_lots`) and `60-220 ms` cancellation round-trips. `FeraTerra/ci-gate-action@v1` installs the prebuilt C++23 `arena-server` wheel (`pip install "feraterra>=1.3.3"`), runs deterministic L3 Price-Time FIFO stress packs across Linux, macOS, and Windows runners, and posts a **Backtest Illusion-Gap Scorecard** directly to `$GITHUB_STEP_SUMMARY`.

---

## 5-Line Usage in `.github/workflows/ci.yml`

### Free L3 FIFO Scorecard Preview (Zero Secrets Needed)
```yaml
- name: Run Polymarket L3 FIFO Microstructure Scorecard
  uses: FeraTerra/ci-gate-action@v1
  with:
    pack: polymarket_news_shock
    cancel-latency-ms: "140"
```

### Strict PR Regression Gate (`7-Day Pass` / `Pro` / `Team` License)
```yaml
- name: Gate Hyperliquid Perp Bot Against Funding Squeeze
  uses: FeraTerra/ci-gate-action@v1
  with:
    pack: whipsaw_funding_squeeze
    bot-cmd: "./target/release/hl-perp-mm"
    cancel-latency-ms: "120"
    min-fifo-pnl: "-150.0"
    max-cancel-snipes: "5"
    license-key: ${{ secrets.FERATERRA_LICENSE_KEY }}
```

---

## Available Microstructure Stress Packs (`pack`)
- `polymarket_news_shock`: Polymarket `FED-CUT-YES` macro news sweep (`$0.001` ticks)
- `flash_crash_5sigma`: Hyperliquid `BTC-PERP` `-8.5%` 5-sigma liquidation waterfall
- `whipsaw_funding_squeeze`: Hyperliquid `ETH-PERP` funding settlement squeeze
- `liquidity_vacuum_cascade`: Hyperliquid `SOL-PERP` L2 depth vacuum

## Links
- **Setup & Operations Manual:** [https://feraterra.app/docs](https://feraterra.app/docs)
- **Interactive C++23 Sandbox & Plans:** [https://feraterra.app](https://feraterra.app)
- **Live `0x` Wallet Execution Audit & Whale Copy-Sim:** [https://feraterra.app/audit](https://feraterra.app/audit)
- **Polymarket & Hyperliquid Fee / Queue Calculators:** [https://feraterra.app/tools](https://feraterra.app/tools)
- **Backtester Architectural Comparisons:** [https://feraterra.app/compare](https://feraterra.app/compare)
