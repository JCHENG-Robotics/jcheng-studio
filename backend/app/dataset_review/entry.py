"""Compatibility links to the authenticated Studio UI. No API forwarding."""
from ipaddress import IPv4Address
import re
from urllib.parse import parse_qs, urlencode

_FIELDS = ("view", "tab", "dataset", "revision", "gallery", "task", "batch", "episode", "saved", "verdict", "target")
_REVIEW = {"/data-review", "/dataset-qc", "/data-analysis", "/review-workbench", "/qc-preview"}
_CAPTURE = {"/capture-workbench", "/data-collection"}
_PAGES = ("", "index.html", "shared.html", "shared-pending.html", "qc-preview.html")
for _prefix in ("/", "/review-workbench/", "/qc-preview/"):
    _REVIEW.update(_prefix + name for name in _PAGES)
    _CAPTURE.add(_prefix + "capture-preview.html")
_DEVICE = re.compile(r"/(?:devices/[\w.-]+(?:/[\w.-]+)?|task|joints|teleop|capabilities|diagnostics|trajectory|experiments|visual|events|settings)")
_SNAPSHOT = re.compile(r"/(?:(?:review-workbench|qc-preview)/)?[^/]+\.review\.html")


def endpoint(value):
    host, sep, port = value.partition(":")
    if not sep or not re.fullmatch("[1-9][0-9]{0,4}", port) or int(port) > 65535:
        raise ValueError("expected Studio IPv4:port")
    return str(IPv4Address(host)), int(port)


def destination(path, query):
    """Only an explicit UI route may produce a same-origin redirect."""
    path = path.rstrip("/") or "/"
    if path not in _REVIEW and path not in _CAPTURE and path != "/data-review/ckw" and not (
            _DEVICE.fullmatch(path) or _SNAPSHOT.fullmatch(path)):
        return None
    values = parse_qs(query, keep_blank_values=True)
    params = {key: values[key][0] for key in _FIELDS if key in values}
    if path in {"/", "/index.html"} and not params:
        # The browser carries the original fragment (including device routes)
        # across a redirect whose Location has no fragment.
        return "/"
    view = params.get("view") or params.get("tab")
    if path in _CAPTURE or view == "collection":
        route = "/capture-workbench"
        params = {k: v for k, v in params.items() if k == "target"}
    elif path == "/data-review/ckw" or _DEVICE.fullmatch(path):
        route = path
    else:
        route = "/data-review"
        if view in ("settings", "database"):
            params["view"] = "delivery" if view == "settings" else "catalog"
            params.pop("tab", None)
        elif not view and "batch" not in params:
            params["view"] = next((page for field, page in (
                ("task", "pool"), ("gallery", "catalog"), ("dataset", "mine")
            ) if field in params), "home")
    return "/#" + route + ("?" + urlencode(params) if params else "")
