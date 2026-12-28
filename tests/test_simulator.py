"""Desktop Python unit test suite for Railroad Signal Simulator.

Mocks MicroPython's `machine` module and `time.sleep_ms`/`ticks_*` helpers so all
driver, signaling, potentiometer, and boot-safety logic can be verified on a PC:

    python -m unittest discover -s tests -v
"""

import contextlib
import io
import os
import struct
import sys
import time
import types
import unittest

# Ensure project root is on sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Patch MicroPython time helpers onto CPython's `time` module before importing project code
if not hasattr(time, 'sleep_ms'):
    time.sleep_ms = lambda ms: None
if not hasattr(time, 'ticks_ms'):
    time.ticks_ms = lambda: int(time.monotonic() * 1000)
if not hasattr(time, 'ticks_diff'):
    time.ticks_diff = lambda a, b: a - b


class FakePin:
    OUT = 1
    IN = 0

    def __init__(self, pin_id, mode=None, value=None):
        self.pin_id = pin_id
        self.mode = mode
        self._value = value
        self.history = [] if value is None else [value]

    def value(self, v=None):
        if v is None:
            return self._value
        self._value = v
        self.history.append(v)


class FakeADC:
    def __init__(self, pin, readings=None):
        self.pin = pin
        self._readings = list(readings) if readings is not None else [0]
        self._idx = 0

    def read_u16(self):
        val = self._readings[self._idx % len(self._readings)]
        self._idx += 1
        return val


class FakeI2C:
    def __init__(self, bus=0, sda=None, scl=None, freq=400000, present_addrs=None, fail_on_write=None):
        self.bus = bus
        self.sda = sda
        self.scl = scl
        self.freq = freq
        self.present_addrs = set(present_addrs) if present_addrs is not None else {0x40, 0x41, 0x42}
        self.fail_on_write = fail_on_write  # Optional callable(addr, reg, data) -> bool
        self.writes = []  # List of (addr, reg, bytes)
        self.regs = {}    # (addr, reg) -> int

    def writeto_mem(self, addr, reg, data):
        raw = bytes(data)
        if addr not in self.present_addrs:
            raise OSError(5, 'EIO')
        if self.fail_on_write and self.fail_on_write(addr, reg, raw):
            raise OSError(5, 'EIO')
        self.writes.append((addr, reg, raw))
        for offset, byte in enumerate(raw):
            self.regs[(addr, reg + offset)] = byte

    def readfrom_mem(self, addr, reg, nbytes):
        if addr not in self.present_addrs:
            raise OSError(5, 'EIO')
        return bytes(self.regs.get((addr, reg + i), 0) for i in range(nbytes))

    def scan(self):
        return sorted(self.present_addrs)


# Install fake `machine` module for CPython imports
fake_machine = types.ModuleType('machine')
fake_machine.ADC = FakeADC
fake_machine.I2C = FakeI2C
fake_machine.Pin = FakePin
sys.modules['machine'] = fake_machine

from lib.pca9685 import PCA9685  # noqa: E402
import config  # noqa: E402
import main as sim  # noqa: E402


def make_cfg(**overrides):
    defaults = dict(
        I2C_BUS=0,
        I2C_SDA_PIN=0,
        I2C_SCL_PIN=1,
        OE_PIN=2,
        SPEED_POT_PIN=26,
        TRAIN_SPEED_MS=16000,
        USE_SPEED_POT=False,
        SLOW_SPEED_MS=16000,
        FAST_SPEED_MS=1000,
        INVERT_POT=False,
        BOOT_USB_WAIT_MS=0,
        TRACK_BLOCKS=(0, 1, 0, 0, 0),
        INVERT=True,
        OPEN_DRAIN=True,
        PWM_FREQ_HZ=1000,
        BRIGHTNESS=4000,
        COLOR_BRIGHTNESS={'R': 4000, 'Y': 4000, 'G': 1200},
        SIGNAL_WIRING=[
            (0x40, 0, 1, 2),
            (0x40, 3, 4, 5),
            (0x40, 6, 7, 8),
            (0x40, 9, 10, 11),
            (0x40, 12, 13, 14),
        ],
    )
    defaults.update(overrides)
    return types.SimpleNamespace(**defaults)


