"""Serial framing regressions that run without ROS or serial hardware."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2_ws/src/motor_bridge"))

from motor_bridge import protocol


class ProtocolTests(unittest.TestCase):
    def test_known_wire_frames(self):
        self.assertEqual(protocol.pack_heartbeat().hex(), "aa55030003")
        self.assertEqual(
            protocol.pack_set_vel(150, 120, -800).hex(),
            "aa55020696007800e0fcf6",
        )

    def test_corrupt_frame_does_not_delay_following_valid_frame(self):
        damaged = bytearray(protocol.pack_set_vel(150, 120, -800))
        damaged[-1] ^= 1
        valid = protocol.pack_frame(protocol.CMD_ACK, b"\x03")
        parser = protocol.FrameParser()
        # The valid frame must be returned now, without waiting for another read.
        self.assertEqual(
            parser.feed(bytes(damaged) + valid),
            [(protocol.CMD_ACK, b"\x03")],
        )
        self.assertEqual(parser.feed(b""), [])

    def test_partial_header_survives_noise_between_reads(self):
        parser = protocol.FrameParser()
        frame = protocol.pack_heartbeat()
        self.assertEqual(parser.feed(b"noise\xaa"), [])
        self.assertEqual(parser.feed(frame[1:3]), [])
        self.assertEqual(parser.feed(frame[3:]), [(protocol.CMD_HEARTBEAT, b"")])

    def test_frame_can_be_split_at_every_byte_boundary(self):
        frame = protocol.pack_set_vel(-200, 100, 300)
        expected = [(protocol.CMD_SET_VEL, protocol.VEL_STRUCT.pack(-200, 100, 300))]
        for split in range(1, len(frame)):
            with self.subTest(split=split):
                parser = protocol.FrameParser()
                self.assertEqual(parser.feed(frame[:split]), [])
                self.assertEqual(parser.feed(frame[split:]), expected)

    def test_consecutive_frames_preserve_order_with_overlapping_header(self):
        data = b"\xaa" + protocol.pack_heartbeat() + protocol.pack_set_mode(2)
        self.assertEqual(
            protocol.FrameParser().feed(data),
            [(protocol.CMD_HEARTBEAT, b""), (protocol.CMD_SET_MODE, b"\x02")],
        )


    def test_oversized_feedback_length_does_not_hide_next_frame(self):
        parser = protocol.FrameParser(mcu_feedback=True)
        ack = protocol.pack_frame(protocol.CMD_ACK, b"\x03")
        bad = protocol.HEADER + bytes([protocol.CMD_LINE, 255])
        self.assertEqual(parser.feed(bad + ack), [(protocol.CMD_ACK, b"\x03")])
        self.assertEqual(parser.feed(protocol.pack_frame(protocol.CMD_VOICE_DONE, b"ab")), [])


if __name__ == "__main__":
    unittest.main()
