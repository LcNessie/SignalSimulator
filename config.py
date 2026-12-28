# --- HARDWARE PINS ---
I2C_BUS = 0            # RP2040 hardware I2C bus (0 for GP0/GP1, 1 for GP2/GP3, etc.)
I2C_SDA_PIN = 0        # Blue wire  -> GP0 (Pico Pin 1)
I2C_SCL_PIN = 1        # Green wire -> GP1 (Pico Pin 2)
OE_PIN = 2             # White wire -> GP2 (Pico Pin 4) for Output Enable (set to None if unused)
SPEED_POT_PIN = 26     # ADC pin for speed potentiometer (e.g., GP26 / ADC0 on Pico Pin 31)

# --- SIMULATION SETTINGS ---
TRAIN_SPEED_MS = 16000      # Fixed speed in ms (16 seconds) when potmeter is disabled
USE_SPEED_POT = False       # True = Regulate speed with potmeter, False = Use TRAIN_SPEED_MS
SLOW_SPEED_MS = 16000       # Slowest potmeter speed: 16 seconds per track block
FAST_SPEED_MS = 1000        # Fastest potmeter speed: 1 second per track block
INVERT_POT = False          # True = Reverse potmeter knob direction (swap slow/fast ends)
BOOT_USB_WAIT_MS = 1500     # Delay after PCA9685 init so Thonny sees boot logs (0 for standalone)

# Track block occupancy presets (length should match SIGNAL_WIRING): 1 = Occupied, 0 = Clear
#TRACK_BLOCKS = (0, 1, 0, 0, 0)                                  # 5 blocks  (1 board)
#TRACK_BLOCKS = (0, 1, 0, 0, 0, 0, 1, 0, 0, 0)                   # 10 blocks (2 boards)
TRACK_BLOCKS = (0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0)     # 15 blocks (3 boards)

# --- LED & DRIVER SETTINGS ---
INVERT = True          # True = Common Positive (Anode), False = Common Negative (Cathode)
OPEN_DRAIN = True      # True = Open-Drain (OUTDRV=0, REQUIRED when V+ is 5V and VCC is 3.3V)
                       # False = Totem-Pole (OUTDRV=1, only use when LEDs are powered from 3.3V)
PWM_FREQ_HZ = 1000     # PCA9685 PWM frequency in Hz (~24-1526 Hz; 1000 Hz prevents dimming flicker)
BRIGHTNESS = 4000      # Default fallback brightness (0-4095)
COLOR_BRIGHTNESS = {   # Per-color PWM brightness (0-4095) to balance LED intensity
    'R': 4000,         # Red
    'Y': 4000,         # Yellow / Amber
    'G': 1200,         # Green (InGaN green LEDs typically appear much brighter)
}

# Define the physical wiring of each signal head.
# This makes it easy to change wiring without changing logic.
# Format: (i2c_address, red_pin, yellow_pin, green_pin[, invert])
# The 5th value (invert) is optional and overrides the global INVERT setting.
SIGNAL_WIRING = [
    (0x40, 0, 1, 2),   # Signal 0
    (0x40, 3, 4, 5),   # Signal 1
    (0x40, 6, 7, 8),   # Signal 2
    (0x40, 9, 10, 11), # Signal 3
    (0x40, 12, 13, 14),# Signal 4
    (0x41, 0, 1, 2),   # Signal 5
    (0x41, 3, 4, 5),   # Signal 6
    (0x41, 6, 7, 8),   # Signal 7
    (0x41, 9, 10, 11), # Signal 8
    (0x41, 12, 13, 14),# Signal 9
    (0x42, 0, 1, 2),   # Signal 10
    (0x42, 3, 4, 5),   # Signal 11
    (0x42, 6, 7, 8),   # Signal 12
    (0x42, 9, 10, 11), # Signal 13
    (0x42, 12, 13, 14),# Signal 14
]
