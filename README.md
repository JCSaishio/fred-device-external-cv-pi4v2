# $${\color{red}MIT}$$ $${\color{red}FrED}$$ — External CV variant (Raspberry Pi 4)

Raspberry Pi code for the Fiber Extrusion Device, modified so that the fiber
**diameter is measured on an external computer** instead of by a camera on the
Pi. This folder is a **stand-alone replacement** for the original `fred-device`
code: copy it onto the Raspberry Pi 4, run the installer, and the machine works
with no camera attached to the Pi.

This version is packaged to **install cleanly into a Python virtual environment
(`fred-venv`) on a Raspberry Pi 4**. The main program is **`main.py`**.

---

## Quick start (Raspberry Pi 4)

```bash
# 1. Copy this whole folder onto the Pi, then open a terminal inside it:
cd "fred-device-external-cv-pi4"

# 2. Install everything (apt system packages + fred-venv + pip packages):
bash setup_install.sh

# 3. Run the program (this activates fred-venv and runs main.py):
bash start_fred.sh
```

That's it. The installer creates the `fred-venv` virtual environment **inside
this folder**, installs every required library, and verifies that they all
import before finishing.

### Running it manually with the venv

If you prefer to do it by hand (the program always runs from inside the venv):

```bash
source fred-venv/bin/activate     # activate the virtual environment
python main.py                    # run the main program
deactivate                        # (optional) leave the venv when done
```

> The activation command is exactly **`source fred-venv/bin/activate`**, run
> from inside this folder. Once activated your prompt shows `(fred-venv)`.

---

## Required libraries

Everything the program imports, and how it gets installed on the Pi 4.

### Installed from `apt` (system packages, shared into the venv)

These are built for the Pi by `apt` and made visible to `fred-venv` because the
venv is created with `--system-site-packages`. They are **not** pip-installed,
because building PyQt5 from pip on the Pi is slow and frequently ships **without
the QtSvg module** (the `cannot import 'QtSvg' from 'PyQt5'` error).

| apt package | Provides | Why |
|---|---|---|
| `python3-pyqt5` | PyQt5 GUI toolkit | the whole user interface |
| `python3-pyqt5.qtsvg` | PyQt5 **QtSvg** module | required by matplotlib's Qt5 backend |
| `python3-rpi.gpio` | `RPi.GPIO` | GPIO pin control (fan, extruder, spooler) |
| `libatlas-base-dev` | BLAS runtime | numpy / matplotlib link against it |
| `fonts-dejavu` | fonts | so matplotlib renders text labels |
| `python3-venv`, `python3-pip`, `python3-dev` | venv + pip + headers | to build the environment |

### Installed by `pip` into `fred-venv` (see `requirements.txt`)

| pip package | Import name | Used for |
|---|---|---|
| `pyserial` | `serial`, `serial.tools.list_ports` | serial link to the external CV computer |
| `PyYAML` | `yaml` | reads `calibration.yaml` |
| `numpy` | `numpy` | spooler math |
| `matplotlib` | `matplotlib` | live plots embedded in the Qt UI |
| `adafruit-blinka` | `board`, `busio`, `digitalio` | CircuitPython hardware layer (SPI/pins) |
| `adafruit-circuitpython-mcp3xxx` | `adafruit_mcp3xxx` | MCP3008 ADC for thermistor reads |
| `spidev` | `spidev` | SPI for the spooler encoder/DAC |

### Python standard library (no install needed)

`threading`, `time`, `math`, `sys`, `glob`, `json`, `typing`, `csv`,
`collections` — all bundled with Python 3.

---

## What changed vs. the original `fred-device`

- **No camera dependency.** The original code opened `cv2.VideoCapture(0)` at
  start-up and the interface would not run without a camera. That dependency is
  gone — every other subsystem (heater, stepper/extruder, DC spooling motor,
  fans) runs with no camera and no diameter stream connected.
