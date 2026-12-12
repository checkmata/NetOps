import unittest
from unittest.mock import patch
import live
from app import diagnose, Snapshot


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.event = {"phase": "failover", "timestamp": 100,
                      "snapshot": {"device": "hospital-edge", "state": {"admin": "down"},
                                   "metrics": {"admin_down_events": 1}, "logs": ["backup Established"]}}

    def test_state_alone_is_insufficient(self):
        self.event["snapshot"]["metrics"] = {}
        self.assertIsNone(diagnose(Snapshot(**self.event["snapshot"]))["cause"])

    @patch("live.time.time", return_value=101)
    @patch("live.call")
    def test_roundtrip(self, call, clock):
        labels = {"device": "hospital-edge", "__name__": "netops_admin_down_events"}
        prom = {"status": "success", "data": {"resultType": "vector", "result": [
            {"metric": labels, "value": [101, "1"]}]}}
        logs = {"status": "success", "data": {"resultType": "streams", "result": [
            {"stream": labels, "values": [["100000000000", "backup Established"]]}]}}
        call.side_effect = [None, None, prom, logs, None]
        result = live.from_services(self.event, "test")
        self.assertEqual(result, self.event["snapshot"])
        self.assertEqual(diagnose(Snapshot(**result))["cause"], "primary_admin_down")
        self.assertEqual(call.call_args.kwargs["method"], "DELETE")

    @patch("live.call")
    def test_gateway_cleanup_on_loki_error(self, call):
        call.side_effect = [None, ConnectionError(), None]
        with self.assertRaises(ConnectionError):
            live.from_services(self.event, "test")
        self.assertEqual(call.call_args.args[0], call.call_args_list[0].args[0])
        self.assertEqual(call.call_args.kwargs["method"], "DELETE")
