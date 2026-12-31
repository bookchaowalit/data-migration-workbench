"""What the local API must refuse or keep to itself, asked over its HTTP surface.

The API has no sign-in: who may call it is decided by the loopback bind
(test_cli_bind.py) and the CORS list (test_api.py). This file covers hostile
uploads, the SQL handed back for the user to run, and private values in exports.
"""

from __future__ import annotations

import base64
import io
import json
import zipfile

import duckdb
import pytest
from fastapi.testclient import TestClient
from migration_input import input_contract
from migration_validation_api import server

client = TestClient(server.app)


def reconcile(**payload):
    body = {
        "legacy_csv": "id\n1\n",
        "target_csv": "id\n1\n",
        "legacy_key": "id",
        "target_key": "id",
    }
    body.update(payload)
    return client.post("/api/reconcile", json=body)


def csv_field(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def test_sql_for_a_hostile_column_name_stays_one_read_only_query():
    hostile = 'x" FROM legacy_table; DROP TABLE legacy_table; --'
    text = f"id,{csv_field(hostile)}\n1,a\n"
    response = reconcile(legacy_csv=text, target_csv=text)
    assert response.status_code == 200, response.text
    sql = response.json()["sql"]

    database = duckdb.connect()
    quoted = '"' + hostile.replace('"', '""') + '"'
    for table in ("legacy_table", "target_table"):
        database.execute(f"CREATE TABLE {table} (id VARCHAR, {quoted} VARCHAR)")
        database.execute(f"INSERT INTO {table} VALUES ('1', 'a')")
    statements = database.extract_statements(sql)
    assert [statement.type for statement in statements] == [duckdb.StatementType.SELECT]
    assert database.execute(sql).fetchall() == []
    assert database.execute("SELECT count(*) FROM legacy_table").fetchone() == (1,)


@pytest.mark.parametrize("name", ["a\nb", "a\rb", "a\tb", "a\x7fb"])
def test_a_column_name_with_a_control_character_gets_no_sql(name):
    text = f"id,{csv_field(name)}\n1,a\n"
    response = reconcile(legacy_csv=text, target_csv=text)
    assert response.status_code == 400, response.text
    assert "sql" not in response.json()


@pytest.mark.parametrize("side", ["legacy_table", "target_table"])
@pytest.mark.parametrize(
    "name", ['t" --', "t;DROP TABLE u", "t u", "t)--", "a..b", "t\n"]
)
def test_a_hostile_table_name_gets_no_sql(side, name):
    response = reconcile(**{side: name})
    assert response.status_code == 400, response.text
    assert "sql" not in response.json()


def test_fixture_route_refuses_an_absolute_path_and_a_link_out(tmp_path, monkeypatch):
    root = tmp_path / "fixtures"
    root.mkdir()
    (root / "ok.csv").write_text("id\n1\n")
    outside = tmp_path / "outside.csv"
    outside.write_text("made-up-outside-marker\n")
    (root / "link.csv").symlink_to(outside)
    monkeypatch.setattr(server, "FIXTURE_ROOT", root)

    assert client.get("/fixtures/ok.csv").status_code == 200
    for path in (
        f"/fixtures/{outside}",
        f"/fixtures/%2F{str(outside).lstrip('/')}",
        "/fixtures/link.csv",
    ):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "made-up-outside-marker" not in response.text


@pytest.mark.parametrize("endpoint", ["/api/inspect", "/api/reconcile"])
def test_an_upload_that_does_not_say_its_size_is_refused(endpoint):
    def chunks():
        yield b'{"filename": "a.csv", "content_base64": "aWQKMQo="}'

    response = client.post(
        endpoint, content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413, response.text


def test_a_content_length_that_is_not_a_number_is_refused():
    response = client.post(
        "/api/inspect",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": "lots"},
    )
    assert response.status_code == 400
    assert response.json() == {"error": "Invalid Content-Length"}


def xlsx(worksheet: str) -> str:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)
    return base64.b64encode(output.getvalue()).decode()


SHEET = (
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{}</t></is></c></row>'
    "</sheetData></worksheet>"
)


def test_a_small_upload_that_unpacks_too_large_is_refused(monkeypatch):
    monkeypatch.setattr(input_contract, "_XLSX_MAX_PART_BYTES", 10_000)
    response = client.post(
        "/api/inspect",
        json={
            "filename": "bomb.xlsx",
            "content_base64": xlsx(SHEET.format("a" * 50_000)),
        },
    )
    assert response.status_code == 400, response.text
    assert "decompressed limit" in response.json()["error"]


def test_an_xlsx_cannot_read_a_file_on_this_machine(tmp_path):
    local_file = tmp_path / "local.txt"
    local_file.write_text("made-up-local-marker")
    doctype = f'<!DOCTYPE worksheet [<!ENTITY x SYSTEM "{local_file.as_uri()}">]>'
    response = client.post(
        "/api/inspect",
        json={
            "filename": "xxe.xlsx",
            "content_base64": xlsx(doctype + SHEET.format("&x;")),
        },
    )
    assert response.status_code == 400, response.text
    assert "made-up-local-marker" not in response.text


def test_a_refused_request_does_not_repeat_what_was_sent():
    marker = "made-up-person@example.test"
    for payload in (
        {"fuzzy_threshold": marker},
        {"mapping": marker},
        {"legacy_file_base64": marker, "legacy_filename": "a.csv"},
        {"legacy_csv": f"id,id\n1,{marker}\n"},
        {"legacy_key": "nope", "legacy_csv": f"id\n{marker}\n"},
    ):
        response = reconcile(**payload)
        assert response.status_code in (400, 422), payload
        assert marker not in response.text, payload


LEGACY_PEOPLE = (
    "id,customer_name,phone\n1,Testa Alpha,080-000-0001\n2,Testa Beta,080-000-0002\n"
)
PRIVATE = ("Testa", "080-000")


def test_audit_package_carries_no_uploaded_value():
    response = reconcile(
        legacy_csv=LEGACY_PEOPLE,
        target_csv="id,customer_name,phone\n1,Testa Alfa,080-000-0009\n3,Testa Beta,080-000-0002\n",
    )
    assert response.status_code == 200, response.text
    audit = json.dumps(response.json()["audit_package"], ensure_ascii=False)
    for value in PRIVATE:
        assert value not in audit


@pytest.mark.parametrize(
    ("legacy", "target", "mapping"),
    [
        # the new system calls the columns something the sensitive-name list does not know
        (
            LEGACY_PEOPLE,
            "id,customer,contact\n1,Testa Alfa,080-000-0009\n3,Testa Beta,080-000-0002\n",
            {"customer_name": "customer", "phone": "contact"},
        ),
        # and the other way round: only the new system's names give it away
        (
            "id,client,contact\n1,Testa Alpha,080-000-0001\n2,Testa Beta,080-000-0002\n",
            "id,customer_name,phone\n1,Testa Alfa,080-000-0009\n3,Testa Beta,080-000-0002\n",
            {"client": "customer_name", "contact": "phone"},
        ),
    ],
)
def test_redacted_export_covers_the_column_each_private_one_is_mapped_to(
    legacy, target, mapping
):
    response = reconcile(legacy_csv=legacy, target_csv=target, mapping=mapping)
    assert response.status_code == 200, response.text
    export = response.json()["redacted_export"]
    evidence = json.dumps(export["evidence"], ensure_ascii=False)
    for value in PRIVATE:
        assert value not in evidence
    assert export["redaction"]["fields"] == sorted([*mapping, *mapping.values()])
