---
name: design-starting-form
description: Use at the start of an end-to-end design task when the brief gives a spec but no starting lens, and again when the optimizer stalls or diverges and the question is whether the form itself is wrong.
---

# Choose a starting form

A guide, not a rule: the map below is where classic lens and mirror forms have done well, by field and aperture. Use it to
shortlist forms and to say why, then let the lens decide.

## 1. Place the brief on the map

- **Aperture:** image-space NA. For an object at infinity, NA ≈ 1 / (2 · F#).
- **Field:** the half field of view in degrees. From an image height h and focal length f, θ = atan(h / f).

## 2. Read the map

Rough regions: NA by half field, read from the form map in Smith, *Modern Lens Design* (p. 42), with forms that map
leaves out added from historical designs. The regions overlap and their edges are soft. They assume a visible-band
imaging lens: a longer band (IR) lets a form reach further, and a shorter band (UV) less far. The farther a point lies
up and to the right, the harder the design.

| form | NA, about | half field, about | notes |
|---|---|---|---|
| parabola (mirror) | 0.02-0.05 | under 0.5° | on-axis only |
| singlet | 0.02-0.04 | 0.3-6° | slow; not in Smith's map |
| achromatic doublet | 0.04-0.12 | under 0.6° | corrects colour on axis |
| aspheric collimator | 0.15-0.5 | under 0.5° | not in Smith's map |
| optical disk objective | 0.3-0.6 | under 0.7° | fast, a single wavelength |
| Cassegrain | 0.05-0.12 | 0.5-1.2° | two mirrors, obscured |
| Ritchey-Chrétien | 0.04-0.08 | 0.8-1.5° | Cassegrain with the coma corrected |
| microscope objective | 0.15-0.6 | 0.7-2.5° | very fast, small field |
| unobscured three-mirror | 0.05-0.1 | 2-4° | off-axis mirrors, no obscuration |
| Schmidt-Cassegrain | 0.08-0.15 | 2.5-6° | catadioptric, folded |
| Schmidt | 0.2-0.4 | 2-6° | fast, curved image |
| telephoto | 0.05-0.15 | 3-8° | total track shorter than f; not in Smith's map |
| Petzval | 0.15-0.35 | 4-12° | fast, narrow field, curved field |
| landscape | 0.02-0.05 | 8-20° | slow |
| Cooke triplet | 0.05-0.12 | 10-20° | the simplest anastigmat (historical examples reach f/3.5, 30°) |
| split triplet | 0.12-0.2 | 8-18° | a triplet with one element split, faster |
| Tessar | 0.06-0.12 | 12-25° | a triplet with a cemented rear |
| double Gauss | 0.12-0.3 | 12-30° | fast, moderate field |
| meniscus | 0.04-0.08 | 20-35° | slow, wider |
| symmetric wide angle (Angulon, Biogon, Hologon, Topogon) | 0.04-0.12 | 30-60° | short back focus, low distortion |
| retrofocus | 0.1-0.25 | 30-70° | back focal distance longer than f; more distortion |
| fisheye | 0.07-0.15 | 60-100° | extreme field, large distortion |

## 3. Shortlist, then weigh what the map leaves out

- **Shortlist:** take the two or three forms whose regions hold the brief's point. When the point is near a region's
  edge, also take the next more complex neighbour: a form at its edge spends its margin before tolerancing.
- **What the map leaves out:**
  - A back focal distance longer than f, room for a mirror or a window, points to retrofocus.
  - A track shorter than f points to telephoto.
  - Past about 45° half field, choose between the symmetric wide angles (short back focus, low distortion) and the
    retrofocus (long back focus, more distortion) by the back focus and distortion the brief needs.
  - A telecentric lens does not sit on this map by angle: place it by object-space NA and object height.
  - Image-space telecentricity, a wide band, a distortion limit and the element count also move the choice.
- **Say which form you picked, and why**, in one or two lines, before you build it. A starting design or a design
  rule the user gives for this class outranks the map.

## 4. Revisit it

- **Revisit the form when the optimizer** stalls with the edge field or the aperture short, or diverges:
  - step to the neighbour on the map in the direction the shortfall points: more field, or more aperture;
  - or split the strongest element.
- **Before you change the form,** record why the current one could not reach the spec.
