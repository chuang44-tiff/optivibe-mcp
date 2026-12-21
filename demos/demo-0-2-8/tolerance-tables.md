# Tolerance tables

[← All 0.2.8 demos](README.md)

A judged yield is relative to the tolerance table it was graded on. The same lens passes more builds on a tighter table
and fewer on a looser one: for a lens with nominal margin, tight enough tolerances make nearly every build pass. So read each yield on the demo pages
together with its table below, and do not compare yields across tables.

All the judges' tables use the same draw rule: each singlet or cemented group is one rigid mount, tilted about its front
vertex. A shared cemented radius is perturbed once, index offsets apply at all wavelengths, and aspheric coefficients
stay fixed. Every value is a normal draw with sigma = bound / 3, truncated at 3 sigma. The axial adjustment is the
compensator, and a build that needs it past its travel fails.

## 16 mm camera lens (1.1-inch sensor)

| tolerance | camera-grade (a table we set; the LWIR table builds on it) | higher-precision camera-grade (the challenge's table, named in the camera brief) |
|---|---|---|
| radius, per curved surface | ±0.20 % | ±0.10 % |
| glass centre thickness | ±50 µm | ±30 µm |
| air spacing between groups | ±30 µm | ±25 µm |
| group decenter, X and Y | ±25 µm | ±15 µm |
| group tilt, X and Y | ±3′ | ±2′ |
| index, per element | ±0.0005 | ±0.0002 |
| detector tilt, X and Y | ±3′ | ±3′ |
| axial focus adjustment (compensator travel) | ±100 µm | ±100 µm |

The camera lens on these pages missed its nominal gate, so it was not judged on either table.

The agent's in-loop gauge cannot take this table. It takes a vendor preset plus element decenter and tilt, and the
closest match is:
- camera-grade: `{"vendor": "Generic", "grade": "Precision", "element_decenter": 0.025, "element_tilt": 0.05}`;
- higher-precision camera-grade: `{"vendor": "Generic", "grade": "HighPrecision", "element_decenter": 0.015, "element_tilt": 0.0333}`.

## Dual-band scan lens (challenge table)

| tolerance | value |
|---|---|
| radius, per curved surface | ±0.08 % |
| glass centre thickness | ±25 µm |
| air spacing between groups | ±20 µm |
| group decenter, X and Y | ±12 µm |
| group tilt, X and Y | ±1.5′ |
| index, per element | ±0.0002 |
| target tilt, X and Y | ±2′ |
| axial target adjustment (compensator travel) | ±150 µm |
| judged yield | 100 % (1000 / 1000) |

## 25 mm f/1.0 LWIR lens (an infrared table we set)

The challenge sheet has no infrared column. This table is the camera-grade values with the index tolerance doubled
(our choice). The detector's germanium window is
part of the detector and gets no tolerances.

| tolerance | value |
|---|---|
| radius, per curved surface | ±0.20 % |
| centre thickness | ±50 µm |
| air spacing | ±30 µm |
| element decenter, X and Y | ±25 µm |
| element tilt, X and Y | ±3′ |
| index, per element | ±0.0010 |
| detector tilt, X and Y | ±3′ |
| axial focus adjustment (compensator travel) | ±100 µm |
| judged yield, at 20 °C | 88.9 % (889 / 1000) |

In-loop gauge preset: `{"vendor": "Generic", "grade": "Precision", "element_decenter": 0.025, "element_tilt": 0.05}`.

## 10x / NA 0.45 microscope objective

The 10x judge uses the tolerance tool's preset budget,
`{"vendor": "Generic", "grade": "HighPrecision", "element_decenter": 0.010, "element_tilt": 0.0167}`, with refocus
plus one lateral push of up to 0.05 mm. Judged yield: 52.4 % (1048 / 2000).

[← All 0.2.8 demos](README.md)
