# pyrefly: ignore [missing-import]
from machine import ADC, I2C, Pin
import time

# --- LOCAL IMPORTS ---
from lib.pca9685 import PCA9685
import config


# --- RAILROAD SIGNAL CLASS ---
class Signal:
    def __init__(self, controller, red_pin, yellow_pin, green_pin, invert=False, cfg=config):
        self.controller = controller
        self.pins = {'R': red_pin, 'Y': yellow_pin, 'G': green_pin}
        self.invert = invert
        self.cfg = cfg
        self.state = None
        self._pin_duties = {}  # Cache last duty per color to minimize I2C traffic

    def _get_brightness(self, color_char):
        color_map = getattr(self.cfg, 'COLOR_BRIGHTNESS', None)
        if color_map and color_char in color_map:
            return color_map[color_char]
        return self.cfg.BRIGHTNESS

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
            self._pin_duties.clear()  # Refresh all pins on retry (e.g., after brownout)


# --- HARDWARE & LOGIC HELPERS ---
def setup_boards(i2c, board_addresses, open_drain=True, global_invert=True, pwm_freq_hz=1000):
    """Initialize all PCA9685 boards; returns (boards_dict, init_errors_list)."""
    boards = {}
    init_errors = []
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
    return boards, init_errors


def build_signals(wiring_list, boards, global_invert=True, demo_mode=False, num_blocks=0, cfg=config):
    """Create Signal objects aligned to wiring_list (virtual in DEMO mode, None for missing boards)."""
    if demo_mode:
        num_demo = len(wiring_list) or num_blocks
        return [Signal(None, 0, 1, 2, cfg=cfg) for _ in range(num_demo)]

    signals = []
    for wiring in wiring_list:
        i2c_addr, r_pin, y_pin, g_pin = wiring[:4]
        invert = wiring[4] if len(wiring) > 4 else global_invert
        controller = boards.get(i2c_addr)
        signals.append(
            Signal(controller, r_pin, y_pin, g_pin, invert=invert, cfg=cfg) if controller else None
        )
    return signals


def update_signal_lights(track_blocks, signals):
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


def move_trains(track_blocks):
    """Rotates the track blocks to the right by one position."""
    track_blocks.insert(0, track_blocks.pop())


def read_speed_ms(speed_pot, cfg=config):
    """Returns the block interval in ms (averaged from potmeter if enabled, else fixed)."""
    if not speed_pot:
        return max(50, cfg.TRAIN_SPEED_MS)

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
    if getattr(cfg, 'INVERT_POT', False):
        clamped = adc_span - clamped

    slow_ms = max(50, cfg.SLOW_SPEED_MS)
    fast_ms = max(50, cfg.FAST_SPEED_MS)
    span = slow_ms - fast_ms
    return slow_ms - (clamped * span // adc_span)


def should_update_speed(current_speed_ms, new_speed_ms, cfg=config):
    """Applies a 100ms deadband while snapping cleanly to exact slow/fast endpoints."""
    slow_ms = max(50, cfg.SLOW_SPEED_MS)
    fast_ms = max(50, cfg.FAST_SPEED_MS)
    at_endpoint = new_speed_ms in (slow_ms, fast_ms)
    return abs(new_speed_ms - current_speed_ms) >= 100 or (
        at_endpoint and new_speed_ms != current_speed_ms
    )


def format_signal_state(signals):
    return ", ".join((s.state or "-") if s else "--" for s in signals)


def print_state(track_blocks, signals, speed_ms):
    print(f"Track state:  {track_blocks}")
    print(f"Signal state: [{format_signal_state(signals)}] (Speed: {speed_ms / 1000:.1f}s)")


# --- MAIN ENTRY POINT ---
def main(cfg=config):
    # 1. Drive OE HIGH (disabled / blanked) during initialization if OE_PIN is configured,
    #    and immediately initialize I2C + PCA9685 MODE2 (OUTDRV=0, INVRT=1, OUTNE=High-Z).
    oe_pin_num = getattr(cfg, 'OE_PIN', None)
    oe_pin = Pin(oe_pin_num, Pin.OUT, value=1) if oe_pin_num is not None else None

    time.sleep_ms(20)
    i2c_bus = getattr(cfg, 'I2C_BUS', (cfg.I2C_SDA_PIN // 2) % 2)
    i2c = I2C(i2c_bus, sda=Pin(cfg.I2C_SDA_PIN), scl=Pin(cfg.I2C_SCL_PIN), freq=400000)
    speed_pot = ADC(Pin(cfg.SPEED_POT_PIN)) if getattr(cfg, 'USE_SPEED_POT', False) else None

    board_addresses = sorted(set(wiring[0] for wiring in cfg.SIGNAL_WIRING))
    open_drain = getattr(cfg, 'OPEN_DRAIN', True)
    global_invert = getattr(cfg, 'INVERT', True)
    pwm_freq_hz = getattr(cfg, 'PWM_FREQ_HZ', 1000)

    boards, init_errors = setup_boards(
        i2c,
        board_addresses,
        open_drain=open_drain,
        global_invert=global_invert,
        pwm_freq_hz=pwm_freq_hz,
    )

    # 2. Now that all PCA9685 outputs are safely in Open-Drain High-Z (OFF),
    #    optionally wait for USB Serial (Thonny) to reconnect after a board reset.
    boot_wait_ms = getattr(cfg, 'BOOT_USB_WAIT_MS', 1500)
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

    track_blocks = list(cfg.TRACK_BLOCKS)
    if not track_blocks:
        print("FATAL: TRACK_BLOCKS in config.py is empty. Keeping OE disabled (HIGH).")
        raise SystemExit

    signals = build_signals(
        cfg.SIGNAL_WIRING,
        boards,
        global_invert=global_invert,
        demo_mode=demo_mode,
        num_blocks=len(track_blocks),
        cfg=cfg,
    )

    if len(signals) != len(track_blocks):
        print(
            f"WARNING: {len(signals)} signals configured for {len(track_blocks)} track blocks "
            f"(only the first {min(len(signals), len(track_blocks))} will update)."
        )

    # 3. Initialize all signal aspects before enabling OE (active LOW; kept HIGH in DEMO mode)
    update_signal_lights(track_blocks, signals)
    if oe_pin is not None and not demo_mode:
        oe_pin.value(0)  # Pull OE LOW to enable PCA9685 outputs

    current_speed_ms = read_speed_ms(speed_pot, cfg=cfg)
    last_move_ms = time.ticks_ms()
    last_pot_check_ms = last_move_ms

    mode_str = "Potmeter" if speed_pot else "Fixed"
    if demo_mode:
        mode_str = f"DEMO - {mode_str}"
    print(f"System Running ({mode_str} Mode, Speed: {current_speed_ms}ms/block)...")
    print_state(track_blocks, signals, current_speed_ms)

    # 4. Main non-blocking simulation loop
    try:
        while True:
            now = time.ticks_ms()

            if speed_pot and time.ticks_diff(now, last_pot_check_ms) >= 100:
                last_pot_check_ms = now
                new_speed_ms = read_speed_ms(speed_pot, cfg=cfg)
                if should_update_speed(current_speed_ms, new_speed_ms, cfg=cfg):
                    current_speed_ms = new_speed_ms

            if time.ticks_diff(now, last_move_ms) >= current_speed_ms:
                last_move_ms = now
                move_trains(track_blocks)
                update_signal_lights(track_blocks, signals)
                print_state(track_blocks, signals, current_speed_ms)

            time.sleep_ms(10)
    except KeyboardInterrupt:
        print("Simulation stopped.")


if __name__ == '__main__':
    main()
