import json

from app.dataset_review.http import login_key


def test_deployment_alias_only_on_the_lan_bridge(monkeypatch, tmp_path):
    key = "x" * 43
    assert login_key(key, bridge=False) == key
    monkeypatch.delenv("STUDIO_QC_LAN_ACCESS_ALIAS_FILE", raising=False)
    assert login_key(" ", bridge=True) == ""

    config = tmp_path / "alias.json"
    config.write_text(json.dumps({"alias": " ", "access_key": key}))
    monkeypatch.setenv("STUDIO_QC_LAN_ACCESS_ALIAS_FILE", str(config))
    assert login_key(" ", bridge=True) == ""
    config.write_text(json.dumps({"alias": "test-alias", "access_key": key}))
    assert login_key("test-alias", bridge=True) == key
    assert login_key("  ", bridge=True) == ""
    assert login_key(" ", bridge=False) == ""
    assert login_key("", bridge=True) == ""
    assert login_key(key, bridge=True) == key
