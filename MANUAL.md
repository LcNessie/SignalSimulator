# Railroad Signal Simulator — Full Manual

An automated 3-aspect railway block signal simulator running MicroPython on a **Raspberry Pi Pico (RP2040)** with daisy-chained **PCA9685** 16-channel PWM LED driver boards.

Virtual trains circulate around a configurable loop of track blocks while the controller drives physical 3-aspect (Red / Yellow / Green) model railway signal heads with per-color PWM brightness balancing, optional analog speed control, and mixed-voltage (5V LED / 3.3V logic) hardware protection.

---

## Table of Contents

1. [Project Files](#1-project-files)
2. [Hardware Requirements](#2-hardware-requirements)
3. [How the Signaling Logic Works](#3-how-the-signaling-logic-works)
4. [Hardware Assembly & Wiring](#4-hardware-assembly--wiring)
5. [Software Setup (MicroPython & Thonny)](#5-software-setup-micropython--thonny)
6. [Configuration Reference (`config.py`)](#6-configuration-reference-configpy)
7. [Common Customization Recipes](#7-common-customization-recipes)
8. [Under the Hood (Boot Sequence & Resilience)](#8-under-the-hood-boot-sequence--resilience)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. Project Files

| File | Runs on Pico? | Purpose |
| :--- | :---: | :--- |
| `main.py` | Yes (`/main.py`) | Main entry point: hardware initialization, `Signal` class, 3-aspect block logic, potentiometer sampling, and non-blocking simulation loop. |
| `config.py` | Yes (`/config.py`) | All user-adjustable settings: pins, speed, track blocks, brightness balance, and signal head wiring. |
| `lib/pca9685.py` | Yes (`/lib/pca9685.py`) | Minimal, datasheet-compliant PCA9685 I2C driver with Open-Drain/High-Z `MODE2` support, soft-reboot `all_off()`, configurable PWM frequency, and `set_duty()`. |
| `README.md` | No | Project overview, motivation, and feature highlights. |
| `MANUAL.md` | No | This complete documentation manual. |
| `How to connect the LEDs to the PWM board.md` | No | Condensed benchtop wiring quick-reference sheet. |
| `tests/test_simulator.py` | No | Desktop Python unit test suite (`python -m unittest discover -s tests -v`). |
| `LICENSE` | No | MIT License text. |

---

## 2. Hardware Requirements

- **Controller:** Raspberry Pi Pico (RP2040) running MicroPython.
- **PWM Driver Boards:** 1 to 3 (or more) PCA9685 16-channel 12-bit I2C PWM boards.
  - Each board drives up to **5 three-aspect signals** (15 channels; channel 15 is left unused).
  - Default configuration supports **3 boards = 15 signals** (`0x40`, `0x41`, `0x42`).
  - A single I2C bus supports up to **62 PCA9685 boards** (`0x40`–`0x7E`, excluding the `0x70` All-Call address).
- **Signal Heads:** 3-aspect LED signals (Red, Yellow/Amber, Green) with current-limiting series resistors (typically `220 Ω`–`330 Ω` per LED, depending on LED specs and supply voltage).
  - Supports **Common Anode (+)** signals powered from **5V** (default) or **Common Cathode (-)** signals powered from **3.3V**.
- **Power Supply:**
  - `3.3V` from the Pico (`Pin 36`) for PCA9685 logic (`VCC`).
  - `5V` from Pico `VBUS` (`Pin 40`) or a separate regulated 5V supply (with shared `GND`) for Common Anode LEDs (`V+`).
- **Optional Speed Control:** One `10 kΩ` linear potentiometer (wired to `3V3`, `GND`, and `GP26 / ADC0`).

---

## 3. How the Signaling Logic Works

The layout is modeled as a circular loop of blocks defined in `config.TRACK_BLOCKS`, where `1` marks a block occupied by a train and `0` marks a clear block.

Each signal `i` stands at the entrance to block `i` and evaluates the two blocks immediately ahead of it (wrapping around from the last block back to block `0`):

| Block `i` (Immediate) | Block `i + 1` (Next) | Signal `i` Aspect | Meaning |
| :---: | :---: | :---: | :--- |
| Occupied (`1`) | Any | **Red (`R`)** | **Danger / Stop** — block immediately ahead is occupied |
| Clear (`0`) | Occupied (`1`) | **Yellow (`Y`)** | **Caution / Approach** — next signal ahead is at Red |
| Clear (`0`) | Clear (`0`) | **Green (`G`)** | **Clear / Proceed** — at least two blocks ahead are clear |

Every `TRAIN_SPEED_MS` milliseconds (or at the speed set by the potentiometer), all trains advance one block to the right. For example, on a 5-block loop with 1 train:

```text
Step 1: Track [0, 1, 0, 0, 0]  ->  Signals [Y, R, G, G, G]
Step 2: Track [0, 0, 1, 0, 0]  ->  Signals [G, Y, R, G, G]
Step 3: Track [0, 0, 0, 1, 0]  ->  Signals [G, G, Y, R, G]
Step 4: Track [0, 0, 0, 0, 1]  ->  Signals [G, G, G, Y, R]
Step 5: Track [1, 0, 0, 0, 0]  ->  Signals [R, G, G, G, Y]
```

With the default 15-block layout containing three trains (`(0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0)`), three `[G, G, G, Y, R]` waves chase smoothly around the layout.

---

## 4. Hardware Assembly & Wiring

*(For a compact benchtop sheet, see [How to connect the LEDs to the PWM board.md](./How%20to%20connect%20the%20LEDs%20to%20the%20PWM%20board.md).)*

### 4.1 PCA9685 I2C Address Jumpers

Bridge the address solder pads on each PCA9685 board so every board on the bus has a unique address:

| Board | Signals | I2C Address | Solder Pads to Bridge |
| :--- | :--- | :---: | :--- |
| Board 1 | Signals 0–4 | `0x40` | *(None — factory default)* |
| Board 2 | Signals 5–9 | `0x41` | `A0` |
| Board 3 | Signals 10–14 | `0x42` | `A1` |
| Board 4 *(optional)* | Signals 15–19 | `0x43` | `A0` + `A1` |

> **Scaling note:** Generic PCA9685 breakout boards each include 10 kΩ pull-up resistors on `SDA` and `SCL`. If you ever daisy-chain more than ~8–10 boards on one I2C bus, the combined parallel pull-up resistance drops below 1 kΩ and you should remove the pull-up resistors on the extra boards.

### 4.2 Pico-to-PCA9685 6-Wire Harness

Daisy-chain all 6 pins from the Pico to Board 1's input header, then from Board 1's output header to Board 2, and so on:

| Wire Color | PCA9685 Pin | Pico Pin (GPIO) | Function |
| :--- | :--- | :--- | :--- |
| **Red** | `V+` | Pin 40 (`VBUS` / 5V) | 5V LED anode rail *(or external 5V with common GND)* |
| **Yellow** | `VCC` | Pin 36 (`3V3(OUT)`) | 3.3V logic power for the PCA9685 IC |
| **Black** | `GND` | Pin 38 (`GND`) | Common Ground |
| **Blue** | `SDA` | Pin 1 (`GP0`) | I2C0 Data |
| **Green** | `SCL` | Pin 2 (`GP1`) | I2C0 Clock |
| **White** | `OE` | Pin 4 (`GP2`) | Active-Low Output Enable (`HIGH` = blanked, `LOW` = active) |

> **Note on `OE`:** Do **not** accidentally wire `OE` to Pico Pin 3 (`GND`), which sits directly next to Pin 4 (`GP2`). Tying `OE` to `GND` won't damage anything, but it disables hardware boot blanking.

### 4.3 Connecting the Signal LEDs

#### Option A — Common Positive / Common Anode with 5V `V+` *(Default)*

Config settings: `INVERT = True`, `OPEN_DRAIN = True`

The PCA9685 pins act as open-drain current sinks (`LOW` = ON, `High-Z` = OFF):

1. Connect the signal head's common positive (`+` / Anode) wire to **`V+`** (red center header pin, 5V).
2. Connect each color cathode (`-`, Red / Yellow / Green) through a series resistor (`220 Ω`–`330 Ω`) to its assigned **PWM pin** (yellow header pin).

#### Option B — Common Negative / Common Cathode with 3.3V Only

Config settings: `INVERT = False`, `OPEN_DRAIN = False`

The PCA9685 pins drive HIGH from `VCC` (3.3V); leave `V+` disconnected:

1. Connect each **PWM pin** (yellow header pin) through a series resistor (`220 Ω`) to the LED Anode (`+`).
2. Connect the signal head's common negative (`-` / Cathode) wire to **`GND`** (black header pin).

### 4.4 Pin Mapping per Board

Every signal uses 3 consecutive channels in **`[Red, Yellow, Green]`** order. Channel `15` is unused on each board.

| Signal Slot on Board | Red | Yellow | Green |
| :--- | :-: | :-: | :-: |
| 1st Signal (0, 5, 10) | Pin 0 | Pin 1 | Pin 2 |
| 2nd Signal (1, 6, 11) | Pin 3 | Pin 4 | Pin 5 |
| 3rd Signal (2, 7, 12) | Pin 6 | Pin 7 | Pin 8 |
| 4th Signal (3, 8, 13) | Pin 9 | Pin 10 | Pin 11 |
| 5th Signal (4, 9, 14) | Pin 12 | Pin 13 | Pin 14 |

### 4.5 Optional Speed Potentiometer

When `USE_SPEED_POT = True`:

1. Connect one outer leg of a `10 kΩ` linear potentiometer to **3V3(OUT)** (Pico Pin 36).
2. Connect the opposite outer leg to **GND** (Pico Pin 33 `AGND` or Pin 38 `GND`).
3. Connect the center wiper leg to **GP26 / ADC0** (Pico Pin 31).

### 4.6 Critical Mixed-Voltage Safeguards (`V+ = 5V`, `VCC = 3.3V`)

> [!WARNING]
> **Read before changing `OPEN_DRAIN` or `VCC`:**
>
> - **Never power `VCC` with 5V:** The Pico's I2C pins are 3.3V logic only; always connect `VCC` to Pico **3.3V (Pin 36)**.
> - **Never use `OPEN_DRAIN = False` (totem-pole, `OUTDRV = 1`) when `V+` is 5V:** In totem-pole mode, the high-side FET drives OFF pins to `VCC` (3.3V). Because `V+` is at 5V, `5V - 3.3V = 1.7V` remains across every "off" LED and resistor—enough to leave red/amber LEDs dimly glowing at 0% brightness and back-feed current into the Pico's 3.3V rail. Open-drain (`OPEN_DRAIN = True`, `OUTDRV = 0`) disconnects the high-side FET (`High-Z` when off), preventing both ghost glow and back-feed.
> - **Why `OE` + `MODE2 = 0x12` matters at boot:** Before I2C initializes, the PCA9685 powers on in `MODE2 = 0x04` (`OUTDRV = 1`, `INVRT = 0`) with outputs held LOW, which can briefly flash Common Anode LEDs. Keeping the white `OE` wire connected to `GP2` allows `main.py` to blank outputs immediately, configure `MODE2 = 0x12` (`OUTDRV = 0`, `INVRT = 1`, `OUTNE = High-Z`), load initial aspects, and only then release `OE` (`LOW`).

---

## 5. Software Setup (MicroPython & Thonny)

### 5.1 Flashing MicroPython on a New Pico

A factory-fresh Pico has empty flash memory and automatically mounts as a USB drive named **`RPI-RP2`** (`BOOTSEL` mode):

1. Plug the Pico into your PC via USB.
2. Open **Thonny**, click the interpreter selector in the **bottom-right corner** (or **Tools → Options → Interpreter**).
3. Click **Install or update MicroPython (UF2)**.
4. Select your exact board variant (e.g., **Raspberry Pi Pico** for RP2040 — do not flash a Pico 2 / RP2350 image onto an RP2040) and click **Install**.
5. Once finished, the `RPI-RP2` drive disappears and the MicroPython REPL connects automatically.

### 5.2 Uploading Project Files

In Thonny, enable **View → Files** so you can see both your PC folder and the **Raspberry Pi Pico** filesystem:

1. On the Pico, create a folder named `lib` (if it doesn't already exist).
2. Upload **`lib/pca9685.py`** into `/lib/pca9685.py` on the Pico.
3. Upload **`config.py`** into `/config.py` on the Pico.
4. Upload **`main.py`** into `/main.py` on the Pico.

```text
Raspberry Pi Pico/
├── main.py
├── config.py
└── lib/
    └── pca9685.py
```

### 5.3 Starting and Verifying

After uploading changes to `config.py` or `lib/pca9685.py`, click **Stop/Restart** (red button) or press **`Ctrl+D`** in Thonny so MicroPython clears cached modules and boots `main.py` cleanly.

Expected serial monitor output for a 3-board setup:

```text
MPY: soft reboot
Initialized PCA9685 board at 0x40 (open_drain=True, invert=True, freq=1000Hz)
Initialized PCA9685 board at 0x41 (open_drain=True, invert=True, freq=1000Hz)
Initialized PCA9685 board at 0x42 (open_drain=True, invert=True, freq=1000Hz)
System Running (Fixed Mode, Speed: 16000ms/block)...
Track state:  [0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0]
Signal state: [Y, R, G, G, G, Y, R, G, G, G, Y, R, G, G, G] (Speed: 16.0s)
```

### 5.4 Standalone Layout Operation (No PC Attached)

Because the startup script is named `main.py`, the Pico automatically boots and runs the simulation whenever USB or 5V power is applied. For instant boot without waiting for USB serial enumeration, set `BOOT_USB_WAIT_MS = 0` in `config.py`.

---

## 6. Configuration Reference (`config.py`)

### Hardware Pins

| Setting | Default | Description |
| :--- | :--- | :--- |
| `I2C_BUS` | `0` | RP2040 hardware I2C peripheral (`0` for `GP0/GP1`, `GP4/GP5`, etc.; `1` for `GP2/GP3`, `GP6/GP7`, etc.). |
| `I2C_SDA_PIN` | `0` | GPIO number for I2C Data (`GP0`, Pico Pin 1). |
| `I2C_SCL_PIN` | `1` | GPIO number for I2C Clock (`GP1`, Pico Pin 2). |
| `OE_PIN` | `2` | GPIO number for active-low Output Enable (`GP2`, Pico Pin 4). Set to `None` if `OE` is not wired to the Pico. |
| `SPEED_POT_PIN` | `26` | ADC GPIO pin for optional speed potentiometer (`GP26` / `ADC0`, Pico Pin 31). |

### Simulation Settings

| Setting | Default | Description |
| :--- | :--- | :--- |
| `TRAIN_SPEED_MS` | `16000` | Fixed time per track block in milliseconds (`16 s`) when `USE_SPEED_POT = False`. Minimum enforced floor is `50 ms`. |
| `USE_SPEED_POT` | `False` | `True` = read speed continuously from the potentiometer; `False` = use fixed `TRAIN_SPEED_MS`. |
| `SLOW_SPEED_MS` | `16000` | Interval in ms at the slowest end of the potentiometer (`16.0 s`). |
| `FAST_SPEED_MS` | `1000` | Interval in ms at the fastest end of the potentiometer (`1.0 s`). |
| `INVERT_POT` | `False` | Set to `True` to reverse knob direction without swapping the outer `3V3`/`GND` wires. |
| `BOOT_USB_WAIT_MS` | `1500` | Milliseconds to pause *after* safe PCA9685 initialization so Thonny reconnects before boot logs print. Set to `0` for standalone power-on. |
| `TRACK_BLOCKS` | 15-element tuple | Initial block occupancy (`1` = train present, `0` = empty). Length should match `SIGNAL_WIRING`. |

### LED & Driver Settings

| Setting | Default | Description |
| :--- | :--- | :--- |
| `INVERT` | `True` | `True` = Common Positive / Anode (sink current); `False` = Common Negative / Cathode (source current). |
| `OPEN_DRAIN` | `True` | `True` = `OUTDRV=0` Open-Drain (**required** when `V+ = 5V` and `VCC = 3.3V`); `False` = `OUTDRV=1` Totem-Pole (3.3V-only setups). |
| `PWM_FREQ_HZ` | `1000` | PCA9685 PWM frequency in Hz (hardware range `~24`–`1526 Hz`). `1000 Hz` eliminates dimming shimmer and camera banding. |
| `BRIGHTNESS` | `4000` | Default fallback PWM brightness (`0` = OFF, `4095` = 100% solid ON) if a color is missing from `COLOR_BRIGHTNESS`. |
| `COLOR_BRIGHTNESS` | `{'R': 4000, 'Y': 4000, 'G': 1200}` | Per-color PWM brightness (`0`–`4095`) to equalize perceived LED intensity across Red, Yellow, and Green. |
| `SIGNAL_WIRING` | 15 tuples | List of `(i2c_addr, red_pin, yellow_pin, green_pin)` tuples. An optional 5th boolean `(addr, r, y, g, invert)` overrides global `INVERT` for that single signal head. |

---

## 7. Common Customization Recipes

### 7.1 Changing the Number of Boards / Signals

You do **not** configure a separate board count—`main.py` automatically discovers every unique I2C address listed in `SIGNAL_WIRING`. You are also **not limited to multiples of 5**: any number of blocks (e.g., 3, 7, 12, etc.) works cleanly, and any unused channels on a partially populated board are automatically kept OFF (`High-Z`) by `PCA9685.reset()`.

1. Add or comment out entries in `SIGNAL_WIRING` in `config.py`.
2. Uncomment or edit `TRACK_BLOCKS` so it has the **same length** as `SIGNAL_WIRING`:
   - 1 board (5 signals): `TRACK_BLOCKS = (0, 1, 0, 0, 0)`
   - 2 boards, partially filled (7 signals): `TRACK_BLOCKS = (0, 1, 0, 0, 0, 0, 0)` with 5 entries on `0x40` and 2 entries on `0x41` (Pins `6`–`15` on `0x41` remain OFF)
   - 2 boards (10 signals): `TRACK_BLOCKS = (0, 1, 0, 0, 0, 0, 1, 0, 0, 0)`
   - 3 boards (15 signals): `TRACK_BLOCKS = (0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0)`

### 7.2 Changing the Number of Virtual Trains

Add or remove `1`s in `TRACK_BLOCKS`. Leave at least two `0`s between consecutive `1`s if you want Green aspects to appear between trains.

### 7.3 Balancing LED Brightness by Color

Modern pure-green (InGaN) LEDs are significantly more efficient than red/amber LEDs and sit near the human eye's peak brightness sensitivity (~555 nm). Because perceived brightness is roughly logarithmic, green often looks best around `400`–`1200` while red and yellow sit at `3500`–`4095`. Adjust `COLOR_BRIGHTNESS` in `config.py`:

```python
COLOR_BRIGHTNESS = {
    'R': 4000,
    'Y': 4000,
    'G': 1200,  # Try 600-1200 to match Red/Yellow visually
}
```

### 7.4 Enabling the Speed Potentiometer

Set `USE_SPEED_POT = True` in `config.py`. `main.py` automatically:
- Samples the ADC every `100 ms`, averaging **8 readings** to filter RP2040 ADC noise.
- Clamps small end-zone margins (`500`–`65000`) so the physical ends of the knob reliably reach exact `SLOW_SPEED_MS` (`16.0 s`) and `FAST_SPEED_MS` (`1.0 s`).
- Uses a `100 ms` deadband (with exact endpoint snapping) and adjusts the elapsed-time threshold smoothly without resetting the current block countdown.

---

## 8. Under the Hood (Boot Sequence & Resilience)

### Safe Boot Sequence
1. `OE` (`GP2`) is driven `HIGH` immediately to blank all outputs.
2. After a `20 ms` power-rail settling delay, I2C initializes at `400 kHz`.
3. For each board in `SIGNAL_WIRING`, `PCA9685.reset()`:
   - Writes `MODE2 = 0x12` (`OUTDRV = 0`, `INVRT = 1`, `OUTNE = High-Z`) **first** to guarantee no 5V → 3.3V back-feed.
   - Enters `SLEEP` with Auto-Increment (`AI = 1`) and executes `all_off()` (`0xFA`) to clear any stale PWM state left over from a previous run or soft reboot.
   - Programs `PRE_SCALE` for `PWM_FREQ_HZ` (`1000 Hz` → prescale `5`, actual `~1017 Hz`).
   - Wakes the oscillator, waits `1 ms` (≥ 500 µs datasheet requirement), and issues `RESTART`.
4. Optionally waits `BOOT_USB_WAIT_MS` for Thonny serial reconnection and prints board status (running `i2c.scan()` automatically if any board failed).
5. Computes and writes all initial signal aspects, then pulls `OE` `LOW` so every signal illuminates cleanly at once.

### Layout Reliability Features
- **Non-blocking `ticks_ms()` loop:** Uses `time.ticks_ms()` / `time.ticks_diff()` with a `10 ms` yield instead of `machine.Timer` interrupts—no timer leaks on `Ctrl+C`, no interrupt race conditions, and instant response to potentiometer changes.
- **I2C EMI Recovery:** Transient `OSError` glitches (e.g., from nearby turnout solenoids or DC motors) are caught per signal, logged, and automatically retried on the next update rather than crashing the Pico.
- **Missing Board Isolation & DEMO Mode:** If one board fails at boot, its slots are held as `None` placeholders (printed as `--`) so remaining boards stay locked to their true track blocks. If **no** boards initialize (e.g., testing on a bare Pico at your desk), `OE` stays safely `HIGH` and the simulator automatically enters **DEMO mode**, running the full block and potentiometer simulation in the serial console with virtual signals.
- **Minimal I2C Traffic:** Each `Signal` caches the last duty written per color and only sends I2C updates for pins that actually change, turning off deactivated LEDs before turning on newly active ones.

---

## 9. Troubleshooting

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| Pico appears as `RPI-RP2` drive on power-up | Fresh Pico with no MicroPython firmware, wrong `.uf2` variant (Pico 1 vs Pico 2), or stuck `BOOTSEL` button. | Flash the matching MicroPython `.uf2` via Thonny ([Section 5.1](#51-flashing-micropython-on-a-new-pico)). |
| Thonny monitor shows nothing after upload | MicroPython still running old code in RAM or waiting for reset. | Click **Stop/Restart** (red button) or press `Ctrl+D` in Thonny. |
| `ERROR initializing PCA9685 at 0x4X` | Loose `SDA`/`SCL`/`VCC`/`GND` wire or mismatched address solder pad. | Check the automatic `I2C bus 0 scan detected addresses: [...]` line printed right below the error to see which addresses responded. |
| `AttributeError: 'PCA9685' object has no attribute 'set_duty'` | Outdated `lib/pca9685.py` still on the Pico. | Upload the latest `lib/pca9685.py` into `/lib/` on the Pico and soft-reboot. |
| Red/Yellow LEDs stay dimly lit when OFF | `OPEN_DRAIN = False` used with `V+ = 5V` and `VCC = 3.3V` (`1.7V` leak). | Set `OPEN_DRAIN = True` in `config.py`. |
| All LEDs are inverted (2 lit instead of 1) | `INVERT` doesn't match Common Anode vs Common Cathode wiring. | Toggle `INVERT` in `config.py` (`True` for Common Anode, `False` for Common Cathode). |
| Green LEDs overpower Red and Yellow | Higher luminous efficiency of green LEDs. | Lower `'G'` in `COLOR_BRIGHTNESS` in `config.py` (try `400`–`1200`). |
| `WARNING: X signals configured for Y track blocks` | Length of `SIGNAL_WIRING` doesn't match `TRACK_BLOCKS`. | Match both lengths in `config.py` ([Section 7.1](#71-changing-the-number-of-boards--signals)). |
| Potentiometer slows down when turned clockwise | Outer `3V3` and `GND` wires are opposite your preference. | Set `INVERT_POT = True` in `config.py`. |
| `No PCA9685 boards initialized, entering DEMO mode` | No boards detected on the I2C bus (normal if testing on a bare Pico; `OE` is intentionally kept `HIGH`). | If hardware *is* connected, verify `VCC = 3.3V`, common `GND`, `SDA = GP0`, `SCL = GP1`, and check the `i2c.scan()` output printed above it. |
