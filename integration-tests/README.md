# Amsterdam Schema API - Integration Tests

These integration tests have been set up to make sure all environment variables are tested to ensure a correct
deployment of the Amsterdam Schema API. These tests can be run as an integration test suite using pytest or as a
load test using Locust. The tests are designed to be run against a stable, populated environment.

# Installation

Requirements:

* Python >= 3.14
* Recommended: Docker/Docker Compose (or uv for local installs)

## Amsterdam Schema API

The easiest way to run these integration tests locally is by using Docker Compose. This will also start Amsterdam Schema API.

## Running the integration tests

From `integration-tests`, run the following commands to start the API and run the default pytest suite:

```sh
docker compose up --build tests
```

To run Locust against the API started by the integration-tests Compose file:

```sh
docker compose run --rm tests locust \
    -f src/integration_tests/scenarios/test_api.py \
    --host http://web:8000 --headless -u 12 -r 2 -t 1m
```

The test image now runs `pytest` by default; override the Docker command with
`locust ...` as above to run a load test. Pytest uses `BASE_URL` from Compose
unless `--host` is explicitly supplied.

Locust's pytest runner supports only one fixture argument per test and calls that
fixture directly, without resolving dependent fixtures. Keep the optional
`user=None` argument on `test_session`: Locust supplies its user, while pytest uses
the default. The fixture selects the appropriate host and request event hook.

Put shared setup and test data on `FixturesSession` instead of adding fixture
arguments. For example, `test_session.token` contains the placeholder `"foobar"`.
The schema endpoints currently do not require authentication. Replace its value
in `test_session` with real token acquisition when needed, and add further
per-session data in the same way. Pytest creates a session per test; Locust reuses
it across iterations for each simulated user, so acquire or refresh credentials
with that lifetime in mind.

## Deployment contracts

The test suite separates scenarios from reusable support code:

* `scenarios/test_api.py`: API tests.
* `assertions.py`: response structure validators that raise descriptive `ValueError`s
  or `TypeError`s, including when Python optimization is enabled.
* `helpers.py`: pagination, test-data discovery, and shared scope-filter checks.
* `contexts.py`: HTTP response context managers.
* `decorators.py`: scenario failure reporting for Locust.

The scenarios use real HTTP requests and do not import application code or write
to the target environment. They discover IDs rather than relying on fixed dataset
names or record counts. Required fields and JSON types are checked while
additional fields are allowed, so additive API changes remain compatible.

Coverage includes the status and API root, paginated lists, resource details,
dataset versions and tables, JSON 404 responses, and the OpenAPI paths and query
parameters. Pagination checks counts, unique records, and navigation links.
Table filters are checked with empty, known, multiple, mixed, and nonexistent IDs.
Scope filters are checked with public and granted scopes at dataset, version,
and table level, including combined table/scope filters. Changelog checks cover
ordering, dataset selection, and date boundaries that retain and exclude records.
Contract failures inside response checks are also recorded as failed Locust
requests, even when the HTTP response is successful. Discovery and cross-response
failures additionally appear as `CONTRACT` failures, so they also cause a nonzero
Locust exit code. Expected 404 responses count as successful contract checks.

Run against a stable, populated environment: import datasets (including at least
one table with restricted fields or scope access), scopes, publishers, profiles,
and changelog entries. Missing data needed to exercise functionality fails
explicitly rather than silently skipping coverage or passing on empty results.
Changelog dataset-filter checks need at least one dataset ID consisting of
letters/underscores, matching the current route. No production data is seeded
or changed by this suite. Changes to records while pagination is running can
invalidate comparisons; run the deployment gate before enabling concurrent writes.

These are structural and behavioral contracts, not snapshots of dataset contents.
They cannot detect removal of a particular dataset or field if the remaining
data still satisfies the contract.
