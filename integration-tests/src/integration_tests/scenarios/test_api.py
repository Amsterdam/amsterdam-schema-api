import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from integration_tests.assertions import (
    assert_changelog,
    assert_dataset,
    assert_fields,
    assert_profile,
    assert_publisher,
    assert_scope,
    assert_table,
    assert_version,
)
from integration_tests.contexts import json_response
from integration_tests.decorators import scenario
from integration_tests.helpers import (
    check_scope_filters,
    dataset_case,
    items,
    scope_cases,
)


@scenario
def test_status(test_session):
    """
    Check the deployment health route; fail if it is unavailable.
    """
    with json_response(test_session, "/status") as data:
        assert_fields(data, {"status": str})
        assert data["status"] == "online"


@scenario
def test_api_root(test_session):
    """
    Check the API root advertises its resource routes at the configured host.
    """
    with json_response(test_session, "/v1") as data:
        resources = ("datasets", "scopes", "publishers", "profiles", "changelog")
        assert isinstance(data, dict)
        assert {f"/{resource}" for resource in resources} <= data.keys()
        for resource in resources:
            assert (
                data[f"/{resource}"]
                == f"{test_session.base_url.rstrip('/')}/v1/{resource}"
            )


@scenario
def test_openapi(test_session):
    """
    Check the OpenAPI document retains view routes and their supported query parameters.
    """
    with json_response(test_session, "/v1/openapi.json") as data:
        assert_fields(data, {"openapi": str, "info": dict, "paths": dict})
        assert data["openapi"].startswith("3.")
        assert_fields(data["info"], {"title": str, "version": str})
        expected = {
            "/v1/datasets": {"page"},
            "/v1/datasets/{name}": {"tables", "scopes"},
            "/v1/datasets/{name}/{vmajor}": {"tables", "scopes"},
            "/v1/datasets/{name}/{vmajor}/{table_id}": {"scopes"},
            "/v1/scopes": {"page"},
            "/v1/scopes/{id}": set(),
            "/v1/publishers": {"page"},
            "/v1/publishers/{id}": set(),
            "/v1/profiles": {"page"},
            "/v1/profiles/{id}": set(),
            "/v1/changelog": {"page", "from_date"},
            "/v1/changelog/{id}": set(),
            "/v1/changelog/{dataset}": {"from_date"},
        }
        for path, query_params in expected.items():
            operation = data["paths"][path]["get"]
            assert "200" in operation["responses"]
            actual = {
                parameter["name"]
                for parameter in operation.get("parameters", [])
                if parameter["in"] == "query"
            }
            assert query_params <= actual, f"{path}: missing query parameters"


@scenario
def test_datasets(test_session):
    """
    Check dataset list/detail/version/table shapes and consistency across their views.

    Requires at least one dataset with a version and table; missing or changed views
    and malformed responses fail the scenario.
    """
    datasets = items(
        test_session, "/v1/datasets", lambda item: assert_dataset(item, references=True)
    )
    assert datasets, "Import datasets before running deployment tests"
    path, dataset = dataset_case(test_session)
    for major, expected_version in dataset["versions"].items():
        with json_response(test_session, f"{path}/{major}") as version:
            assert_version(version)
            assert version == expected_version
        for expected_table in expected_version["tables"][:1]:
            with json_response(
                test_session, f"{path}/{major}/{expected_table['id']}"
            ) as table:
                assert_table(table)
                assert table == expected_table


@scenario
def test_scopes(test_session):
    """
    Check scope list/detail response shapes and that a listed scope is retrievable.
    """
    scopes = items(test_session, "/v1/scopes", assert_scope)
    assert scopes, "Import scopes before running deployment tests"
    for scope in scopes[:1]:
        identifier = scope["id"].replace("/", "_").lower()
        with json_response(test_session, f"/v1/scopes/{quote(identifier)}") as data:
            assert_scope(data)
            assert data == scope


@scenario
def test_publishers(test_session):
    """
    Check publisher list/detail response shapes and that a listed publisher is retrievable.
    """
    publishers = items(test_session, "/v1/publishers", assert_publisher)
    assert publishers, "Import publishers before running deployment tests"
    identifier = publishers[0]["id"].lower()
    with json_response(test_session, f"/v1/publishers/{quote(identifier)}") as data:
        assert_publisher(data)
        assert data == publishers[0]


@scenario
def test_profiles(test_session):
    """
    Check profile list/detail response shapes and that a listed profile is retrievable.
    """
    profiles = items(test_session, "/v1/profiles", assert_profile)
    assert profiles, "Import profiles before running deployment tests"
    identifier = profiles[0]["id"]
    with json_response(test_session, f"/v1/profiles/{quote(identifier)}") as data:
        assert_profile(data)
        assert data == profiles[0]


