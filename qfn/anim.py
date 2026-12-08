"""A tiny tween engine, so every motion in the app shares one smooth curve.

No dependencies and no threads: a :class:`Tween` drives itself from Tk's
``after`` loop at roughly 60 frames per second. Every tween is short (100 to
300 ms) and uses an ease-out curve, which is what makes a small window feel
"springy" instead of jumpy.
"""

from __future__ import annotations

import time
import tkinter as tk
import traceback
from typing import Callable, Optional

FRAME_MS = 16  # ~60 fps


# --------------------------------------------------------------------- maths
def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def lerp(start: float, end: float, t: float) -> float:
    return start + (end - start) * t


def ease_linear(t: float) -> float:
    return t


def ease_out_quad(t: float) -> float:
    return 1.0 - (1.0 - t) ** 2


def ease_out_cubic(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


def ease_out_quart(t: float) -> float:
    """Silky deceleration curve with zero overshoot jitter."""
    return 1.0 - (1.0 - t) ** 4


def ease_out_expo(t: float) -> float:
    return 1.0 if t >= 1.0 else 1.0 - 2.0 ** (-10.0 * t)


def ease_out_gentle(t: float) -> float:
    """A slightly flatter out-curve: good for resizing a whole window."""
    return 1.0 - (1.0 - t) ** 2.4


def ease_in_out_cubic(t: float) -> float:
    if t < 0.5:
        return 4.0 * t ** 3
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def ease_out_back(t: float) -> float:
    """Small overshoot at the end, like a window that settles into place."""
    c1 = 1.20
    c3 = c1 + 1.0
    return 1.0 + c3 * (t - 1.0) ** 3 + c1 * (t - 1.0) ** 2


# --------------------------------------------------------------------- colour
def _to_rgb(value: str) -> tuple:
    value = str(value).strip().lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def mix(color_a: str, color_b: str, t: float) -> str:
    """Blend two ``#rrggbb`` colours. Used for hover fades and the focus border."""
    t = clamp(t, 0.0, 1.0)
    try:
        a = _to_rgb(color_a)
        b = _to_rgb(color_b)
    except (ValueError, IndexError):
        return color_b
    return "#%02X%02X%02X" % tuple(round(lerp(x, y, t)) for x, y in zip(a, b))


# ---------------------------------------------------------------------- tween
class Tween:
    """Animate one value from 0 to 1 over ``duration_ms``.

    ``on_frame`` receives the eased progress (0.0 .. 1.0); the caller asks for
    whatever it wants to change. Calling :meth:`cancel` stops it early.
    """

    def __init__(
        self,
        widget: tk.Misc,
        duration_ms: int,
        on_frame: Callable[[float], None],
        on_done: Optional[Callable[[], None]] = None,
        ease: Callable[[float], float] = ease_out_cubic,
    ) -> None:
        self.widget = widget
        self.duration = max(0, int(duration_ms))
        self.on_frame = on_frame
        self.on_done = on_done
        self.ease = ease
        self._job: Optional[str] = None
        self._t0 = 0.0
        self._start()

    # ------------------------------------------------------------------ state
    @property
    def running(self) -> bool:
        return self._job is not None

    # ------------------------------------------------------------------ drive
    def _start(self) -> None:
        self._t0 = time.perf_counter()
        if self.duration <= 0:
            self._finish()
            return
        self._tick()

    def _tick(self) -> None:
        elapsed = (time.perf_counter() - self._t0) * 1000.0
        progress = clamp(elapsed / self.duration, 0.0, 1.0)
        try:
            self.on_frame(self.ease(progress))
        except tk.TclError:
            self._job = None  # the widget is gone: stop quietly
            return
        except Exception:
            traceback.print_exc()
            self._job = None
            return

        if progress >= 1.0:
            self._job = None
            self._run_done()
            return
        self._job = self.widget.after(FRAME_MS, self._tick)
        # A tween must not be ruined by a long main-thread stall (e.g. a resize).

    def _run_done(self) -> None:
        if self.on_done is None:
            return
        try:
            self.on_done()
        except tk.TclError:
            pass
        except Exception:
            traceback.print_exc()

    def _finish(self) -> None:
        try:
            self.on_frame(1.0)
        except tk.TclError:
            return
        except Exception:
            traceback.print_exc()
            return
        self._run_done()

    # ---------------------------------------------------------------- control
    def cancel(self, jump_to_end: bool = False) -> None:
        """Stop the tween. With ``jump_to_end`` the final frame is applied."""
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if jump_to_end:
            self._finish()
