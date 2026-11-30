import importlib
import json
import unittest
from types import SimpleNamespace
from unittest import mock


experiment_module = importlib.import_module("remla.labcontrol.Experiment")


class WebSocket:
    def __init__(self, json_protocol=True):
        self.subprotocol = experiment_module.JSON_SUBPROTOCOL if json_protocol else None
        self.frames = []

    async def send(self, frame):
        self.frames.append(frame)

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class LabCapabilitiesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.experiment = experiment_module.Experiment("RemoteLabs")
        self.experiment._runtime_state = "ready"
        self.experiment.disconnect_client = mock.AsyncMock()

    def capability_events(self, websocket):
        return [frame["payload"]["data"]
                for frame in map(json.loads, websocket.frames)
                if frame["type"] == "event" and frame["payload"]["name"] == "lab.capabilities"]

    async def test_each_json_connection_receives_only_configured_public_capabilities(self):
        provider = SimpleNamespace(name="PEpdu", secret="never expose this")
        self.experiment.devices = {
            "Multimeter": SimpleNamespace(name="Multimeter", power_route=(provider, "Outlet6")),
            "PEpdu": provider,
            "Pot": SimpleNamespace(name="Pot"),
            "Electrometer": SimpleNamespace(name="Electrometer", power_route=(provider, "Outlet5")),
        }
        self.experiment.snapshot_config = SimpleNamespace(secret="private snapshot settings")
        for _ in range(2):
            websocket = WebSocket()
            await self.experiment.handleConnection(websocket, "/")
            self.assertEqual(self.capability_events(websocket), [{
                "powerDevices": ["Electrometer", "Multimeter"],
                "stillCapture": True,
            }])
            self.assertNotIn("Outlet", "".join(websocket.frames))
            self.assertNotIn("never expose", "".join(websocket.frames))
            self.assertNotIn("private snapshot settings", "".join(websocket.frames))

    async def test_disabled_lab_and_legacy_connection_do_not_leak_capabilities(self):
        self.experiment.devices = {"Pot": SimpleNamespace(name="Pot")}
        websocket = WebSocket()
        await self.experiment.handleConnection(websocket, "/")
        self.assertEqual(self.capability_events(websocket), [{
            "powerDevices": [], "stillCapture": False,
        }])

        legacy = WebSocket(json_protocol=False)
        await self.experiment.handleConnection(legacy, "/")
        self.assertTrue(legacy.frames)
        self.assertFalse(any("lab.capabilities" in frame for frame in legacy.frames))
