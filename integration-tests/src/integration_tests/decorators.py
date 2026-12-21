from functools import wraps


def scenario(function):
    @wraps(function)
    def run(test_session):
        try:
            function(test_session)
        except (
            AssertionError,
            ValueError,
            KeyError,
            TypeError,
            StopIteration,
        ) as error:
            if test_session.user is not None:
                from locust.exception import CatchResponseError

                # Discovery and cross-response comparisons also need to fail load runs.
                test_session.request_event.fire(
                    request_type="CONTRACT",
                    name=function.__name__,
                    response_time=0,
                    response_length=0,
                    exception=error,
                    context={},
                )
                raise CatchResponseError(str(error)) from error
            raise

    return run