- **Diameter comes over USB.** A separate program on your computer
  (*FrED Fiber Measure with Streaming*) measures the fiber from a camera
  connected to the computer and streams the diameter to the Pi over a
  USB-A ↔ USB-A link. The interface treats those values exactly like the old
  camera readings (same plot, same `Database` buffers, same CSV export).
- **No camera UI.** The raw/processed image panes and all the image-processing
  controls (erode / dilate / Gaussian / binary, Canny and Hough sliders, camera
  calibration) were removed — those now live on the computer.
- **"Start Diameter/Camera Loop" button kept.** Press it to begin graphing the
  streamed diameter on the Pi (it toggles `diameter_loop_enabled`).
- **Redesigned layout.** The space the camera feed used to occupy now holds
  larger **Diameter**, **DC Motor** and **Temperature** graphs on the left, with
  all controls and the CSV export grouped into panels on the right.

## How the link works

The computer sends newline-delimited JSON over a serial (USB) connection at
**115200 baud, 8N1**. One message per measurement:

```json
{"v": 1, "d": 0.352, "u": "mm", "t": 12.345, "found": true}
```

| field | meaning |
|---|---|
| `v` | protocol version (1) |
| `d` | diameter value, in the units of `u` |
| `u` | units (`mm`, or `px` if the computer is not calibrated) |
| `t` | sender elapsed seconds (informational) |
| `found` | whether a fiber was detected in that frame |

`external_diameter.py` reads this on a background thread and exposes the latest
value. The Pi keeps retrying the connection, so the program can be started in
any order and the cable can be plugged/unplugged at any time. Calibrate the
camera **on the computer** so the streamed `d` is already in millimetres
(matching the Target Diameter range of 0.30–0.60 mm).

### Which cable / adapter to use

The Pi side opens whatever serial device the link presents (`/dev/ttyACM*`,
`/dev/ttyUSB*` or `/dev/ttyGS*`) — auto-detected, or set `port=` when
constructing `ExternalDiameter`. The link must present a **serial/COM port** to
each side.

> ⚠️ Do **not** use a plain wires-only USB-A↔USB-A cable: both the PC and the Pi
> act as USB hosts and both drive 5 V on the line, so it won't transfer data and
> can damage the ports. You need one of the options below.

1. **USB-to-TTL serial adapter — recommended.** A CP2102 / CH340 / FTDI module.
   PC USB → adapter → Pi GPIO UART pins (TX↔RX, RX↔TX, GND↔GND). Appears as a COM
   port on Windows and `/dev/ttyUSB0` on the Pi. Cheapest and most reliable; it
   is what the auto-detection here was written for.
   - Search (ES): *"adaptador USB a TTL serial CP2102"*, *"convertidor USB a UART CH340"*
2. **Pi USB gadget (CDC-ACM serial) mode.** Configure the Pi as a serial gadget;
   it then appears as a COM port over a normal data cable into its USB-C (Pi 4/5)
   or micro-USB (Pi Zero) port — no special cable, just the right port + config.
   - Search (ES): *"cable USB A a USB C de datos"*
3. **USB-A↔USB-A data-bridge cable** (built-in bridge chip, e.g. Prolific
   PL-25A1). Works as a single A-to-A cable but driver support is fussier.
   - Search (ES): *"cable puente de datos USB a USB"*, *"cable de transferencia de datos USB a USB"*

In every case the result is a COM port on Windows and a `/dev/tty*` device on
the Pi; the protocol above is identical.

---

## Enabling the Pi hardware interfaces (one time)

The extruder ADC (MCP3008) and the spooler use **SPI**. Make sure it is enabled:

```bash
sudo raspi-config      # Interface Options -> SPI -> Enable, then reboot
```

If you use the GPIO UART pins for the serial link (option 1 above), enable the
serial **port** but disable the serial **login shell** in the same menu
(Interface Options → Serial Port).

---

## Microstepping (reducing stepper vibration)

The extrusion stepper is driven by a **DRV8825**. By default it ran in
**full-step** mode, which vibrates and disturbs the fiber. `extruder.py` now
enables **1/16 microstepping** for much smoother motion, and scales the step
frequency by 16 so your **RPM setting is unchanged**.

