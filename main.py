# pyrefly: ignore [missing-import]
from machine import ADC, I2C, Pin
import time

# --- LOCAL IMPORTS ---
from lib.pca9685 import PCA9685
import config


# --- RAILROAD SIGNAL CLASS ---
class Signal:
    def __init__(self, controller, red_pin, yellow_pin, green_pin, invert=False):
        self.controller = controller
        self.pins = {'R': red_pin, 'Y': yellow_pin, 'G': green_pin}
        self.invert = invert
        self.state = None
        self._pin_duties = {}  # Cache last duty per color to minimize I2C traffic

    def _get_brightness(self, color_char):
        color_map = getattr(config, 'COLOR_BRIGHTNESS', None)
        if color_map and color_char in color_map:
            return color_map[color_char]
        return config.BRIGHTNESS

    def set_aspect(self, aspect_str):
        aspect = aspect_str.upper()
        if self.state == aspect:
            return
        if self.controller is None:
            # Virtual signal (DEMO mode): track aspect state without hardware I2C writes
            self.state = aspect
            return
        # PCA9685 hardware MODE2 handles board-level INVRT; only invert in software
        # if this individual signal overrides the board's invert setting.
        sw_invert = (self.invert != getattr(self.controller, 'invert', False))
        # Turn off deactivated LEDs first, then turn on newly activated ones
        # without flickering any LED that stays lit across aspects.
        try:
            for phase_on in (False, True):
                for color_char, pin in self.pins.items():
                    is_on = (color_char in aspect)
                    if is_on != phase_on:
                        continue
                    duty = self._get_brightness(color_char) if is_on else 0
                    if self._pin_duties.get(color_char) != duty:
                        self.controller.set_duty(pin, duty, sw_invert=sw_invert)
                        self._pin_duties[color_char] = duty
            self.state = aspect
        except OSError as e:
            print(f"I2C write error on board {hex(self.controller.address)}: {e}")
            self.state = None  # Retry automatically on next update


# --- SETUP HARDWARE ---
# 1. Drive OE HIGH (disabled / blanked) during initialization if OE_PIN is configured,
#    and immediately initialize I2C + PCA9685 MODE2 (OUTDRV=0, INVRT=1, OUTNE=High-Z).
oe_pin_num = getattr(config, 'OE_PIN', None)
oe_pin = Pin(oe_pin_num, Pin.OUT, value=1) if oe_pin_num is not None else None

