from urllib.parse import parse_qs, quote, urlsplit

from integration_tests.assertions import (
    assert_dataset,
    assert_page,
    assert_table,
    assert_version,
)
from integration_tests.contexts import json_response


def items(session, path, validator, *, params=None):
    page_number = 1
    collected = []
    expected_count = None
    while True:
        with json_response(
            session, path, params={**(params or {}), "page": page_number}
        ) as page:
            assert_page(page, validator)
            if expected_count is None:
                expected_count = page["count"]
            assert page["count"] == expected_count, (
                "Collection changed during pagination"
            )
            assert (page["previous"] is None) == (page_number == 1)
            collected.extend(page["results"])
            assert len(collected) <= expected_count
            identifiers = [item["id"] for item in collected]
            assert len(identifiers) == len(set(identifiers)), (
                "Pagination repeated results"
            )
            for key, offset in (("next", 1), ("previous", -1)):
                if page[key] is not None:
                    link = urlsplit(page[key])
                    assert link.scheme in ("http", "https")
                    assert link.netloc == urlsplit(session.base_url).netloc
                    assert link.path == urlsplit(f"{session.base_url}{path}").path
                    linked_page = parse_qs(link.query).get("page", ["1"])
                    assert linked_page == [str(page_number + offset)]
                    for name, value in (params or {}).items():
                        assert parse_qs(link.query)[name] == [value]
            if page["next"] is None:
                assert len(collected) == expected_count, "Pagination lost results"
                return collected
            assert page["results"], "Empty page has a next link"
            page_number += 1


def dataset_case(session):
    for summary in items(
        session, "/v1/datasets", lambda item: assert_dataset(item, references=True)
    ):
        if any(version["tables"] for version in summary["versions"].values()):
            path = f"/v1/datasets/{quote(summary['id'], safe='')}"
            with json_response(session, path) as dataset:
                assert_dataset(dataset)
                assert dataset["id"] == summary["id"]
            return path, dataset
    raise AssertionError("Import a dataset with tables to exercise dataset views")


def auth_ids(value):
    auth = value.get("auth", "OPENBAAR")
    if not isinstance(auth, list):
        auth = [auth]
    return {entry["id"] if isinstance(entry, dict) else entry for entry in auth}


def expected_properties(dataset, table, scopes):
    if not (auth_ids(dataset) & scopes and auth_ids(table) & scopes):
        return set()
    properties = {
        name
        for name, field in table["schema"]["properties"].items()
        if auth_ids(field) & scopes
    }
    identifier = table["schema"].get("identifier", ["id"])
    if isinstance(identifier, list) and len(identifier) > 1:
        # Scope filtering materializes the implicit ID of composite-key tables.
        properties.add("id")
    return properties


def scope_cases(session):
    cases = {}
    for summary in items(
        session, "/v1/datasets", lambda item: assert_dataset(item, references=True)
    ):
        path = f"/v1/datasets/{quote(summary['id'], safe='')}"
        with json_response(session, path) as dataset:
            assert_dataset(dataset)
            for major, version in dataset["versions"].items():
                for table in version["tables"]:
                    public = expected_properties(dataset, table, {"OPENBAAR"})
                    if set(table["schema"]["properties"]) - public:
                        restriction = "field" if public else "table"
                        cases.setdefault(restriction, (path, dataset, major, table))
                        if len(cases) == 2:
                            return cases.values()
    assert cases, (
        "A dataset with scope-restricted tables or fields is required to verify scope filtering"
    )
    return cases.values()


def check_scope_filters(test_session, path, dataset, major, table):
    scopes = auth_ids(dataset) | auth_ids(table)
    for field in table["schema"]["properties"].values():
        scopes |= auth_ids(field)
    granted = ",".join(sorted(scope.replace("/", "_").lower() for scope in scopes))
    for query in ("openbaar", granted):
        allowed = {scope.replace("_", "/").upper() for scope in query.split(",")} | {
            "OPENBAAR"
        }
        expected = expected_properties(dataset, table, allowed)
        for endpoint in (path, f"{path}/{major}", f"{path}/{major}/{table['id']}"):
            with json_response(
                test_session, endpoint, params={"scopes": query}
            ) as data:
                if endpoint == path:
                    assert_dataset(data)
                    result = data["versions"][major]
                elif endpoint == f"{path}/{major}":
                    assert_version(data)
                    result = data
                else:
                    assert_table(data)
                    result = {"tables": [data]}
                actual = next(
                    item for item in result["tables"] if item["id"] == table["id"]
                )
                assert set(actual["schema"]["properties"]) == expected
        for endpoint in (path, f"{path}/{major}"):
            with json_response(
                test_session, endpoint, params={"tables": table["id"], "scopes": query}
            ) as data:
                if endpoint == path:
                    assert_dataset(data)
                    versions = data["versions"]
                else:
                    assert_version(data)
                    versions = {major: data}
                for version in versions.values():
                    assert all(item["id"] == table["id"] for item in version["tables"])
                actual = versions[major]["tables"]
                assert len(actual) == 1
                assert set(actual[0]["schema"]["properties"]) == expected