On this PCB only the driver's **M2** mode pin is wired to a GPIO; **M0** and
**M1** are left floating and the DRV8825's internal pull-downs hold them LOW.
With `M0 = M1 = LOW`:

| M2 | Microstep mode |
|----|----------------|
| LOW  | full step (vibrates) |
| HIGH | **1/16 step (smooth)** |

The code drives M2 HIGH at start-up.

### M2 pin number

On this PCB the DRV8825 **M2** pin is wired to **BCM GPIO22** (physical header
pin 15), confirmed by a continuity test:

```python
MICROSTEP_M2_PIN = 22   # in extruder.py
```

If you ever move it to a different board, re-confirm the pin (BCM 16 is the
stepper **direction** pin, so M2 is never 16). If the value is wrong the motor
still vibrates *and* spins at the wrong speed (because of the ×16 scaling). To
find it: power the Pi **off**, set a multimeter to continuity, touch one probe
to the DRV8825 **M2** pad and the other to header pins until it beeps — that
pin's **BCM** number is the value for `MICROSTEP_M2_PIN`.

To verify after setting it: run the extruder at a known RPM — it should sound
noticeably smoother/quieter, and turn at the same speed as before (not ~16×
slower). If it runs very slow, the pin is wrong.

To temporarily go back to full step, set `MICROSTEP_FACTOR = 1` and don't drive
M2 (or leave the wrong pin) — but microstepping is the recommended setting.

---

## Troubleshooting

- **`cannot import 'QtSvg' from 'PyQt5'`** — the QtSvg module is missing. The
  installer fixes this by installing `python3-pyqt5.qtsvg` from apt and building
  `fred-venv` with `--system-site-packages`. If you hit it manually:
  ```bash
  sudo apt install python3-pyqt5 python3-pyqt5.qtsvg
  ```
  and make sure your venv was created with `--system-site-packages` (delete and
  re-run `setup_install.sh` if it wasn't).
- **GUI doesn't appear / `qt.qpa.plugin` errors** — run from the Pi's desktop
  session (or with `DISPLAY` set), not a bare SSH session without X forwarding.
- **No diameter graph** — start *FrED Fiber Measure with Streaming* on the
  computer, connect its serial port and click **Start streaming**, then on the
  Pi press **Start Diameter/Camera Loop**.
- **Re-running the installer** is safe: it reuses an existing `fred-venv` and
  only installs what's missing.

---

## Run summary

```bash
# install once
bash setup_install.sh

# every time you want to run it:
source fred-venv/bin/activate
python main.py
# ...or the shortcut that does both:
bash start_fred.sh
```

Then, on your computer, run *FrED Fiber Measure with Streaming*, connect to the
serial port, and click **Start streaming**. On the Pi, press **Start
Diameter/Camera Loop** to begin graphing.

## Modules

- `main.py` — **entry point**; starts the GUI and the hardware-control thread.
- `user_interface.py` — PyQt5 interface (grouped controls + 3 enlarged graphs).
- `external_diameter.py` — reads the streamed diameter over USB serial and feeds
  it into the diameter plot / `Database` (replaces `fiber_camera.py`).
- `database.py` — data storage and CSV generation.
- `extruder.py` — heater + stepper control (thermistor, PID).
- `spooler.py` — DC spooling motor control (encoder, PID, calibration).
- `fan.py` — cooling-fan control.
- `fake_gpio.py` — RPi.GPIO stand-in for off-Pi testing.
- `calibration.yaml` — motor calibration (diameter calibration now lives on the
  computer).
- `setup_install.sh` — installer (apt packages + `fred-venv` + `requirements.txt`).
- `start_fred.sh` — activates `fred-venv` and runs `main.py`.
- `requirements.txt` — pip packages installed into the venv.
- `Moving_AVG_TEMP.py` — standalone temperature-test utility (not used by `main.py`).
