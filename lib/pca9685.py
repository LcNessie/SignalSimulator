import struct
import time


class PCA9685:
    # Register addresses
    _MODE1 = 0x00
    _MODE2 = 0x01
    _LED0_ON_L = 0x06
    _ALL_LED_ON_L = 0xFA
    _PRE_SCALE = 0xFE

    # MODE1 bits
    _RESTART = 0x80
    _AI = 0x20            # Auto-Increment register pointer on multi-byte writes
    _SLEEP = 0x10         # Low-power mode (oscillator off; required to write PRE_SCALE)

    # MODE2 bits
    _OUTNE_HIGH_Z = 0x02  # When OE=1 (disabled), put outputs in High-Z instead of driving LOW
    _OUTDRV = 0x04        # 0 = Open-Drain, 1 = Totem-Pole (power-up default)
    _INVRT = 0x10         # 1 = Invert output logic state (for direct LED sink from V+)

    # Special bit in LEDn_ON_H / LEDn_OFF_H to force a channel 100% ON or 100% OFF
    _FULL_BIT = 0x1000

    def __init__(self, i2c, address=0x40, open_drain=True, invert=True, freq_hz=1000):
        self.i2c = i2c
        self.address = address
        self.open_drain = open_drain
        self.invert = invert
        self.freq_hz = freq_hz
        self.reset()

    def write(self, reg, value):
        self.i2c.writeto_mem(self.address, reg, bytearray([value]))

    def read(self, reg):
        return self.i2c.readfrom_mem(self.address, reg, 1)[0]

    def reset(self):
        # 1. Configure MODE2 FIRST so outputs immediately switch to Open-Drain (OUTDRV=0),
        #    inverted logic (INVRT=1), and High-Z when OE=1 (OUTNE=10), preventing
        #    5V -> 3.3V back-feed on mixed-voltage setups.
        mode2 = self._OUTNE_HIGH_Z
        if not self.open_drain:
            mode2 |= self._OUTDRV
        if self.invert:
            mode2 |= self._INVRT
        self.write(self._MODE2, mode2)

        # 2. Enter SLEEP with Auto-Increment (AI) enabled so we can clear all
        #    channels (including stale state across soft reboots) and write PRE_SCALE.
        self.write(self._MODE1, self._AI | self._SLEEP)
        self.all_off()

        # 3. Set PWM frequency prescaler (datasheet range: 3..255 -> ~24..1526 Hz)
        freq = max(24, self.freq_hz)
        prescale = int(25_000_000 / (4096 * freq) + 0.5) - 1
        prescale = max(3, min(255, prescale))
        self.write(self._PRE_SCALE, prescale)

        # 4. Wake oscillator, wait >= 500us to stabilize, then issue RESTART
        self.write(self._MODE1, self._AI)
        time.sleep_ms(1)
        self.write(self._MODE1, self._RESTART | self._AI)

    def all_off(self):
        """Force all 16 channels to hardware FULL OFF."""
        data = struct.pack('<HH', 0, self._FULL_BIT)
        self.i2c.writeto_mem(self.address, self._ALL_LED_ON_L, data)

    def set_pwm(self, channel, on, off):
        reg = self._LED0_ON_L + (channel * 4)
        data = struct.pack('<HH', on, off)
        self.i2c.writeto_mem(self.address, reg, data)

    def set_duty(self, channel, duty, sw_invert=False):
        """Set a channel's brightness from 0 (OFF) to 4095 (100% ON)."""
        if not sw_invert:
            if duty <= 0:
                self.set_pwm(channel, 0, self._FULL_BIT)
            elif duty >= 4095:
                self.set_pwm(channel, self._FULL_BIT, 0)
            else:
                self.set_pwm(channel, 0, duty)
        else:
            if duty <= 0:
                self.set_pwm(channel, self._FULL_BIT, 0)
            elif duty >= 4095:
                self.set_pwm(channel, 0, self._FULL_BIT)
            else:
                self.set_pwm(channel, 0, 4096 - duty)