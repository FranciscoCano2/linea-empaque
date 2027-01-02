# Packaging line

[Español](README.md) · **English**

[![Tests](https://github.com/FranciscoCano2/linea-empaque/actions/workflows/pruebas.yml/badge.svg?branch=main)](https://github.com/FranciscoCano2/linea-empaque/actions/workflows/pruebas.yml)

A complete pharmaceutical end-of-line packaging cell, simulated with physics: it weighs every box, fills trays with a delta robot, packs them into shipping cases with a SCARA, then closes and palletizes the cases.

[![The line at work: the delta fills trays, the SCARA packs them and the palletizer stacks the cases](docs/media/linea.gif)](https://arya.tail6c6463.ts.net/linea/)

**[Open the demo](https://arya.tail6c6463.ts.net/linea/)** · [45-second video](https://arya.tail6c6463.ts.net/linea/linea.mp4)

The demo runs in the browser with nothing to install. You can move the camera, skip through time, and see what each station is doing and why it is waiting. The demo's interface, the code and the docs are in Spanish.

## What the line does

1. **Checkweigher.** Weighs each box without stopping it and rejects the ones that are out of tolerance.
2. **Delta robot.** Fills four trays at once. In the main run, each tray is a puzzle of 5 to 7 boxes in six sizes, solved with whatever boxes arrive.
3. **Tray tower.** Supplies empty trays one at a time and refills itself.
4. **SCARA.** Picks up the whole tray load with a 48-cup vacuum plate and sets it down in the shipping case.
5. **Case closer and palletizer.** The full case moves to another conveyor, is closed, and is stacked about 9 seconds later.

A virtual PLC coordinates everything with state machines, interlocks and an emergency stop.

![The control desk, with the state of each station, the weights and the trays being filled](docs/media/mesa.png)

### The seven runs

| Run (name in the demo) | What it shows |
| --- | --- |
| Full line (Línea completa) | From loose box to pallet, with trays filled like puzzles |
| Boxes in streaks (Cajas en rachas) | Boxes arrive in streaks of two to four of the same size |
| No planning (Sin planificar) | The same boxes as the first run, each placed in the first free spot |
| Kits of three (Kits de tres) | Always one small, one medium and one large box |
| Boxes on edge (Cajas de canto) | A flipper turns boxes 90°, so a case holds 6 kits instead of 4 |
| Pack mode (Modo pack) | Small boxes are grouped in sixes and wrapped in film |
| Emergency stop (Parada de emergencia) | The line stops with both robots loaded, is reset, and carries on |

## The numbers

In the main run, 13 minutes of line time with physics at 1 ms steps:

| | |
| --- | --- |
| Boxes weighed | 669, of which 43 rejected |
| Trays filled | 96, **all of them full**, in 71 different layouts |
| Shipping cases closed | 23 |
| Largest packing error | 2.0 mm and 0.7° across 600 boxes |
| Robot collisions | 0 |

There are 1,683 ways to fill a tray. The algorithm picks the box, tray, position and rotation that bring a tray closest to completion, and never places a box where the tray could no longer be completed. In "No planning", almost no tray comes out full.

## Architecture

**The simulation runs ahead of time on a PC, and the browser only plays it back.** The demo is therefore served as static files, with no GPU or computation on the server.

```mermaid
flowchart LR
  U["universos/ and modelos/<br/>configuration, seeds and layout"] --> S
  subgraph PC["Offline: Python"]
    S["MuJoCo physics"] <--> P["Virtual PLC"]
    P <--> C["Kinematics and planner"]
    O["Parameter search<br/>Optuna"] -.->|chosen configuration| S
  end
  S --> G["Recording (.guion)<br/>under 0.1 MB per minute"]
  G --> W
  subgraph NAV["Browser: TypeScript and three.js"]
    W["Player"] --> D["3D scene and control desk"]
  end
```

| Folder | Contents |
| --- | --- |
| `sim/linea/` | Scene and physics, PLC, kinematics, optimizer and recording exporter |
| `sim/tests/` | Simulation tests |
| `universos/`, `modelos/` | The runs (configuration and seeds) and the plant layout |
| `scripts/` | Precomputation, parameter search, acceptance criteria for each phase, and publishing |
| `web/` | The player: reads the recording, interpolates, computes forward kinematics and draws |
| `docs/` | Design, decisions and reports |

The recording stores what happened during the run. On the same PC, the same configuration always produces the same file, byte for byte.

## Running it

You need Python 3.10 and Node 22.12 or newer (24 or 26; 23 and 25 are not supported). The commands are for Windows, from the root of the repo:

```powershell
py -3.10 -m venv sim/.venv
sim/.venv/Scripts/python -m pip install -r sim/requirements.lock
sim/.venv/Scripts/python scripts/precalcular.py universos/linea-corto.json
npm --prefix web ci
npm --prefix web run dev
```

Then open `http://localhost:5173/?guion=linea-corto`. That run lasts one minute and takes two or three to compute. The main one, `universos/linea-rompecabezas.json`, takes about an hour. Recordings are not in the repo: you have to compute them.

### Tests

```powershell
sim/.venv/Scripts/python -m pytest sim
npm --prefix web test
```

The first command simulates stretches of the line and takes several minutes. In the second, four tests are skipped unless `f0-prueba` and `f1-corto` have been computed.

## What is simplified

- **The cameras are simulated.** They report the exact box format and the true position with a little noise. There are no images and no AI.
- **The robots** are generic and follow their trajectories without simulating the motors.
- **The cardboard** goes from flat sheet to case inside the tunnel, without folding, and the film on the packs does not shrink.

## Planned, not done yet

The stage in progress is **real vision** ([brief](docs/fase-8.md), in Spanish). None of this works yet:

- [ ] Labelled synthetic images for training
- [ ] A trained network to replace the simulated cameras
- [ ] Damaged boxes and their rejection
- [ ] The camera view, with detections, in the demo

## Documentation (in Spanish)

- [Preliminary design](docs/anteproyecto.md): the design and the decisions.
- [Full line](docs/linea-completa.md), [trays as puzzles](docs/rompecabezas.md) and [tray tower](docs/torre-unica.md).
- [PLC input and output table](docs/tabla-es.md).
- [Reports](docs/informes/) for each phase: what was tested, what was measured and what was left open.
- [How the demo is published](docs/publicar.md) and how the GIF and video are recorded.

## License

Copyright (C) 2026 Francisco Cano. [AGPL-3.0](LICENSE), without warranty: you may use, modify and redistribute it, but you must publish the source under the same licence, even if you only offer it as a network service.

Until 31 December 2026 the project was published under the MIT licence, and those versions keep it. It changed because the real vision is trained with Ultralytics YOLO, which is AGPL-3.0.