time.sleep_ms(20)
i2c_bus = getattr(config, 'I2C_BUS', (config.I2C_SDA_PIN // 2) % 2)
i2c = I2C(i2c_bus, sda=Pin(config.I2C_SDA_PIN), scl=Pin(config.I2C_SCL_PIN), freq=400000)
speed_pot = ADC(Pin(config.SPEED_POT_PIN)) if getattr(config, 'USE_SPEED_POT', False) else None

board_addresses = sorted(set(wiring[0] for wiring in config.SIGNAL_WIRING))
boards = {}
init_errors = []
open_drain = getattr(config, 'OPEN_DRAIN', True)
global_invert = getattr(config, 'INVERT', True)
pwm_freq_hz = getattr(config, 'PWM_FREQ_HZ', 1000)

for addr in board_addresses:
    try:
        boards[addr] = PCA9685(
            i2c,
            addr,
            open_drain=open_drain,
            invert=global_invert,
            freq_hz=pwm_freq_hz,
        )
    except Exception as e:
        init_errors.append((addr, e))

# 2. Now that all PCA9685 outputs are safely in Open-Drain High-Z (OFF),
#    optionally wait for USB Serial (Thonny) to reconnect after a board reset.
boot_wait_ms = getattr(config, 'BOOT_USB_WAIT_MS', 1500)
if boot_wait_ms > 0:
    time.sleep_ms(boot_wait_ms)

for addr in board_addresses:
    if addr in boards:
        print(
            f"Initialized PCA9685 board at {hex(addr)} "
            f"(open_drain={open_drain}, invert={global_invert}, freq={pwm_freq_hz}Hz)"
        )
if init_errors:
    for addr, err in init_errors:
        print(f"ERROR initializing PCA9685 at {hex(addr)}: {err}")
    detected = [hex(a) for a in i2c.scan()]
    print(f"I2C bus {i2c_bus} scan detected addresses: {detected}")

demo_mode = not boards
if demo_mode:
    print("No PCA9685 boards initialized, entering DEMO mode (console simulation only; OE kept HIGH).")

# Create Signal objects based on the wiring definition.
# In DEMO mode, create virtual signals (controller=None) so the console simulation still runs.
# In hardware mode, keep None for missing boards so remaining boards stay aligned with their blocks.
signals = []
if demo_mode:
    num_demo = len(config.SIGNAL_WIRING) or len(config.TRACK_BLOCKS)
    signals = [Signal(None, 0, 1, 2) for _ in range(num_demo)]
else:
    for wiring in config.SIGNAL_WIRING:
        i2c_addr, r_pin, y_pin, g_pin = wiring[:4]
        invert = wiring[4] if len(wiring) > 4 else global_invert
        controller = boards.get(i2c_addr)
        signals.append(Signal(controller, r_pin, y_pin, g_pin, invert=invert) if controller else None)

# --- SIMULATION STATE ---
track_blocks = list(config.TRACK_BLOCKS)
if not track_blocks:
    print("FATAL: TRACK_BLOCKS in config.py is empty. Keeping OE disabled (HIGH).")
    raise SystemExit

if len(signals) != len(track_blocks):
    print(
        f"WARNING: {len(signals)} signals configured for {len(track_blocks)} track blocks "
        f"(only the first {min(len(signals), len(track_blocks))} will update)."
    )


# --- LOGIC FUNCTIONS ---
def update_signal_lights():
    """Reads the track state and updates the LEDs for a 3-aspect system."""
    num_blocks = len(track_blocks)
    num_signals = min(num_blocks, len(signals))
    for signal_num in range(num_signals):
        if signals[signal_num] is None:
            continue
        # Signal `i` governs entry into block `i` and looks ahead to blocks `i` and `i+1`.
        block_ahead_1_idx = signal_num
        block_ahead_2_idx = (signal_num + 1) % num_blocks

        is_block_1_occupied = (track_blocks[block_ahead_1_idx] == 1)
        is_block_2_occupied = (track_blocks[block_ahead_2_idx] == 1)

        # Simplified 3-aspect rules (common in UK/Europe)
        if is_block_1_occupied:
            signals[signal_num].set_aspect('R')  # STOP (Danger)
        elif is_block_2_occupied:
            signals[signal_num].set_aspect('Y')  # APPROACH (Caution)
        else:
            signals[signal_num].set_aspect('G')  # CLEAR (Proceed)


def move_trains():
    """Rotates the track blocks to the right by one position."""
    track_blocks.insert(0, track_blocks.pop())


def read_speed_ms():
    """Returns the block interval in ms (averaged from potmeter if enabled, else fixed)."""
    if not speed_pot:
        return max(50, config.TRAIN_SPEED_MS)

    # Average 8 samples to smooth RP2040 ADC noise
    raw = sum(speed_pot.read_u16() for _ in range(8)) // 8

    # Clamp small end-zone margins so physical pot endpoints reach exact slow/fast limits
    adc_min = 500
    adc_max = 65000
    if raw <= adc_min:
        clamped = 0
    elif raw >= adc_max:
        clamped = adc_max - adc_min
    else:
        clamped = raw - adc_min

    adc_span = adc_max - adc_min
    if getattr(config, 'INVERT_POT', False):
        clamped = adc_span - clamped

    slow_ms = max(50, config.SLOW_SPEED_MS)
    fast_ms = max(50, config.FAST_SPEED_MS)
    span = slow_ms - fast_ms
    return slow_ms - (clamped * span // adc_span)


def print_state(speed_ms):
    sig_str = ", ".join((s.state or "-") if s else "--" for s in signals)
    print(f"Track state:  {track_blocks}")
    print(f"Signal state: [{sig_str}] (Speed: {speed_ms / 1000:.1f}s)")


# --- START SIMULATION ---
# Initialize all signal aspects before enabling OE (active LOW; kept HIGH in DEMO mode)
update_signal_lights()
if oe_pin is not None and not demo_mode:
    oe_pin.value(0)  # Pull OE LOW to enable PCA9685 outputs

current_speed_ms = read_speed_ms()
last_move_ms = time.ticks_ms()
last_pot_check_ms = last_move_ms

mode_str = "Potmeter" if speed_pot else "Fixed"
if demo_mode:
    mode_str = f"DEMO - {mode_str}"
print(f"System Running ({mode_str} Mode, Speed: {current_speed_ms}ms/block)...")
print_state(current_speed_ms)

# --- MAIN LOOP ---
try:
    while True:
        now = time.ticks_ms()

        # 1. Sample the potmeter periodically (every 100ms) if enabled
        if speed_pot and time.ticks_diff(now, last_pot_check_ms) >= 100:
            last_pot_check_ms = now
            new_speed_ms = read_speed_ms()
            at_endpoint = new_speed_ms in (max(50, config.SLOW_SPEED_MS), max(50, config.FAST_SPEED_MS))
            # Apply a 100ms deadband to prevent ADC jitter, while snapping cleanly to endpoints
            if abs(new_speed_ms - current_speed_ms) >= 100 or (at_endpoint and new_speed_ms != current_speed_ms):
                current_speed_ms = new_speed_ms

        # 2. Advance trains whenever the current block interval has elapsed
        if time.ticks_diff(now, last_move_ms) >= current_speed_ms:
            last_move_ms = now
            move_trains()
            update_signal_lights()
            print_state(current_speed_ms)

        # 3. Yield briefly so USB serial (Thonny) stays responsive and other tasks can run
        time.sleep_ms(10)
except KeyboardInterrupt:
    print("Simulation stopped.")