class TestPCA9685Driver(unittest.TestCase):
    def test_reset_enforces_open_drain_mode2_first_and_clears_all_channels(self):
        i2c = FakeI2C(present_addrs={0x40})
        PCA9685(i2c, 0x40, open_drain=True, invert=True, freq_hz=1000)

        # Verify exact datasheet-safe initialization sequence
        expected = [
            (0x40, 0x01, bytes([0x12])),                       # 1. MODE2 = OUTNE_HIGH_Z | INVRT (OUTDRV=0)
            (0x40, 0x00, bytes([0x30])),                       # 2. MODE1 = AI | SLEEP
            (0x40, 0xFA, struct.pack('<HH', 0, 0x1000)),       # 3. ALL_LED FULL OFF (clears soft-reboot state)
            (0x40, 0xFE, bytes([5])),                          # 4. PRE_SCALE = 5 (~1017 Hz) while SLEEP=1
            (0x40, 0x00, bytes([0x20])),                       # 5. MODE1 = AI (wake oscillator)
            (0x40, 0x00, bytes([0xA0])),                       # 6. MODE1 = RESTART | AI
        ]
        self.assertEqual(i2c.writes, expected)

    def test_mode2_all_four_combinations(self):
        cases = [
            (True, True, 0x12),    # Open-Drain + Invert + High-Z OE
            (False, True, 0x16),   # Totem-Pole + Invert + High-Z OE
            (True, False, 0x02),   # Open-Drain + Non-Invert + High-Z OE
            (False, False, 0x06),  # Totem-Pole + Non-Invert + High-Z OE
        ]
        for open_drain, invert, expected_mode2 in cases:
            i2c = FakeI2C(present_addrs={0x40})
            PCA9685(i2c, 0x40, open_drain=open_drain, invert=invert)
            self.assertEqual(i2c.writes[0], (0x40, 0x01, bytes([expected_mode2])))

    def test_prescale_clamping_and_zero_freq_guard(self):
        i2c_low = FakeI2C(present_addrs={0x40})
        PCA9685(i2c_low, 0x40, freq_hz=0)
        self.assertEqual(i2c_low.regs[(0x40, 0xFE)], 255)

        i2c_high = FakeI2C(present_addrs={0x40})
        PCA9685(i2c_high, 0x40, freq_hz=5000)
        self.assertEqual(i2c_high.regs[(0x40, 0xFE)], 3)

    def test_set_duty_standard_and_sw_inverted(self):
        i2c = FakeI2C(present_addrs={0x40})
        board = PCA9685(i2c, 0x40)
        i2c.writes.clear()

        board.set_duty(2, 0, sw_invert=False)
        board.set_duty(2, 1200, sw_invert=False)
        board.set_duty(2, 4095, sw_invert=False)
        board.set_duty(3, 0, sw_invert=True)
        board.set_duty(3, 1200, sw_invert=True)
        board.set_duty(3, 4095, sw_invert=True)

        self.assertEqual(i2c.writes, [
            (0x40, 0x06 + 8, struct.pack('<HH', 0, 0x1000)),
            (0x40, 0x06 + 8, struct.pack('<HH', 0, 1200)),
            (0x40, 0x06 + 8, struct.pack('<HH', 0x1000, 0)),
            (0x40, 0x06 + 12, struct.pack('<HH', 0x1000, 0)),
            (0x40, 0x06 + 12, struct.pack('<HH', 0, 4096 - 1200)),
            (0x40, 0x06 + 12, struct.pack('<HH', 0, 0x1000)),
        ])


class TestSignalClass(unittest.TestCase):
    def test_per_color_brightness_and_caching(self):
        cfg = make_cfg(COLOR_BRIGHTNESS={'R': 4000, 'Y': 3500, 'G': 1200})
        i2c = FakeI2C(present_addrs={0x40})
        board = PCA9685(i2c, 0x40, open_drain=True, invert=True)
        sig = sim.Signal(board, 0, 1, 2, invert=True, cfg=cfg)
        i2c.writes.clear()

        # First call sets R=0, Y=0, then G=1200
        sig.set_aspect('G')
        self.assertEqual(sig.state, 'G')
        self.assertEqual(len(i2c.writes), 3)
        self.assertEqual(i2c.writes[-1], (0x40, 0x06 + 8, struct.pack('<HH', 0, 1200)))

        # Setting same aspect performs zero I2C writes
        i2c.writes.clear()
        sig.set_aspect('G')
        self.assertEqual(i2c.writes, [])

        # Transition G -> R skips unchanged Y (only turns G off, then R on)
        sig.set_aspect('R')
        self.assertEqual(i2c.writes, [
            (0x40, 0x06 + 8, struct.pack('<HH', 0, 0x1000)),  # G OFF first
            (0x40, 0x06 + 0, struct.pack('<HH', 0, 4000)),    # R ON second
        ])

    def test_i2c_emi_error_recovers_on_next_update(self):
        cfg = make_cfg()
        fail_flag = {'fail': True}
        i2c = FakeI2C(present_addrs={0x40})
        board = PCA9685(i2c, 0x40)
        sig = sim.Signal(board, 0, 1, 2, invert=True, cfg=cfg)

        i2c.fail_on_write = lambda addr, reg, data: fail_flag['fail']
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sig.set_aspect('R')
        self.assertIn('I2C write error on board 0x40', buf.getvalue())
        self.assertIsNone(sig.state)
        self.assertEqual(sig._pin_duties, {})

        # Next update succeeds cleanly
        fail_flag['fail'] = False
        sig.set_aspect('R')
        self.assertEqual(sig.state, 'R')

    def test_virtual_demo_signal_tracks_state_without_hardware(self):
        sig = sim.Signal(None, 0, 1, 2)
        sig.set_aspect('Y')
        self.assertEqual(sig.state, 'Y')
        sig.set_aspect('R')
        self.assertEqual(sig.state, 'R')


