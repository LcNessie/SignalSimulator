# pyrefly: ignore [missing-import]
import ustruct
import time

class PCA9685:
    # Register Constants
    _MODE1 = 0x00
    _MODE2 = 0x01
    _LED0_ON_L = 0x06

    # MODE2 Bits
    _OUTNE_HIGH_Z = 0x02  # When OE=1 (disabled), put outputs in High-Z instead of driving LOW
    _OUTDRV = 0x04        # 0 = Open-Drain, 1 = Totem-Pole (power-up default)
    _INVRT = 0x10         # 1 = Invert output logic state (for direct LED sink from V+)

    def __init__(self, i2c, address=0x40, open_drain=True, invert=True):
        self.i2c = i2c
        self.address = address
        self.open_drain = open_drain
        self.invert = invert
        self.reset()

    def write(self, reg, value):
        self.i2c.writeto_mem(self.address, reg, bytearray([value]))

    def read(self, reg):
        return self.i2c.readfrom_mem(self.address, reg, 1)[0]

    def reset(self):
        # 1. Configure MODE2 FIRST before sleeping so outputs immediately switch
        #    to Open-Drain (OUTDRV=0), inverted logic (INVRT=1), and High-Z when OE=1
        #    (OUTNE=10), turning off all channels right at boot and preventing 5V->3.3V back-feed.
        mode2 = self._OUTNE_HIGH_Z
        if not self.open_drain:
            mode2 |= self._OUTDRV
        if self.invert:
            mode2 |= self._INVRT
        self.write(self._MODE2, mode2)

        # 2. Set RESTART and AI (auto-increment) in MODE1
        self.write(self._MODE1, 0xA0)
        time.sleep_ms(10)

    def set_pwm(self, channel, on, off):
        reg = self._LED0_ON_L + (channel * 4)
        data = ustruct.pack('<HH', on, off)
        self.i2c.writeto_mem(self.address, reg, data)