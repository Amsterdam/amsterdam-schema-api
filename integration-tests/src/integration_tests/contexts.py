from contextlib import contextmanager


@contextmanager
def json_response(session, path, *, params=None, status=200):
    with session.get(
        path,
        params=params,
        headers={"Accept": "application/json"},
        catch_response=True,
        timeout=30,
        allow_redirects=False,
    ) as response:
        try:
            assert response.status_code == status, (
                f"{response.url or path}: expected {status}, got {response.status_code}; "
                f"transport error: {getattr(response, 'error', None)}"
            )
            assert response.headers["Content-Type"].split(";")[0] == "application/json"
            yield response.json()
            response.success()
        except (AssertionError, ValueError, KeyError, TypeError) as error:
            # Record contract failures in Locust statistics as well as failing pytest.
            response.failure(f"{path}: {error}")
            raise