class TestSignalingLogicAndScaling(unittest.TestCase):
    def test_five_block_cascade_and_wraparound(self):
        blocks = [0, 1, 0, 0, 0]
        signals = [sim.Signal(None, 0, 1, 2) for _ in range(5)]

        expected_steps = [
            (['Y', 'R', 'G', 'G', 'G'], [0, 1, 0, 0, 0]),
            (['G', 'Y', 'R', 'G', 'G'], [0, 0, 1, 0, 0]),
            (['G', 'G', 'Y', 'R', 'G'], [0, 0, 0, 1, 0]),
            (['G', 'G', 'G', 'Y', 'R'], [0, 0, 0, 0, 1]),
            (['R', 'G', 'G', 'G', 'Y'], [1, 0, 0, 0, 0]),
        ]
        for expected_aspects, expected_blocks in expected_steps:
            self.assertEqual(blocks, expected_blocks)
            sim.update_signal_lights(blocks, signals)
            self.assertEqual([s.state for s in signals], expected_aspects)
            sim.move_trains(blocks)

    def test_seven_block_partial_second_board(self):
        wiring = [
            (0x40, 0, 1, 2), (0x40, 3, 4, 5), (0x40, 6, 7, 8),
            (0x40, 9, 10, 11), (0x40, 12, 13, 14),
            (0x41, 0, 1, 2), (0x41, 3, 4, 5),
        ]
        i2c = FakeI2C(present_addrs={0x40, 0x41})
        addrs = sorted(set(w[0] for w in wiring))
        boards, errors = sim.setup_boards(i2c, addrs)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(boards.keys()), [0x40, 0x41])

        signals = sim.build_signals(wiring, boards)
        blocks = [1, 0, 0, 0, 0, 0, 0]
        sim.update_signal_lights(blocks, signals)
        # Block 0 occupied -> Signal 0 is R, Signal 6 (wrapping around) is Y, rest G
        self.assertEqual([s.state for s in signals], ['R', 'G', 'G', 'G', 'G', 'G', 'Y'])

    def test_missing_middle_board_preserves_alignment(self):
        wiring = [
            (0x40, 0, 1, 2),
            (0x41, 0, 1, 2),  # Missing board!
            (0x42, 0, 1, 2),
        ]
        i2c = FakeI2C(present_addrs={0x40, 0x42})
        boards, errors = sim.setup_boards(i2c, [0x40, 0x41, 0x42])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0][0], 0x41)

        signals = sim.build_signals(wiring, boards)
        self.assertIsNotNone(signals[0])
        self.assertIsNone(signals[1])
        self.assertIsNotNone(signals[2])

        blocks = [0, 0, 1]
        sim.update_signal_lights(blocks, signals)
        self.assertEqual(sim.format_signal_state(signals), 'G, --, R')

    def test_signal_count_mismatch_does_not_crash_format(self):
        signals = [sim.Signal(None, 0, 1, 2) for _ in range(5)]
        blocks = [0, 1, 0]  # Fewer blocks than signals
        sim.update_signal_lights(blocks, signals)
        self.assertEqual(sim.format_signal_state(signals), 'Y, R, G, -, -')


