"""The website preview serves public files for GET and HEAD, never journals."""

import httpx

from local_foundry.webcheck import Preview


def test_root_and_head_work_while_private_files_stay_unavailable(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Checked public page</h1>", encoding="utf-8")
    (tmp_path / "style.css").write_text("body { color: black; }", encoding="utf-8")
    (tmp_path / "app.js").write_text("", encoding="utf-8")
    (tmp_path / "private.json").write_text("private request", encoding="utf-8")
    (tmp_path / ".secret").write_text("secret", encoding="utf-8")
    preview = Preview(tmp_path, public_files={"index.html", "style.css", "app.js"})
    try:
        with httpx.Client(base_url=preview.url, trust_env=False) as client:
            for path in ("/", "/index.html"):
                response = client.get(path)
                assert response.status_code == 200 and "Checked public page" in response.text
                head = client.head(path)
                assert head.status_code == 200 and head.content == b""
                assert head.headers["content-length"] == response.headers["content-length"]
                assert "connect-src 'none'" in head.headers["content-security-policy"]
            for method in (client.get, client.head):
                for path in ("/private.json", "/.secret", "/%70rivate.json", "/subfolder/", "/missing"):
                    assert method(path).status_code in {403, 404}
            assert client.get("/style.css").status_code == 200
    finally:
        preview.close()
