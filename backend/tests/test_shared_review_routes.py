"""The shared review landing page must be reachable without a 404."""

from app.dataset_review.lan_bridge import GET as BRIDGE_GET, upstream_path, static_entry
from tools.serve_shared_review import local_path


def test_sidecar_maps_the_bare_prefix_to_the_entry_page() -> None:
    assert local_path("") == "/shared.html"
    assert local_path("/") == "/shared.html"
    assert local_path("/shared.html") == "/shared.html"
    assert local_path("/assets/qc-preview-a1.js") == "/assets/qc-preview-a1.js"
    assert local_path("/api/shared-qc/state") is None
    assert local_path("/index.html") is None


def test_bridge_accepts_the_bare_prefix_and_serves_the_entry() -> None:
    assert static_entry("/review-workbench/")
    assert static_entry("/review-workbench/shared.html")
    assert static_entry("/review-workbench/assets/qc-preview-a1.css")
    assert not static_entry("/review-workbench/index.html")
    assert upstream_path("/review-workbench/") == "/review-workbench/shared.html"
    assert upstream_path("/review-workbench/shared.html") == "/review-workbench/shared.html"
    assert "snapshot" in BRIDGE_GET
