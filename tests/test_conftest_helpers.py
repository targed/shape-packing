"""Regression tests for shared pytest fixtures and helpers in tests/conftest.py."""

import gc
import socket
import time
import warnings
from unittest.mock import patch

import pytest

import tests.conftest as root_conftest


class _TrackingSocket:
    """Wrapper around a real socket that records close() and can inject failures."""

    def __init__(self, real_sock: socket.socket, fail_on: str):
        self._real = real_sock
        self._fail_on = fail_on
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def settimeout(self, value):
        return self._real.settimeout(value)

    def bind(self, addr):
        if self._fail_on == "bind":
            raise OSError("simulated bind failure")
        return self._real.bind(addr)

    def listen(self, backlog=1):
        return self._real.listen(backlog)

    def getsockname(self):
        return self._real.getsockname()

    def connect(self, addr):
        if self._fail_on == "connect":
            raise OSError("simulated connect failure")
        return self._real.connect(addr)

    def accept(self):
        if self._fail_on == "accept":
            raise OSError("simulated accept failure")
        return self._real.accept()

    def close(self):
        self.closed = True
        self._real.close()


@pytest.mark.parametrize("fail_on", ["bind", "connect", "accept"])
def test_probe_loopback_socket_access_closes_sockets_on_error(fail_on):
    real_socket_cls = socket.socket
    created: list[_TrackingSocket] = []

    def make_socket(*args, **kwargs):
        wrapper = _TrackingSocket(real_socket_cls(*args, **kwargs), fail_on=fail_on)
        created.append(wrapper)
        return wrapper

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        with patch.object(root_conftest.socket, "socket", side_effect=make_socket):
            assert root_conftest._probe_loopback_socket_access() is False
        gc.collect()

    assert created, "Expected at least one socket to be created"
    assert all(sock.closed for sock in created), "All opened sockets must be closed on failure"
    resource_warnings = [w for w in caught if issubclass(w.category, ResourceWarning)]
    assert resource_warnings == []


def test_timeout_timer_interrupts_and_does_not_leak_to_next_test(monkeypatch):
    monkeypatch.setenv("TEST_TIMEOUT", "0.15")
    fn = root_conftest.test_timeout_timer._get_wrapped_function()

    class _DummyNode:
        nodeid = "dummy::timeout"
        name = "test_dummy_timeout"

        @staticmethod
        def get_closest_marker(_name):
            return None

    class _DummyRequest:
        node = _DummyNode()

    gen = fn(_DummyRequest())
    next(gen)
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        time.sleep(2.0)
    elapsed = time.monotonic() - start
    assert elapsed < 1.0, f"Expected timeout to interrupt sleep promptly, took {elapsed:.2f}s"

    # Teardown must complete cleanly without leaking TimeoutError to subsequent code
    with pytest.raises(TimeoutError):
        gen.throw(TimeoutError("from test"))
    time.sleep(0.05)


def test_timeout_timer_teardown_cancels_cleanly_without_race(monkeypatch):
    monkeypatch.setenv("TEST_TIMEOUT", "0.2")
    fn = root_conftest.test_timeout_timer._get_wrapped_function()

    class _DummyNode:
        nodeid = "dummy::fast"
        name = "test_dummy_fast"

        @staticmethod
        def get_closest_marker(_name):
            return None

    class _DummyRequest:
        node = _DummyNode()

    for _ in range(5):
        gen = fn(_DummyRequest())
        next(gen)
        with pytest.raises(StopIteration):
            next(gen)
