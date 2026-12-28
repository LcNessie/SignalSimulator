# Wiring Guide: 15-Signal Railroad Simulator (3x PCA9685)

## Hardware Setup

1. **Board 1 (Signals 0–4)**
   - I2C Address: `0x40` (Default, no jumpers bridged).
2. **Board 2 (Signals 5–9)**
   - I2C Address: `0x41` (Bridge the `A0` solder pad on the board).
3. **Board 3 (Signals 10–14)**
   - I2C Address: `0x42` (Bridge the `A1` solder pad on the board).

## Pico to PCA9685 6-Wire Harness

*(Daisy-chained across all boards)*

| Wire Color | PCA9685 Pin | Pico Pin (GPIO)       | Purpose / Notes                                         |
| :--------- | :---------- | :-------------------- | :------------------------------------------------------ |
| **Red**    | `V+`        | Pin 40 (`VBUS` / 5V)  | 5V LED Anode supply (or external 5V with shared GND)    |
| **Yellow** | `VCC`       | Pin 36 (`3V3(OUT)`)   | 3.3V Logic supply for PCA9685 chip                      |
| **Black**  | `GND`       | Pin 38 (`GND`)        | Common Ground                                           |
| **Blue**   | `SDA`       | Pin 1 (`GP0`)         | I2C0 Data                                               |
| **Green**  | `SCL`       | Pin 2 (`GP1`)         | I2C0 Clock                                              |
| **White**  | `OE`        | Pin 4 (`GP2`)         | Active-Low Output Enable (HIGH = Blanked, LOW = Active) |

## Optional Speed Potentiometer

*(When `USE_SPEED_POT = True` in `config.py`)*

1. Connect one outer leg of a 10 kΩ linear potentiometer to **3V3(OUT)** (Pin 36).
2. Connect the opposite outer leg to **GND** (e.g., AGND Pin 33 or Pin 38).
3. Connect the center wiper leg to **GP26 / ADC0** (Pin 31).
   - Set `INVERT_POT = True` in `config.py` if turning clockwise slows the trains down.

## Pin Mapping

The code assigns pins in groups of 3, always in the order **`[Red, Yellow, Green]`** *(Pin 15 is unused on every board)*.

| Board (Address) | Signal | Red | Yellow | Green |
| :-------------- | :----- | :-: | :----: | :---: |
| **Board 1 (`0x40`)** | Signal 0 | 0 | 1 | 2 |
| | Signal 1 | 3 | 4 | 5 |
| | Signal 2 | 6 | 7 | 8 |
| | Signal 3 | 9 | 10 | 11 |
| | Signal 4 | 12 | 13 | 14 |
| **Board 2 (`0x41`)** | Signal 5 | 0 | 1 | 2 |
| | Signal 6 | 3 | 4 | 5 |
| | Signal 7 | 6 | 7 | 8 |
| | Signal 8 | 9 | 10 | 11 |
| | Signal 9 | 12 | 13 | 14 |
| **Board 3 (`0x42`)** | Signal 10 | 0 | 1 | 2 |
| | Signal 11 | 3 | 4 | 5 |
| | Signal 12 | 6 | 7 | 8 |
| | Signal 13 | 9 | 10 | 11 |
| | Signal 14 | 12 | 13 | 14 |

## Electrical Connection

### Option A: Common Positive / Common Anode with 5V `V+` (Default)

*Config: `INVERT = True`, `OPEN_DRAIN = True`*

In this mode, the PCA9685 pins operate as open-drain current sinks (`LOW` = ON, `High-Z` = OFF):

1. Connect the common positive wire (Anodes, `+`) of the signal head to the **V+ (Red center pin)** rail (5V).
2. Connect each individual LED Cathode (`-`, Red/Yellow/Green wire) through a series resistor (e.g., 220 Ω–330 Ω) to its assigned **PWM Pin (Yellow header)**.

### Option B: Common Negative / Common Cathode with 3.3V Only

*Config: `INVERT = False`, `OPEN_DRAIN = False`*

If driving pins HIGH from the 3.3V rail (without external 5V on `V+`):

1. Connect the **PWM Pin (Yellow header)** to a Resistor (e.g., 220 Ω).
2. Connect the Resistor to the LED Anode (`+`, long leg).
3. Connect the Common LED Cathode (`-`, short leg) to **GND (Black header)**.

## Per-Color Brightness Balancing

Green LEDs often appear significantly brighter than red or amber LEDs at the same duty cycle. Tune individual colors (`0`–`4095`) via `COLOR_BRIGHTNESS` in `config.py` (default: `'R': 4000`, `'Y': 4000`, `'G': 1200`).

## Power Requirements & Hardware Safeguards

1. **Logic Power (`VCC`)**: Connect the `VCC` pin on each PWM board to the **3.3V** pin on the Pico (Pin 36).
   - **Note:** Do not use `VBUS` (5V) for `VCC`. The Pico's I2C signals are 3.3V, and a 5V-powered chip may not read them reliably.
2. **LED Anode Power (`V+` / Screw Terminal)** *(Common Anode LEDs at 5V)*:
   - Supply 5V (e.g., from `VBUS` or an external 5V supply sharing a common `GND`) to the `V+` pin / screw terminal.

> [!WARNING]
> **Critical Mixed-Voltage Safeguards (`V+ = 5V`, `VCC = 3.3V`):**
>
> - **Keep `OUTDRV = 0` (`OPEN_DRAIN = True`) strictly enforced at boot:** Before the RP2040 initializes the PCA9685 over I2C, the PCA9685 powers up in its hardware default state (`MODE2 = 0x04`, where `OUTDRV = 1` totem-pole and `INVRT = 0`). While uninitialized, all outputs default to FULL OFF (`LEDn_OFF_H` bit 4 = `1`), which holds the pins low—so the LEDs will briefly turn on at power-up until initialization clears `OUTDRV`, sets `INVRT`, and sets `OUTNE = High-Z` (`MODE2 = 0x12`). Keep boot delays before PCA9685 init minimal (`20ms`), and wire `OE` to `GP2` so outputs stay blanked until aspects are loaded.
> - **Never drive `OUTDRV = 1` (totem-pole) with `V+` at 5V:** In totem-pole mode, the high-side FET actively drives the PWM pin to `VCC` (3.3V) during the off-phase. Because `V+` is at 5V, a 1.7V potential difference remains across the LED and resistor (`5V - 3.3V = 1.7V`), which is enough to keep red or yellow LEDs dimly glowing even at "0% brightness" and push current backward into the Pico's 3.3V rail. Open-drain (`OUTDRV = 0`) disconnects the high-side FET (`High-Z` when off), eliminating both issues completely.