@scenario
def test_table_filters(test_session):
    """
    Check table selection on dataset and version views, including empty and unknown IDs.

    Requires a dataset with tables; fails if a filter is ignored or returns the wrong
    subset. An empty value is expected to behave like no table filter.
    """
    path, dataset = dataset_case(test_session)
    table_ids = list(
        dict.fromkeys(
            table["id"]
            for version in dataset["versions"].values()
            for table in version["tables"]
        )
    )
    assert table_ids, "A dataset with tables is required to exercise table filtering"
    missing = "__integration_test_missing_table__"
    assert missing not in table_ids
    selections = [[], table_ids[:1], table_ids[:2], [table_ids[0], missing], [missing]]
    for selected in selections:
        expected_versions = {
            major: {
                **version,
                "tables": [
                    table
                    for table in version["tables"]
                    if not selected or table["id"] in selected
                ],
            }
            for major, version in dataset["versions"].items()
        }
        params = {"tables": ",".join(selected)}
        with json_response(test_session, path, params=params) as data:
            assert_dataset(data)
            assert data == {**dataset, "versions": expected_versions}
        for major, expected in expected_versions.items():
            with json_response(test_session, f"{path}/{major}", params=params) as data:
                assert_version(data)
                assert data == expected


@scenario
def test_scope_filters(test_session):
    """
    Check public and granted scopes on dataset, version, and table views.

    Also checks combined table/scope filters. Requires a schema with restricted
    tables or fields; fails if no such schema is deployed or filtering is incorrect.
    """
    for path, dataset, major, table in scope_cases(test_session):
        check_scope_filters(test_session, path, dataset, major, table)


@scenario
def test_changelog(test_session):
    """
    Check changelog item structure, newest-first ordering, and detail retrieval.

    Requires at least one changelog item; an empty changelog cannot exercise these views.
    """
    entries = items(test_session, "/v1/changelog", assert_changelog)
    assert entries, "Changelog entries are required to exercise detail and date filters"
    timestamps = [datetime.fromisoformat(item["committed_at"]) for item in entries]
    assert timestamps == sorted(timestamps, reverse=True)
    entry = entries[0]
    with json_response(test_session, f"/v1/changelog/{entry['id']}") as data:
        assert_changelog(data)
        assert data == entry


@scenario
def test_changelog_filters(test_session):
    """
    Check changelog dataset and date filters against records discovered from the API.

    Requires changelog items and at least one dataset ID made of letters/underscores
    for the dataset route; fails if filters return unexpected records.
    """
    entries = items(test_session, "/v1/changelog", assert_changelog)
    assert entries, "Changelog entries are required to verify filters are not ignored"
    dataset_ids = {entry["dataset_id"] for entry in entries}
    routable = sorted(
        identifier
        for identifier in dataset_ids
        if re.fullmatch(r"[A-Za-z_]+", identifier)
    )
    assert routable, (
        "Changelog dataset route requires an ID containing only letters/underscores"
    )
    dataset_id = routable[0]
    for path, expected in (
        ("/v1/changelog", entries),
        (
            f"/v1/changelog/{dataset_id}",
            [entry for entry in entries if entry["dataset_id"] == dataset_id],
        ),
        ("/v1/changelog/__integration_test_missing_dataset__", []),
    ):
        actual = items(test_session, path, assert_changelog)
        assert actual == expected
        dates = [datetime.fromisoformat(entry["committed_at"]) for entry in expected]
        # Serialized timestamps use the service's local timezone, as does from_date.
        cutoffs = (
            {
                min(dates).date() - timedelta(days=1),
                max(dates).date(),
                max(dates).date() + timedelta(days=1),
            }
            if dates
            else {datetime.now(UTC).date() + timedelta(days=2)}
        )
        for cutoff in sorted(cutoffs):
            filtered = [
                entry
                for entry in expected
                if datetime.fromisoformat(entry["committed_at"]).date() >= cutoff
            ]
            actual = items(
                test_session,
                path,
                assert_changelog,
                params={"from_date": cutoff.isoformat()},
            )
            assert actual == filtered


@scenario
def test_not_found(test_session):
    """
    Check invalid resource, version, and table IDs return structured JSON 404s.

    Requires one dataset with a table to construct valid dataset paths for the
    invalid-version and invalid-table cases.
    """
    paths = [
        "/v1/datasets/integrationTestMissingDataset",
        "/v1/scopes/__integration_test_missing_scope__",
        "/v1/publishers/__integration_test_missing_publisher__",
        "/v1/profiles/__integration_test_missing_profile__",
        "/v1/changelog/0",
    ]
    path, dataset = dataset_case(test_session)
    missing_version = next(
        f"v{number}"
        for number in range(999, -1, -1)
        if f"v{number}" not in dataset["versions"]
    )
    paths.extend(
        [
            f"{path}/{missing_version}",
            f"{path}/{missing_version}/integrationTestMissingTable",
            f"{path}/{dataset['defaultVersion']}/integrationTestMissingTable",
        ]
    )
    for path in paths:
        with json_response(test_session, path, status=404) as data:
            assert_fields(data, {"detail": str})
            assert data["detail"]
