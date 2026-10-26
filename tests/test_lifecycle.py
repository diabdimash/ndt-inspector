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
