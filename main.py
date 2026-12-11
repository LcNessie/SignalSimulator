# pyrefly: ignore [missing-import]
from machine import ADC, I2C, Pin, Timer
import time
# pyrefly: ignore [missing-import]
from ucollections import deque

# --- LOCAL IMPORTS ---
from lib.pca9685 import PCA9685
import config # Import all configuration settings

# --- GLOBAL FLAGS ---
train_move_needed = False  # The flag that the Timer will toggle

# --- RAILROAD SIGNAL CLASS (Same as before) ---
class Signal:
    def __init__(self, controller, red_pin, yellow_pin, green_pin, invert=False):
        self.controller = controller
        self.pins = {'R': red_pin, 'Y': yellow_pin, 'G': green_pin}
        self.invert = invert
        self.state = None

    def _get_brightness(self, color_char):
        color_map = getattr(config, 'COLOR_BRIGHTNESS', None)
        if color_map and color_char in color_map:
            return color_map[color_char]
        return config.BRIGHTNESS

    def _set_led(self, pin, is_on, brightness=None):
        if brightness is None:
            brightness = config.BRIGHTNESS
        # PCA9685 hardware MODE2 already applies board-level INVRT.
        # Only invert in software if this specific signal overrides the board's invert setting.
        sw_invert = (self.invert != getattr(self.controller, 'invert', False))
        if not sw_invert:
            # Standard PWM (hardware MODE2 handles INVRT=1 / OUTDRV=0 when configured)
            if is_on:
                if brightness >= 4096:
                    self.controller.set_pwm(pin, config._FULLY_OFF, 0)
                elif brightness <= 0:
                    self.controller.set_pwm(pin, 0, config._FULLY_OFF)
                else:
                    self.controller.set_pwm(pin, 0, brightness)
            else:
                self.controller.set_pwm(pin, 0, config._FULLY_OFF)
        else:
            # Per-signal software inversion override
            if is_on:
                if brightness >= 4096:
                    self.controller.set_pwm(pin, 0, config._FULLY_OFF)
                elif brightness <= 0:
                    self.controller.set_pwm(pin, config._FULLY_OFF, 0)
                else:
                    self.controller.set_pwm(pin, 0, 4096 - brightness)
            else:
                self.controller.set_pwm(pin, config._FULLY_OFF, 0)

    def set_aspect(self, aspect_str):
        aspect = aspect_str.upper()
        if self.state == aspect: return
        # Turn off all LEDs for this signal head first
        for pin in self.pins.values():
            self._set_led(pin, False)
        # Then, turn on the ones we want based on the aspect string
        for color_char in aspect:
            if color_char in self.pins:
                self._set_led(self.pins[color_char], True, self._get_brightness(color_char))
        self.state = aspect

# --- SETUP HARDWARE ---
# 1. Drive OE HIGH (disabled / blanked) during initialization if OE_PIN is configured,
#    and immediately initialize I2C + PCA9685 MODE2 (OUTDRV=0, INVRT=1, OUTNE=High-Z).
oe_pin_num = getattr(config, 'OE_PIN', None)
oe_pin = Pin(oe_pin_num, Pin.OUT, value=1) if oe_pin_num is not None else None

time.sleep_ms(20)
i2c = I2C(0, sda=Pin(config.I2C_SDA_PIN), scl=Pin(config.I2C_SCL_PIN), freq=400000)
speed_pot = ADC(Pin(config.SPEED_POT_PIN)) if getattr(config, 'USE_SPEED_POT', False) else None

board_addresses = sorted(list(set(wiring[0] for wiring in config.SIGNAL_WIRING)))
boards = {}
init_errors = []
open_drain = getattr(config, 'OPEN_DRAIN', True)
global_invert = getattr(config, 'INVERT', True)

for addr in board_addresses:
    try:
        try:
            boards[addr] = PCA9685(i2c, addr, open_drain=open_drain, invert=global_invert)
        except TypeError:
            # Fallback if an older lib/pca9685.py is still on the Pico's filesystem
            board = PCA9685(i2c, addr)
            board.open_drain = open_drain
            board.invert = global_invert
            mode2 = 0x02 | (0x00 if open_drain else 0x04) | (0x10 if global_invert else 0x00)
            board.write(0x01, mode2)
            boards[addr] = board
    except Exception as e:
        init_errors.append((addr, e))

# 2. Now that all PCA9685 outputs are safely in Open-Drain High-Z (OFF),
#    wait 1.5s for USB Serial (Thonny) to reconnect after a board reset
#    so startup messages and any errors are visible in the monitor!
time.sleep(1.5)

for addr in board_addresses:
    if addr in boards:
        print(f"Initialized PCA9685 board at {hex(addr)} (open_drain={open_drain}, invert={global_invert})")
for addr, err in init_errors:
    print(f"ERROR initializing PCA9685 at {hex(addr)}: {err}")

