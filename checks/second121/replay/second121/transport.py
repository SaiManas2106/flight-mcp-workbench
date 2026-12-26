"""One trusted local JSON Lines process per trial. This is not a sandbox."""

import json
import os
import selectors
import signal
import subprocess
import threading
from contextlib import suppress


_LIMIT = 4096  # UTF-8 bytes, including the line ending.


class AgentError(Exception):
    """Only these public failure codes may reach trial reports."""

    def __init__(self, code: str):
        if code not in ("launch_error", "timeout", "bad_reply", "agent_exit"):
            raise ValueError("Unknown agent error code")
        self.code = code
        super().__init__(code)


def _one_field(pairs):
    # Check before converting to dict, which would silently discard duplicates.
    if len(pairs) != 1:
        raise ValueError
    return dict(pairs)


def _action(line: bytes) -> str:
    try:
        reply = json.loads(line.decode("utf-8"), object_pairs_hook=_one_field)
        if isinstance(reply, dict) and isinstance(reply.get("action"), str):
            reply["action"].encode("utf-8")  # Reject escaped lone surrogates.
            return reply["action"]
    except (ValueError, RecursionError):
        pass
    raise AgentError("bad_reply")


def _queued_output(stream) -> bool:
    # Never use an unsolicited line from the preceding turn as a new decision.
    if os.name == "nt":
        import _winapi
        import msvcrt

        return _winapi.PeekNamedPipe(msvcrt.get_osfhandle(stream.fileno()))[0] != 0
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        return bool(selector.select(0) and stream.read(1))


def _exchange(process, request: bytes) -> str:
    if _queued_output(process.stdout):
        raise AgentError("bad_reply")
    # Pipes are unbuffered. A large observation can take multiple writes.
    pending = memoryview(request)
    while pending:
        sent = process.stdin.write(pending)
        if not sent:
            raise AgentError("agent_exit")
        pending = pending[sent:]

    line = bytearray()
    while len(line) < _LIMIT:
        chunk = process.stdout.read(_LIMIT + 1 - len(line))
        if not chunk:
            raise AgentError("bad_reply" if line else "agent_exit")
        line.extend(chunk)
        if b"\n" in chunk:
            if len(line) > _LIMIT or line.find(b"\n") != len(line) - 1:
                raise AgentError("bad_reply")
            return _action(bytes(line))
    raise AgentError("bad_reply")


class CommandAgent:
    """Exchange one observation for one action per call, within a single trial."""

    def __init__(self, argv: list[str], timeout: float = 10.0):
        self._argv = argv
        self._timeout = timeout
        self._process = None

    def __enter__(self):
        if self._process is not None:
            raise RuntimeError("Agent is already running")
        try:
            if (not isinstance(self._argv, list) or not self._argv
                    or not all(isinstance(arg, str) for arg in self._argv)
                    or not 0 < self._timeout <= threading.TIMEOUT_MAX):
                raise AgentError("launch_error")
            self._process = subprocess.Popen(
                self._argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, shell=False, bufsize=0,
                start_new_session=os.name == "posix",
            )
        except (OSError, ValueError, TypeError, OverflowError):
            pass
        if self._process is None:
            raise AgentError("launch_error")
        return self

    def __call__(self, observation: dict) -> str:
        process = self._process
        if process is None:
            raise AgentError("agent_exit")
        if not isinstance(observation, dict):
            raise TypeError("Expected an observation object")
        request = (json.dumps(observation, allow_nan=False) + "\n").encode("utf-8")

        # A single deadline covers blocked writes as well as partial replies.
        # Windows selectors cannot wait on subprocess pipes.
        result = None

        def exchange():
            nonlocal result
            try:
                result = _exchange(process, request)
            except OSError:
                result = AgentError("agent_exit")
            except BaseException as exc:
                result = exc  # Propagate unexpected failures in the calling thread.

        worker = threading.Thread(target=exchange, daemon=True)
        worker.start()
        worker.join(self._timeout)
        if worker.is_alive():
            self._close(force=True)
            worker.join(0.2)
            raise AgentError("timeout")
        if isinstance(result, BaseException):
            self._close(force=True)
            raise result
        return result

    def _close(self, force: bool):
        process, self._process = self._process, None
        if process is None:
            return
        try:
            if not force:
                process.stdin.close()
                with suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=0.2)
                    return
            with suppress(ProcessLookupError):
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            process.wait()
        finally:
            process.stdin.close()
            process.stdout.close()

    def __exit__(self, exc_type, exc, traceback):
        self._close(force=exc_type is not None)
