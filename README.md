# Surface Paint DOF

Surface Paint DOF is a free Blender Cycles add-on for painterly depth of field. It follows your camera focus, keeps the subject sharp, and anchors out-of-focus brushstrokes to the scene.

For Cycles or Eevee with bokeh shapes and bloom, see [Stylized Depth of Field](https://github.com/bevelbug/blender-stylized-dof).

## Install

Grab the `surface_paint_dof` install ZIP from [Releases](https://github.com/bevelbug/surface-paint-dof/releases/latest). In Blender 5.2 or newer, open **Preferences → Get Extensions → Install from Disk** and choose the ZIP.

[Surface Paint DOF on Gumroad](https://bevelbug.gumroad.com/l/surface-paint-dof)

## First render

1. Use Cycles and set the camera’s focus distance or focus object.
2. Press **N** in the 3D Viewport and choose **Surface Paint → Build Surface Paint**.
3. Render a frame with **F12** and adjust **Paint Amount** to taste.

Paint Look has per-style brush settings, Larger Far Strokes, and boil. Overscan is there for pans that need a little more room at the frame edge. The **?** button covers the basics. [Full guide](surface_paint_dof/README.md) · [Changelog](CHANGELOG.md)

GPL-3.0-or-later. The bundled Paint Filter is by Pau Homs. [License](LICENSE) · [Asset credits](surface_paint_dof/THIRD_PARTY_NOTICES.md)