# Create Signal objects based on the wiring definition
signals = []
for wiring in config.SIGNAL_WIRING:
    i2c_addr, r_pin, y_pin, g_pin = wiring[:4]
    invert = wiring[4] if len(wiring) > 4 else global_invert
    # Look up the correct board controller from our dictionary
    controller = boards.get(i2c_addr)
    if controller:
        signals.append(Signal(controller, r_pin, y_pin, g_pin, invert=invert))

# --- SIMULATION STATE ---
track_blocks = deque(config.TRACK_BLOCKS, len(config.TRACK_BLOCKS))

# --- LOGIC FUNCTIONS ---
def update_signal_lights():
    """Reads the track state and updates the LEDs for a 3-aspect system."""
    num_blocks = len(track_blocks)
    num_signals = min(num_blocks, len(signals))
    for signal_num in range(num_signals):
        # A signal governs entry into the block with the same number.
        # So, signal `i` protects block `i`.
        # Its aspect depends on the occupancy of blocks ahead: `i`, `i+1`, etc.
        # We use modulo arithmetic for all look-aheads to handle the
        # wrap-around logic of the circular track.
        block_ahead_1_idx = (signal_num + 0) % num_blocks
        block_ahead_2_idx = (signal_num + 1) % num_blocks

        is_block_1_occupied = (track_blocks[block_ahead_1_idx] == 1)
        is_block_2_occupied = (track_blocks[block_ahead_2_idx] == 1)

        # Determine the aspect based on simplified 3-aspect rules (common in UK/Europe)
        if is_block_1_occupied:
            # STOP (Danger): The block immediately ahead is occupied.
            signals[signal_num].set_aspect('R')
        elif is_block_2_occupied:
            # APPROACH (Caution): The second block ahead is occupied. Prepare to stop.
            signals[signal_num].set_aspect('Y')
        else:
            # CLEAR (Proceed): At least two blocks ahead are clear.
            signals[signal_num].set_aspect('G')

def move_trains():
    """Shifts the deque to the right by one position."""
    # ucollections.deque lacks .rotate(), so we do it manually by
    # moving the last element to the front. This is still very efficient.
    last_val = track_blocks.pop()
    track_blocks.appendleft(last_val)

def read_speed_ms():
    """Returns the block interval in ms (from potmeter if enabled, else fixed config)."""
    if not speed_pot:
        return config.TRAIN_SPEED_MS

    raw = speed_pot.read_u16()  # 0 to 65535
    if getattr(config, 'INVERT_POT', False):
        raw = 65535 - raw

    # Map raw=0 -> SLOW_SPEED_MS (16000ms) and raw=65535 -> FAST_SPEED_MS (1000ms)
    span = config.SLOW_SPEED_MS - config.FAST_SPEED_MS
    return config.SLOW_SPEED_MS - (raw * span // 65535)

# --- TIMER CALLBACK ---
def tick(timer):
    """This runs inside the interrupt. Keep it extremely short!"""
    global train_move_needed
    train_move_needed = True

# --- INITIALIZE TIMER ---
# Initialize the lights once before starting, then enable OE (active LOW)
update_signal_lights()
if oe_pin is not None:
    oe_pin.value(0)  # Pull OE LOW to enable PCA9685 outputs now that aspects are set

current_speed_ms = read_speed_ms()
last_move_ms = time.ticks_ms()
last_pot_check_ms = last_move_ms

# Create a periodic timer
tim = Timer()
tim.init(period=current_speed_ms, mode=Timer.PERIODIC, callback=tick)

print(f"System Running (Timer Mode, Speed: {current_speed_ms}ms/block)...")

# --- MAIN LOOP ---
while True:
    now = time.ticks_ms()

    # 1. Check if the timer told us to move the trains
    if train_move_needed:
        last_move_ms = now
        move_trains()
        update_signal_lights()
        # For debugging, print the state in a more readable format
        sig_str = ", ".join(s.state for s in signals)
        print(f"Track state:  {list(track_blocks)}")
        print(f"Signal state: [{sig_str}] (Speed: {current_speed_ms / 1000:.1f}s)")
        train_move_needed = False # Reset the flag

    # 2. Sample the potmeter periodically (every 100ms) if enabled
    if speed_pot and time.ticks_diff(now, last_pot_check_ms) >= 100:
        last_pot_check_ms = now
        new_speed_ms = read_speed_ms()
        # Apply a 150ms deadband so tiny ADC fluctuations don't reset the timer
        if abs(new_speed_ms - current_speed_ms) >= 150:
            current_speed_ms = new_speed_ms
            tim.init(period=current_speed_ms, mode=Timer.PERIODIC, callback=tick)
            # If the new (faster) interval has already elapsed since the last move, move now
            if time.ticks_diff(now, last_move_ms) >= current_speed_ms:
                train_move_needed = True

    # 3. You can do other things here now! 
    # The processor is NOT sleeping.
    # Example: Check_Buttons() 
    # Example: Blink_Status_LED()
    time.sleep_ms(10)  # Yield briefly so USB serial (Thonny) stays responsive
