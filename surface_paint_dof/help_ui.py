"""Short offline help for the Surface Paint sidebar."""

from textwrap import wrap

import bpy


TOPICS = (
    ('FOCUS', 'Setup and Focus', (
        'Set the shot to Cycles and choose a camera focus object or distance. Leave optical Depth of Field off for a paint-only result.',
        'Build Surface Paint and render a frame. Try Paint Amount at 65%. Use Sharp Zone and Focus Falloff in Advanced to set where paint starts.',
        'Restore Previous Compositor returns the shot to its earlier compositor.',
    )),
    ('TRACKING', 'Tracking and Protection', (
        'Static geometry tracks in world space. Add moving props to a Tracking Collection and click Apply Setup Changes.',
        'Use Object Space for rigid props and Active UV for deforming meshes. Select a tracked prop to adjust its Anchor Scale.',
        'Use Keep Sharp Collection for mesh outlines and curves. Use Keep Grease Pencil Sharp for native Grease Pencil.',
    )),
    ('BOIL', 'Paint Boil', (
        'Try Boil Amount at 15% and Hold Frames at 3. Higher Amount makes the brush marks change more. Higher Hold Frames slows the changes.',
        'The paint pattern changes on the held steps while the surface continues to move every frame. Set Amount to zero for steady brushwork.',
    )),
    ('OVERSCAN', 'Overscan', (
        'Use this if paint flickers at the frame border during a pan. A small camera margin supplies the filter with pixels outside the delivered image.',
        'Enable Overscan and render. Use the cropped PNGs in the chosen folder. The normal render result shows the wider frame.',
        'Disable Overscan to return to the original camera and resolution. Larger margins cost more render time.',
    )),
)


class SPF_OT_help(bpy.types.Operator):
    bl_idname = 'surface_paint_dof.help'
    bl_label = 'Surface Paint Help'
    bl_description = 'Read setup, tracking, paint boil, and overscan tips'

    topic: bpy.props.EnumProperty(name='Topic', items=[(key, title, '') for key, title, _ in TOPICS])

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, width=440, confirm_text='Close')

    def draw(self, _context):
        layout = self.layout
        layout.prop(self, 'topic', text='')
        paragraphs = next(lines for key, _, lines in TOPICS if key == self.topic)
        for paragraph in paragraphs:
            layout.separator(factor=.6)
            col = layout.column(align=True)
            for line in wrap(paragraph, 60):
                col.label(text=line)

    def execute(self, _context):
        return {'FINISHED'}
