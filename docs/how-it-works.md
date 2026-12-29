# How the plasma ring works

[`scripts/plasma.py`](../scripts/plasma.py) reads the last year of public contributions and
renders it as a torus of light. [`plasma.yml`](../.github/workflows/plasma.yml) runs it every
12 hours and publishes the images to the `output` branch, which the README embeds.

## Reading it

- Each day is one loop around the tube.
- More contributions make a loop wider and hotter, on a log scale so one huge day does not
  flatten the rest.
- Time starts at the back right, runs around the back and the left side, and ends at today on
  the right. The thin stretch is days with no contributions.
- The threads winding along the tube are decoration, sized by the days around them.

## Files on `output`

| File | Shown when |
| --- | --- |
| `plasma-dark.webp` | dark theme |
| `plasma-light.webp` | light theme, on a rounded navy panel |
| `plasma-*-still.webp` | the viewer has reduced motion turned on |

`output` is overwritten on every run, so don't edit it by hand.

## Changing the look

The constants at the top of the script set size, frame count and colour. `HEAT` is the colour:
how fast red, green and blue each saturate. To try one frame quickly:

```bash
GITHUB_TOKEN=$(gh auth token) PLASMA_STILL=30 python scripts/plasma.py robertpierson dist
```
