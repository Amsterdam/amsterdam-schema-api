from locust.clients import HttpSession


class FixturesSession(HttpSession):
    def __init__(self, base_url, request_event, user):
        super().__init__(base_url=base_url, request_event=request_event, user=user)
