# Surface Paint DOF

Surface Paint DOF is a small Blender add-on for using brushwork as depth of field in Cycles. It reads the camera’s focus and paints softer, broader shapes away from it. The brush pattern follows the scene as the camera moves.

## Try it

1. Download the install ZIP attached to the latest GitHub release. In Blender 5.2 or 5.3, open **Preferences → Get Extensions → Install from Disk** and select that ZIP.
2. In a copy of your shot, choose **Cycles** and set the camera’s focus distance or focus object. The add-on reads animated focus even with the camera’s optical **Depth of Field** checkbox off. Leave it off for a paint-only render.
3. Press **N** in the 3D Viewport, open **Surface Paint**, and click **Build Surface Paint**. Start at about **65% Paint Amount** and render with **F12**. The **?** button has a short guide to the panel.

Surface Paint uses its own compositor output. **Advanced → Restore Previous Compositor** switches back to the compositor that was active before the build. Surface Paint DOF installs separately from Stylized Depth of Field 2.4. If you have an earlier Surface Paint setup, click **Update Surface Paint Setup** to refresh its nodes with your saved settings.

## Paint Look

- **Brush Style** switches between Watercolor and Oil Paint from Blender Essentials, or Low Texture. Low Texture keeps the watercolor brush pattern and gives it quieter marks and simpler color shapes.
- **Stroke Size** sets the overall scale of the brushwork. **Scale with Resolution** treats this size as a 1080p reference and scales the pixel footprint to your render height. Leave it off to use fixed pixel sizes.
- **Shape Simplification** groups small details into larger shapes. **Stroke Definition** controls how strongly individual marks shape the paint. Each style remembers its own size, simplification, and definition in the scene. Paint Amount, focus, resolution scaling, and boil still apply to the whole shot.
- **Stable Under Lighting** keeps the brush guide on the surface as lights change. The paint still takes its color and shading from the render. New setups start with this enabled. If you update a setup from before 0.5, it starts off to preserve the look, and each brush style starts with the old shared values. Any existing brush animation stays in place.
- **Larger Far Strokes** blends in a larger brush deep behind the focus plane. The slider starts at zero. Paint Amount still controls the overall effect, and Focus Falloff controls how far away those marks appear. Focus pulls fade the larger marks in or out at a fixed size. This uses an extra paint pass while enabled.
- **Boil Amount** varies the brush shape while keeping its surface anchor. Try **15%** with a **3-frame hold** for a subtle stepped look. Higher amounts change the marks more. Longer holds slow down the changes. Surface tracking and camera focus continue updating each frame.

## Overscan for camera pans

If paint flickers as scenery enters the edge of the frame, open **Overscan**, choose an output folder, and click **Enable Overscan**. Start with the default **3.33%**. At 1920 × 1080 this adds 32 pixels on each side and 18 on the top and bottom. Those extra pixels give the brush filter more room around the edge and cost about 7% more render pixels.

The add-on uses a temporary camera that follows the shot camera. The regular Render Result shows the padded view. The selected folder receives the cropped **16-bit PNG** sequence at your delivery resolution. Use **Disable Overscan** to return to your original camera and resolution. Turning overscan on requires a single perspective or orthographic camera, with Render Region and multiview off.

## Advanced

- **Sharp Zone** sets the distance on either side of the focus plane kept sharp. **Focus Falloff** sets how far beyond that the paint reaches full strength.
- Room surfaces and other static objects use Cycles’ world Position pass. For animated props, pick a **Tracking Collection** and **Refresh Setup**. Choose **Object Space** for rigid motion or **Active UV** for deforming meshes with consistent UVs. Only materials on surfaces in that collection receive the tracking nodes. Refresh the setup after changing its collection, anchor mode, or materials.
- Select an object in the Tracking Collection to reveal **Anchor Scale**. Try **2.0** if the marks on that prop are too small, or **0.5** if they are too big. The setting belongs to the object and works with both Object Space and Active UV. It takes effect on the next render after the object is set up for tracking.
- **Keep Sharp Collection** uses Cycles’ object Cryptomatte to preserve visible parts of the chosen meshes or curves and keep their colors out of the paint. Refresh after changing the collection or renaming its objects. This is useful for an outline mesh or a character that should stay sharp across its full depth.
- **Keep Grease Pencil Sharp** protects visible Grease Pencil strokes and fills. Use **Keep Sharp Collection** for mesh outlines and strokes made from curves or geometry. Click **Refresh Setup** after changing these settings.
- **Render Preview** can show the focus mask, protected coverage, or local tracking coverage. Set it back to **Final Image** before saving final frames.

The compositor uses visible background pixels to fill the small area it needs around a sharp silhouette. Through fully clear holes in a cutout material, it can use the visible background. Partial translucency, dense fog, strong motion blur, and unusual projection types can still produce mixed pixels that need shot-specific compositing. Broad brushwork costs more to process at high resolutions.
