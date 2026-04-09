"""
Claude AI Market Analyst — async background signal.

Calls the Anthropic API every 90 seconds with a market snapshot.
Returns a bias score [-1.0, +1.0] representing Claude's regime assessment.

Thread-safe: the 5s trading loop reads a cached score instantly.
Claude never blocks the main loop — API calls happen in a daemon thread.

Requires:
  - ANTHROPIC_API_KEY environment variable
  - pip install anthropic
"""
import os
import json
import threading
import time
from typing import Optional

import numpy as np
from loguru import logger

from bot.data.feed import MarketSnapshot
from .base import BaseStrategy

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False


# Haiku: fast, cheap, good at structured output — right tool for trading signals
CLAUDE_MODEL = "claude-haiku-4-5-20251001"
ANALYSIS_INTERVAL = 90    # seconds between API calls


class ClaudeAnalystStrategy(BaseStrategy):
    """
    Uses Claude (Anthropic API) as an async market regime analyst.

    Background thread calls Claude every ~90 seconds with the latest market
    snapshot. The score() method returns the cached result immediately — it
    never waits for an API call.

    The signal:
      - Positive bias (+0.0 to +1.0): bullish regime, leans LONG
      - Negative bias (-1.0 to 0.0): bearish regime, leans SHORT
      - Zero: neutral / choppy / no clear edge
      - Scaled by confidence (0.0-1.0) before returning

    Graceful degradation:
      - Returns 0.0 if ANTHROPIC_API_KEY not set
      - Returns 0.0 if 'anthropic' package not installed
      - Returns last known score on API error (don't suddenly go neutral)
      - Returns 0.0 until first analysis completes
    """

    name = "claude_analyst"

    def __init__(self):
        self._bias: float = 0.0
        self._confidence: float = 0.0
        self._regime: str = "initializing"
        self._last_note: str = "No analysis yet"
        self._lock = threading.Lock()
        self._last_snap: Optional[MarketSnapshot] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")

        if not ANTHROPIC_AVAILABLE:
            logger.warning(
                "[ClaudeAnalyst] 'anthropic' package not installed — signal disabled. "
                "Run: pip install anthropic"
            )
            self._client = None
            return

        if not api_key:
            logger.warning(
                "[ClaudeAnalyst] ANTHROPIC_API_KEY not set — signal disabled. "
                "Set the env var to enable Claude AI analysis."
            )
            self._client = None
            return

        self._client = anthropic.Anthropic(api_key=api_key)
        self._start_background_thread()
        logger.info(
            f"[ClaudeAnalyst] Initialized — using {CLAUDE_MODEL}, "
            f"refreshing every {ANALYSIS_INTERVAL}s"
        )

    # ── Public API ───────────────────────────────────────────────

    def score(self, snap: MarketSnapshot) -> float:
        """Return cached bias score. Never blocks. Updates snap for background thread."""
        self._last_snap = snap
        with self._lock:
            return self._bias

    def stop(self) -> None:
        """Signal background thread to stop."""
        self._running = False

    def get_status(self) -> dict:
        """Current analysis state — useful for logging."""
        with self._lock:
            return {
                "bias": self._bias,
                "confidence": self._confidence,
                "regime": self._regime,
                "note": self._last_note,
            }

    # ── Background thread ────────────────────────────────────────

    def _start_background_thread(self) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._analysis_loop,
            daemon=True,
            name="claude-analyst",
        )
        self._thread.start()

    def _analysis_loop(self) -> None:
        # First call: wait 5 seconds for the main loop to populate the snapshot
        time.sleep(5)
        while self._running:
            snap = self._last_snap
            if snap is not None:
                try:
                    self._run_analysis(snap)
                except Exception as e:
                    logger.warning(f"[ClaudeAnalyst] Analysis failed: {e}")
            time.sleep(ANALYSIS_INTERVAL)

    def _run_analysis(self, snap: MarketSnapshot) -> None:
        """Call Claude, parse JSON response, update cached state."""
        prompt = self._build_prompt(snap)
        if prompt is None:
            logger.debug("[ClaudeAnalyst] Not enough data for analysis yet")
            return

        response = self._client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = response.content[0].text.strip()

        # Strip markdown code fences if model wraps JSON in them
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        result = json.loads(raw.strip())

        bias = float(np.clip(result.get("bias", 0.0), -1.0, 1.0))
        confidence = float(np.clip(result.get("confidence", 0.5), 0.0, 1.0))
        regime = str(result.get("regime", "unknown"))
        note = str(result.get("note", ""))[:120]

        # Weight bias by confidence — low-confidence call becomes a weak signal
        weighted_bias = bias * confidence

        with self._lock:
            self._bias = weighted_bias
            self._confidence = confidence
            self._regime = regime
            self._last_note = note

        direction = "BULL" if bias > 0.1 else "BEAR" if bias < -0.1 else "FLAT"
        logger.info(
            f"[ClaudeAnalyst] {direction} | regime={regime} "
            f"bias={bias:+.2f} × conf={confidence:.0%} → signal={weighted_bias:+.2f} | "
            f"{note}"
        )

    # ── Prompt builder ───────────────────────────────────────────

    def _build_prompt(self, snap: MarketSnapshot) -> Optional[str]:
        df5 = snap.candles_context
        if df5.empty or len(df5) < 21:
            return None

        # EMA21 on context timeframe for trend context
        ema21_ctx = df5["close"].ewm(span=21, adjust=False).mean().iloc[-1]
        price = snap.last_price
        pct_vs_ema = (price - ema21_ctx) / ema21_ctx * 100

        # Last 10 context candles as a compact table
        recent = df5.tail(10)
        lines = []
        for ts, row in recent.iterrows():
            arrow = "▲" if row["close"] >= row["open"] else "▼"
            lines.append(
                f"  {ts.strftime('%H:%M')} {arrow}  "
                f"O={row['open']:.0f}  H={row['high']:.0f}  "
                f"L={row['low']:.0f}  C={row['close']:.0f}  "
                f"V={row['volume']:.1f}"
            )
        candles_str = "\n".join(lines)

        # Funding rate description
        fr = snap.funding_rate or 0.0
        fr_pct = fr * 100
        if fr > 0.001:
            fr_desc = f"+{fr_pct:.4f}% (over-long — longs paying, bearish lean)"
        elif fr < -0.001:
            fr_desc = f"{fr_pct:.4f}% (over-short — shorts paying, bullish lean)"
        else:
            fr_desc = f"{fr_pct:.4f}% (balanced)"

        trend_ctx = "ABOVE" if price > ema21_ctx else "BELOW"

        return f"""You are a BTC perpetual futures analyst. Analyze this market snapshot and return a JSON trading signal.

Current BTC/USDT perpetual data:
- Price: ${price:,.2f}
- Context EMA21: ${ema21_ctx:,.2f}  →  price is {pct_vs_ema:+.2f}% ({trend_ctx} trend)
- Funding rate: {fr_desc}

Last 10 five-minute candles (most recent at bottom):
{candles_str}

Task: Assess the short-term scalping regime for the next 5-15 minutes.
Consider: trend direction, momentum, candle structure, funding bias, support/resistance.

Respond with ONLY valid JSON — no other text, no markdown:
{{
  "bias": <float -1.0 to +1.0, negative=bearish/short, positive=bullish/long, 0=neutral>,
  "regime": "<trending_up|trending_down|choppy|ranging|breakout_up|breakout_down>",
  "confidence": <float 0.0 to 1.0, how clear is the signal>,
  "note": "<one sentence, max 100 chars>"
}}"""
