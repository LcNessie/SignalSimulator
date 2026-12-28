# Railroad Signal Simulator

A MicroPython controller for **Raspberry Pi Pico (RP2040)** that brings realistic, animated **3-aspect railway block signaling** (Red / Yellow / Green) to model railway layouts and dioramas using daisy-chained **PCA9685** 16-channel PWM LED driver boards.

## Why Use This Project?

Wiring physical track occupancy detectors, block isolation cuts, and DCC feedback buses for every signal on a layout can be complex and expensive—especially for display layouts, dioramas, exhibition modules, or scenic background tracks where you still want authentic, living railway signaling.

**Railroad Signal Simulator** simulates one or more virtual trains circulating around a configurable loop of blocks and drives physical 3-aspect signal heads with prototypical European/UK-style aspect cascading (`Green → Yellow → Red`), using inexpensive off-the-shelf hardware and just 2 I2C wires (+ optional `OE` blanking).

## Highlights

- **Prototypical 3-Aspect Cascading:** Each signal protects its own block (`Red`), warns one block behind an occupied block (`Yellow`), and shows `Green` when at least two blocks ahead are clear.
- **Flexible Layout Scaling:** Configure any number of blocks and trains—not limited to multiples of 5—across 1, 2, 3, or up to 62 daisy-chained PCA9685 boards on a single I2C bus.
- **Per-Color PWM Brightness Balancing:** Independently dim overpowered LEDs (such as bright InGaN green LEDs) at `1000 Hz` PWM so Red, Yellow, and Green look visually balanced without flicker or camera banding.
- **Optional Live Speed Control:** Run at a fixed block interval or wire a simple `10 kΩ` potentiometer to smoothly dial train speed between slow (`16 s/block`) and fast (`1 s/block`).
- **Mixed-Voltage Hardware Protection:** Enforces PCA9685 Open-Drain (`OUTDRV = 0`), inverted logic (`INVRT = 1`), and `OE` boot blanking (`MODE2 = 0x12`) so 5V Common Anode LEDs never ghost-glow or back-feed into the Pico's 3.3V rail.
- **Layout-Ready Resilience & Desk DEMO Mode:** Automatically recovers from transient I2C EMI glitches, keeps working boards aligned if a board is unplugged, and drops into a console-only **DEMO mode** when run on a bare Pico with no PWM boards attached.

## Documentation

- **[Full Manual (`MANUAL.md`)](./MANUAL.md)** — Complete step-by-step guide covering hardware assembly, wiring, MicroPython/Thonny installation, `config.py` reference, customization recipes, and troubleshooting.
- **[Quick Wiring Guide (`How to connect the LEDs to the PWM board.md`)](./How%20to%20connect%20the%20LEDs%20to%20the%20PWM%20board.md)** — Condensed benchtop wiring and pin-mapping sheet.

## License

This project is released under the [MIT License](./LICENSE).