class TestPotentiometerSpeed(unittest.TestCase):
    def test_fixed_mode_and_floor(self):
        cfg = make_cfg(TRAIN_SPEED_MS=4000)
        self.assertEqual(sim.read_speed_ms(None, cfg=cfg), 4000)
        cfg_tiny = make_cfg(TRAIN_SPEED_MS=10)
        self.assertEqual(sim.read_speed_ms(None, cfg=cfg_tiny), 50)

    def test_pot_endpoints_midpoint_and_averaging(self):
        cfg = make_cfg(SLOW_SPEED_MS=16000, FAST_SPEED_MS=1000, INVERT_POT=False)

        # End-zone clamping reaches exact slow & fast limits
        self.assertEqual(sim.read_speed_ms(FakeADC(26, [200]), cfg=cfg), 16000)
        self.assertEqual(sim.read_speed_ms(FakeADC(26, [65300]), cfg=cfg), 1000)

        # Midpoint (500 + 65000) / 2 = 32750 -> 8500ms
        self.assertEqual(sim.read_speed_ms(FakeADC(26, [32750]), cfg=cfg), 8500)

        # 8-sample averaging smooths alternating noise around midpoint
        noisy = [32250, 33250] * 4
        self.assertEqual(sim.read_speed_ms(FakeADC(26, noisy), cfg=cfg), 8500)

    def test_invert_pot_swaps_endpoints(self):
        cfg = make_cfg(SLOW_SPEED_MS=16000, FAST_SPEED_MS=1000, INVERT_POT=True)
        self.assertEqual(sim.read_speed_ms(FakeADC(26, [200]), cfg=cfg), 1000)
        self.assertEqual(sim.read_speed_ms(FakeADC(26, [65300]), cfg=cfg), 16000)

    def test_deadband_and_endpoint_snap(self):
        cfg = make_cfg(SLOW_SPEED_MS=16000, FAST_SPEED_MS=1000)
        self.assertFalse(sim.should_update_speed(4000, 4050, cfg=cfg))
        self.assertTrue(sim.should_update_speed(4000, 4100, cfg=cfg))
        # Endpoint snaps even when delta < 100ms
        self.assertTrue(sim.should_update_speed(1060, 1000, cfg=cfg))
        self.assertFalse(sim.should_update_speed(1000, 1000, cfg=cfg))


class TestMainBootAndDemoMode(unittest.TestCase):
    def _run_main_once(self, cfg, present_addrs):
        created_pins = {}
        orig_pin = sim.Pin
        orig_i2c = sim.I2C
        orig_sleep = time.sleep_ms
        sleep_calls = {'count': 0}

        class RecordingPin(FakePin):
            def __init__(self, pin_id, mode=None, value=None):
                super().__init__(pin_id, mode, value)
                created_pins[pin_id] = self

        def i2c_factory(bus, sda=None, scl=None, freq=400000):
            return FakeI2C(bus, sda=sda, scl=scl, freq=freq, present_addrs=present_addrs)

        def fake_sleep_ms(ms):
            sleep_calls['count'] += 1
            # Exit cleanly on the first main-loop 10ms yield
            if ms == 10 and sleep_calls['count'] >= 2:
                raise KeyboardInterrupt

        sim.Pin = RecordingPin
        sim.I2C = i2c_factory
        time.sleep_ms = fake_sleep_ms
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                sim.main(cfg=cfg)
        finally:
            sim.Pin = orig_pin
            sim.I2C = orig_i2c
            time.sleep_ms = orig_sleep
        return created_pins, buf.getvalue()

    def test_normal_boot_blanks_oe_then_enables(self):
        cfg = make_cfg(BOOT_USB_WAIT_MS=0)
        pins, out = self._run_main_once(cfg, present_addrs={0x40})
        self.assertEqual(pins[2].history, [1, 0])
        self.assertIn('Initialized PCA9685 board at 0x40', out)
        self.assertIn('System Running (Fixed Mode', out)

    def test_demo_mode_keeps_oe_high_when_no_boards_found(self):
        cfg = make_cfg(BOOT_USB_WAIT_MS=0)
        pins, out = self._run_main_once(cfg, present_addrs=set())
        self.assertEqual(pins[2].history, [1])
        self.assertIn('entering DEMO mode', out)
        self.assertIn('System Running (DEMO - Fixed Mode', out)


class TestConfigSanity(unittest.TestCase):
    def test_default_config_is_consistent_and_safe(self):
        self.assertEqual(len(config.TRACK_BLOCKS), len(config.SIGNAL_WIRING))
        self.assertTrue(config.OPEN_DRAIN)
        self.assertTrue(config.INVERT)
        for color in ('R', 'Y', 'G'):
            self.assertIn(color, config.COLOR_BRIGHTNESS)
            self.assertGreaterEqual(config.COLOR_BRIGHTNESS[color], 0)
            self.assertLessEqual(config.COLOR_BRIGHTNESS[color], 4095)


if __name__ == '__main__':
    unittest.main()
