"""Frame builders/parsers for the V0.5.0 BLE protocol (reference/ble-protocol.md)."""

import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path

_PATH = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "picpak"
    / "integration"
    / "custom_components"
    / "picpak"
    / "protocol.py"
)
_spec = importlib.util.spec_from_file_location("picpak_protocol", _PATH)
proto = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = proto
_spec.loader.exec_module(proto)


class ImageUploadFrames(unittest.TestCase):
    def setUp(self):
        self.data = bytes(range(256)) * 117 + bytes(48)  # 30,000 bytes
        self.assertEqual(len(self.data), proto.FRAME_BYTES)

    def test_packet_layout_matches_reference(self):
        packets = proto.image_packets(7, self.data)
        self.assertEqual(len(packets), 150)
        first, last = packets[0], packets[-1]
        self.assertEqual(first[:8], bytes([0xAA, 0x01, 7, 0, 0, 0, 200, 0]))
        self.assertEqual(len(first), 200 + 9)
        self.assertEqual(first[-1], 0xFF)
        self.assertEqual(last[4], 149)
        self.assertEqual(last[5], 1)
        self.assertTrue(all(p[5] == 0 for p in packets[:-1]))
        self.assertEqual(b"".join(p[8:-1] for p in packets), self.data)

    def test_uneven_tail_and_limits(self):
        packets = proto.image_packets(1, b"x" * 450, chunk=200)
        self.assertEqual([p[6] for p in packets], [200, 200, 50])
        with self.assertRaises(ValueError):
            proto.image_packets(0, b"x")
        with self.assertRaises(ValueError):
            proto.image_packets(1, b"x", chunk=237)

    def test_md5_commit(self):
        packet = proto.md5_packet(0x0102, self.data)
        self.assertEqual(len(packet), 22)
        self.assertEqual(packet[:5], bytes([0xAA, 0x04, 0x02, 0x01, 0x00]))
        self.assertEqual(packet[5:21], hashlib.md5(self.data).digest())
        self.assertEqual(packet[-1], 0xFF)

    def test_readback_chunk_round_trip(self):
        upload = proto.image_packets(3, self.data)[10]
        readback = bytes([0xAA, 0x02]) + upload[2:]
        chunk = proto.parse_image_chunk(readback)
        self.assertEqual((chunk.image_id, chunk.index, chunk.last), (3, 10, False))
        self.assertEqual(chunk.data, self.data[2000:2200])


class ControlFrames(unittest.TestCase):
    def test_simple_requests(self):
        self.assertEqual(proto.display_packet(5), bytes([0xAA, 0x36, 5, 0, 0xFF]))
        self.assertEqual(proto.delete_packet(700), bytes([0xAA, 0x32, 0xBC, 0x02, 0xFF]))
        self.assertEqual(proto.device_version_packet(), bytes([0xAA, 0x08, 0x02, 0xFF]))
        self.assertEqual(proto.capability_packet(), bytes([0xAA, 0x09, 0x00, 0xFF]))
        # The stock parser rejects frames shorter than 4 bytes.
        for frame in (
            proto.capability_packet(),
            proto.get_all_packet(),
            proto.get_display_state_packet(),
            proto.device_version_packet(),
            proto.read_request(1),
        ):
            self.assertGreaterEqual(len(frame), 4)

    def test_capability_values_from_reference(self):
        frame = bytes([0xAA, 0x09, 3, 0xF4, 0x01, 0xBC, 0x02, 0x02, 0x02, 0, 0, 0, 0, 0xFF])
        self.assertEqual(
            proto.parse_capability(frame), {"legacy": 3, "max_images": 500, "att": 700, "flags": 0x202}
        )

    def test_status_and_error_frames(self):
        self.assertEqual(proto.parse_status(bytes([0xAA, 0x04, 7, 0, 0, 0xFF]), 0x04), (7, 0))
        with self.assertRaisesRegex(ValueError, "0x107"):
            proto.parse_status(bytes([0xAA, 0xEE, 0x01, 0x07, 0x01, 0xFF]), 0x04)

    def test_bitmap_and_display_state(self):
        bitmap = bytearray(88)
        bitmap[0] = 0b101  # ids 1 and 3
        bitmap[87] = 0b1000  # id 700
        frame = bytes([0xAA, 0x34]) + bitmap + b"\xff"
        self.assertEqual(proto.parse_bitmap(frame), [1, 3, 700])
        self.assertEqual(
            proto.parse_display_state(bytes([0xAA, 0x38, 3, 0, 1, 1, 0xFF])),
            {"image_id": 3, "busy": True, "present": True},
        )

    def test_device_version(self):
        frame = (
            bytes([0xAA, 0x08, 0x3C, 0x0F, 87, 2])
            + b"HW"
            + bytes([3])
            + b"0.5"
            + bytes([2])
            + b"SN"
            + b"\xff"
        )
        self.assertEqual(
            proto.parse_device_version(frame),
            {
                "battery_mv": 3900,
                "battery_percent": 87,
                "hw_version": "HW",
                "sw_version": "0.5",
                "serial": "SN",
            },
        )


class OtaFrames(unittest.TestCase):
    def test_start_is_33_bytes(self):
        frame = proto.ota_start_packet(1234, "V9.9.9-test")
        self.assertEqual(len(frame), 33)
        self.assertEqual(frame[2:6], (1234).to_bytes(4, "little"))
        self.assertEqual(frame[6:17], b"V9.9.9-test")

    def test_data_frames(self):
        packets = proto.ota_data_packets(b"y" * 500, chunk=237)
        self.assertEqual([len(p) for p in packets], [237 + 7, 237 + 7, 26 + 7])
        self.assertEqual(packets[-1][2:6], bytes([2, 0, 1, 26]))
        self.assertEqual(proto.parse_ota_ack(bytes([0xAA, 0x1F, 2, 0, 0, 0xFF])), (2, 0))


if __name__ == "__main__":
    unittest.main()
