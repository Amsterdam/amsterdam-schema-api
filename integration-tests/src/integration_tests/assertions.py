import re
from datetime import datetime


def assert_fields(value, fields):
    if not isinstance(value, dict):
        raise TypeError(f"Expected an object, got {type(value).__name__}")
    for key, expected_type in fields.items():
        if key not in value:
            raise ValueError(f"Missing required field: {key}")
        if type(value[key]) is not expected_type:
            raise TypeError(
                f"Invalid type for {key}: expected {expected_type.__name__}, "
                f"got {type(value[key]).__name__} ({value[key]!r})"
            )


def assert_resource(value, resource_type):
    assert_fields(value, {"id": str, "type": str})
    if not value["id"]:
        raise ValueError("Resource ID must not be empty")
    if value["type"] != resource_type:
        raise ValueError(
            f"Expected resource type {resource_type!r}, got {value['type']!r}"
        )


def assert_table(table):
    assert_resource(table, "table")
    assert_fields(table, {"version": str, "schema": dict})
    assert_fields(table["schema"], {"type": str, "properties": dict})
    if table["schema"]["type"] != "object":
        raise ValueError(
            f"Expected table schema type 'object', got {table['schema']['type']!r}"
        )
    for name, field in table["schema"]["properties"].items():
        if not isinstance(field, dict):
            raise TypeError(
                f"Expected an object for table property {name!r}, "
                f"got {type(field).__name__}"
            )


def assert_version(version, *, references=False):
    assert_fields(version, {"status": str, "version": str, "tables": list})
    table_ids = []
    for table in version["tables"]:
        if references:
            assert_fields(table, {"id": str, "$ref": str})
            if not table["$ref"]:
                raise ValueError(f"Table {table['id']!r} reference must not be empty")
            if "schema" in table:
                raise ValueError(
                    f"Table {table['id']!r} reference must not include a schema"
                )
        else:
            assert_table(table)
        table_ids.append(table["id"])
    if len(table_ids) != len(set(table_ids)):
        raise ValueError("Duplicate table IDs")


def assert_dataset(dataset, *, references=False):
    assert_resource(dataset, "dataset")
    assert_fields(dataset, {"defaultVersion": str, "versions": dict})
    if not dataset["versions"]:
        raise ValueError("Dataset has no versions")
    if dataset["defaultVersion"] not in dataset["versions"]:
        raise ValueError(
            f"Default version {dataset['defaultVersion']!r} is missing from versions"
        )
    for major, version in dataset["versions"].items():
        if not re.fullmatch(r"v\d{1,3}", major):
            raise ValueError(
                f"Invalid major version {major!r}: expected v followed by 1-3 digits"
            )
        assert_version(version, references=references)


def assert_scope(scope):
    assert_resource(scope, "scope")
    assert_fields(scope, {"name": str, "accessPackages": dict, "owner": dict})
    assert_fields(scope["accessPackages"], {"production": str, "nonProduction": str})
    assert_fields(scope["owner"], {"$ref": str})


def assert_publisher(publisher):
    assert_resource(publisher, "publisher")
    assert_fields(publisher, {"name": str, "shortname": str, "tags": dict})


def assert_profile(profile):
    assert_resource(profile, "profile")
    assert_fields(profile, {"name": str, "scopes": list, "datasets": dict})
    if not all(isinstance(scope, str) for scope in profile["scopes"]):
        raise TypeError("Profile scopes must all be strings")
    if not all(isinstance(dataset, dict) for dataset in profile["datasets"].values()):
        raise TypeError("Profile datasets must all be objects")


def assert_changelog(item):
    assert_fields(
        item,
        {
            "id": int,
            "dataset_id": str,
            "status": str,
            "object_id": str,
            "operation": str,
            "commit_hash": str,
            "committed_at": str,
            "created_at": str,
            "description": str,
        },
    )
    for key in ("committed_at", "created_at"):
        if datetime.fromisoformat(item[key]).tzinfo is None:
            raise ValueError(f"Changelog {key} must include a timezone: {item[key]!r}")
    if not item["description"]:
        raise ValueError("Changelog description must not be empty")


def assert_page(page, validator):
    assert_fields(page, {"count": int, "results": list})
    if page["count"] < len(page["results"]):
        raise ValueError(
            f"Page count {page['count']} is less than the number of results "
            f"({len(page['results'])})"
        )
    for key in ("next", "previous"):
        if key not in page:
            raise ValueError(f"Missing required pagination field: {key}")
        if page[key] is not None and not isinstance(page[key], str):
            raise TypeError(
                f"Pagination field {key} must be a string or null, "
                f"got {type(page[key]).__name__}"
            )
    for item in page["results"]:
        validator(item)
