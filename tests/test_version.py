"""版本更新提示：首页带版本号且不缓存，前端文件地址带版本参数，接口响应带版本号，代码一改版本号就变。"""
import re

from fastapi.testclient import TestClient

from app import main
from app.main import app

client = TestClient(app)


def test_index_carries_version_and_is_not_cached():
    r = client.get("/")
    assert r.status_code == 200
    assert "no-cache" in r.headers["cache-control"]
    v = main.APP_VERSION
    assert re.fullmatch(r"[0-9a-f]{12}", v)
    assert f'<meta name="app-version" content="{v}">' in r.text
    for name in ("app.js", "style.css", "logo.svg"):
        assert f'"/static/{name}?v={v}"' in r.text
    assert '"/static/app.js"' not in r.text


def test_version_endpoint_and_header_without_login():
    r = client.get("/api/version")
    assert r.status_code == 200
    assert r.json() == {"version": main.APP_VERSION}
    assert r.headers["x-app-version"] == main.APP_VERSION
    # 未登录的接口报错也带版本号，登录页同样能发现更新
    r = client.get("/api/me")
    assert r.status_code == 401
    assert r.headers["x-app-version"] == main.APP_VERSION


def test_static_files_must_revalidate():
    r = client.get(f"/static/app.js?v={main.APP_VERSION}")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"
    assert "checkVersion" in r.text


def test_version_changes_when_code_changes(tmp_path, monkeypatch):
    pkg = tmp_path / "app"
    (pkg / "static").mkdir(parents=True)
    (pkg / "main.py").write_text("x = 1")
    (pkg / "static" / "app.js").write_text("a")
    monkeypatch.setattr(main, "__file__", str(pkg / "main.py"))
    v1 = main._code_version()
    (pkg / "static" / "app.js").write_text("b")
    v2 = main._code_version()
    (pkg / "main.py").write_text("x = 2")
    v3 = main._code_version()
    assert len({v1, v2, v3}) == 3
    # 编译缓存不算代码，不影响版本号
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "main.cpython-312.pyc").write_bytes(b"\0")
    assert main._code_version() == v3
