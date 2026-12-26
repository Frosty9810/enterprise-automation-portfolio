import json
import unittest
from http.server import HTTPServer
from threading import Thread
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from service import Handler


class GraphQLRequests(unittest.TestCase):
    def setUp(self):
        app = HTTPServer(("127.0.0.1", 0), Handler)
        app.ledger = Mock()
        app.ledger.case.side_effect = lambda event: {"event": event}
        self.case = app.ledger.case
        self.addCleanup(app.server_close)
        worker = Thread(target=app.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(app.shutdown)
        self.url = f"http://127.0.0.1:{app.server_port}/graphql"

    def post(self, **fields):
        body = {
            "operationName": "Inspect",
            "query": 'query Ping { __typename } query Inspect($event: ID! = "evt_default") { case(event: $event) { event } }',
        } | fields
        request = Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.load(response)

    def test_object_binds_variables_for_named_operation(self):
        self.assertEqual(
            self.post(variables={"event": "evt_demo"}),
            (200, {"data": {"case": {"event": "evt_demo"}}}),
        )
        self.case.assert_called_once_with("evt_demo")

    def test_missing_or_null_variables_use_defaults(self):
        for fields in ({}, {"variables": None}):
            with self.subTest(fields=fields):
                self.assertEqual(
                    self.post(**fields), (200, {"data": {"case": {"event": "evt_default"}}})
                )

    def test_malformed_variables_are_rejected_before_execution(self):
        for variables in ('{"event":"evt_demo"}', "", [], [1], 0, 1, False, True):
            with self.subTest(variables=variables):
                status, message = self.post(variables=variables)
                self.assertEqual(status, 400)
                self.assertEqual(message, "Expected variables object")
        self.case.assert_not_called()
