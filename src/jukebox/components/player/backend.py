"""
Interface for external player backends (e.g. Spotify) that work alongside MPD

MPD (:mod:`components.playermpd`) stays the one and only ``player.ctrl`` plugin. An external backend registers
itself with :meth:`components.playermpd.PlayerMPD.register_backend` and announces that it took over playback with
:meth:`components.playermpd.PlayerMPD.backend_started`.

As long as a backend is active, the transport commands of ``player.ctrl`` (play, pause, next, ...) are forwarded to
it, and it is responsible for publishing the ``playerstatus`` topic. When MPD starts playing something itself, the
active backend is stopped first.
"""
from abc import ABC, abstractmethod
from typing import Any, Dict


class ExternalPlayerBackend(ABC):
    """Methods an external player backend must provide. Signatures mirror those of ``PlayerMPD``."""

    #: Short name used in log messages
    name: str = 'external'

    @abstractmethod
    def play(self) -> None:
        """Resume playback"""

    @abstractmethod
    def stop(self) -> None:
        """Stop playback. Called by MPD before it starts playing itself, as well as by the stop command"""

    @abstractmethod
    def pause(self, state: int = 1) -> None:
        """Enforce pause to state (1: pause, 0: resume)"""

    @abstractmethod
    def toggle(self) -> None:
        """Toggle between pause and play"""

    @abstractmethod
    def restart(self) -> None:
        """Start the current content again from the beginning (second swipe option 'restart')"""

    @abstractmethod
    def next(self) -> None:
        """Skip to next track"""

    @abstractmethod
    def prev(self) -> None:
        """Skip to previous track"""

    @abstractmethod
    def seek(self, new_time: Any) -> None:
        """Seek in the current track to ``new_time`` seconds"""

    @abstractmethod
    def shuffle(self, option: str = 'toggle') -> None:
        """Shuffle: 'toggle', 'enable' or 'disable'"""

    @abstractmethod
    def repeat(self, option: str = 'toggle') -> None:
        """Repeat: same options as ``PlayerMPD.repeat``"""

    @abstractmethod
    def playerstatus(self) -> Dict[str, Any]:
        """Current player status, using the same keys as the MPD status (state, title, elapsed, ...)"""
