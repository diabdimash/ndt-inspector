import json


def test_no_running_instance_without_instance_file():
    from views.lifecycle import running_instance_url
    assert running_instance_url() is None


def test_stale_instance_file_is_ignored():
    from core.storage import get_data_dir
    from views.lifecycle import running_instance_url
    # A crashed copy can leave the file behind; nothing answers on that port
    (get_data_dir() / "running.json").write_text(json.dumps({"pid": 1, "port": 1}))
    assert running_instance_url() is None


def test_request_guard():
    from views.lifecycle import PING_PATH, check_request
    key = "secret-key"
    # Host header must be local (blocks DNS-rebinding pages)
    assert check_request("evil.example:8090", "/", key, None, key) == "forbidden_host"
    assert check_request("127.0.0.1:8090", "/", key, None, key) == "allow"
    assert check_request("localhost:8090", "/_nicegui/x.js", key, None, key) == "allow"
    assert check_request("[::1]:8090", "/", key, None, key) == "allow"
    # Without the key nothing but the ping answers
    assert check_request("127.0.0.1:8090", "/", None, None, key) == "forbidden"
    assert check_request("127.0.0.1:8090", "/", "wrong", "wrong", key) == "forbidden"
    assert check_request("127.0.0.1:8090", PING_PATH, None, None, key) == "allow"
    # The key in the URL logs the browser in (cookie is then set)
    assert check_request("127.0.0.1:8090", "/", None, key, key) == "login"
    # Development without a key: only the Host check
    assert check_request("127.0.0.1:8090", "/", None, None, None) == "allow"
    # With the launch's own host name only that name is served (the cookie is
    # then never sent to other servers on 127.0.0.1); the ping still answers
    host = "ndt-0123456789ab.localhost"
    assert check_request(f"{host}:8090", "/", key, None, key, host) == "allow"
    assert check_request(f"{host}:8090", "/", None, key, key, host) == "login"
    assert check_request("127.0.0.1:8090", "/", key, None, key, host) == "forbidden_host"
    assert check_request("ndt-other.localhost:8090", "/", key, None, key, host) == "forbidden_host"
    assert check_request("127.0.0.1:8090", PING_PATH, None, None, key, host) == "allow"
    assert check_request("evil.example:8090", PING_PATH, None, None, key, host) == "forbidden_host"


def test_instance_with_other_identity_is_not_reused():
    """A port now used by another user's copy answers with a different
    identity, so its URL (and key) is never handed out."""
    from core.storage import get_data_dir
    from views.lifecycle import running_instance_url
    (get_data_dir() / "running.json").write_text(
        json.dumps({"pid": 1, "port": 1, "instance": "abc", "key": "k"}))
    assert running_instance_url() is None


def test_shutdown_ends_a_process_whose_server_hangs(monkeypatch):
    import time

    from views import lifecycle
    calls = []
    monkeypatch.setattr(lifecycle.app, "shutdown", lambda: calls.append("shutdown"))
    monkeypatch.setattr(lifecycle.logging, "shutdown", lambda: calls.append("logging"))
    monkeypatch.setattr(lifecycle.os, "_exit", lambda code: calls.append(("exit", code)))
    lifecycle.shutdown(force_after=0.05)
    assert calls == ["shutdown"]            # the server is asked to stop first
    for _ in range(100):
        if ("exit", 0) in calls:
            break
        time.sleep(0.02)
    assert calls == ["shutdown", "logging", ("exit", 0)]


def test_watch_for_stop_ends_a_stuck_stop_whatever_started_it(monkeypatch):
    import threading
    import time

    from views import lifecycle
    exits = []
    monkeypatch.setattr(lifecycle.logging, "shutdown", lambda: None)
    monkeypatch.setattr(lifecycle.os, "_exit", lambda code: exits.append(code))

    class FakeServer:
        should_exit = False
    server = FakeServer()
    t = threading.Thread(target=lifecycle.watch_for_stop, kwargs=dict(force_after=0.1, poll=0.02, server=server),
                         daemon=True)
    t.start()
    time.sleep(0.15)
    assert exits == []                   # running normally: nothing happens
    server.should_exit = True
    t.join(timeout=2)
    assert exits == [0]
