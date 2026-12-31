"""Camera-driven painterly focus for Cycles."""

import bpy
from bpy.props import (BoolProperty, BoolVectorProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, IntVectorProperty, PointerProperty, StringProperty)
from bpy.types import Operator, Panel, PropertyGroup

from . import looks, overscan, setup
from .help_ui import SPF_OT_help


def update_brush_style(settings, _context):
    root = settings.root
    if (root and root.get('surface_paint_revision', 0) >= 3
            and root.get('surface_paint_scene') == settings.id_data and settings.effect and settings.effect.is_editable):
        setup.graph.brush_style(settings.effect, settings.brush_style)


def get_anchor_scale(obj):
    return 1.0 / (1.0 + obj.get(setup.ANCHOR_SCALE, 0.0))


def set_anchor_scale(obj, scale):
    # Missing object attributes read as zero in Cycles. Store an offset so
    # untouched objects use 1x without creating properties on every object.
    if scale == 1.0:
        if setup.ANCHOR_SCALE in obj:
            del obj[setup.ANCHOR_SCALE]
    else:
        obj[setup.ANCHOR_SCALE] = 1.0 / scale - 1.0
    obj.update_tag(refresh={'OBJECT'})


class SPF_Settings(PropertyGroup):
    amount: FloatProperty(name='Paint Amount', default=.65, min=0, max=1, subtype='FACTOR',
                          description='Strength of the paint away from camera focus. Higher amounts reveal broader brushwork')
    sharp_width: FloatProperty(name='Sharp Zone', default=.35, min=.001, soft_max=5, subtype='DISTANCE',
                               description='Half-width of the region kept sharp, measured from camera focus')
    falloff: FloatProperty(name='Focus Falloff', default=3, min=.01, soft_max=40, subtype='DISTANCE',
                           description='Distance from the sharp zone to full paint')
    brush_style: EnumProperty(name='Brush Style', items=(
        ('WATERCOLOR', 'Watercolor', 'Soft pigment shapes with visible brushwork', 0),
        ('OIL', 'Oil Paint', 'Use the Oil Paint stroke pattern from Blender Essentials', 1),
        ('LOW_TEXTURE', 'Low Texture', 'Quiet stroke edges and simplify small details into larger color shapes', 2),
    ), default='WATERCOLOR', options=set(), update=update_brush_style)
    watercolor: PointerProperty(type=looks.SPF_BrushLook)
    oil: PointerProperty(type=looks.SPF_BrushLook)
    low_texture: PointerProperty(type=looks.SPF_BrushLook)
    stable_lighting: BoolProperty(name='Stable Under Lighting', default=True, options=set(),
                                  description='Use the surface-tracked stroke pattern to guide paint. Lights still control the color and shading')
    far_strokes: FloatProperty(name='Larger Far Strokes', default=0., min=0., max=1., subtype='FACTOR',
                               description='Blend in larger surface-tracked marks deep behind focus. Zero keeps the original brushwork')
    looks_initialized: BoolProperty(options={'HIDDEN'})
    use_legacy_look: BoolProperty(options={'HIDDEN'})
    legacy_look: FloatVectorProperty(size=3, options={'HIDDEN'})
    # Keep the original RNA paths available to saved compositors and animation.
    stroke_size: IntProperty(default=14, min=2, max=64, options={'HIDDEN', 'ANIMATABLE'})
    simplification: FloatProperty(default=3., min=0., max=8., options={'HIDDEN', 'ANIMATABLE'})
    stroke_definition: FloatProperty(default=.60, min=0., max=1., subtype='FACTOR', options={'HIDDEN', 'ANIMATABLE'})
    scale_with_resolution: BoolProperty(name='Scale with Resolution', options=set(),
                                        description='Scale the pixel footprint from 1080p while keeping stroke placement anchored')
    boil_amount: FloatProperty(name='Boil Amount', default=0., min=0., max=1., subtype='FACTOR',
                               description='Vary the shape of the out-of-focus brush marks while keeping them anchored to surfaces')
    boil_hold: IntProperty(name='Hold Frames', default=3, min=1, max=24,
                           description='Frames between changes to the paint pattern. Surface tracking still updates on every frame')
    overscan_percent: FloatProperty(name='Extra Frame Size', default=3.33, min=1., max=20., soft_max=10.,
                                    subtype='PERCENTAGE', precision=2, options=set(),
                                    description='Total extra width and height, split across opposite edges. Larger margins render more pixels')
    overscan_folder: StringProperty(name='Cropped PNG Folder', subtype='DIR_PATH', default='//surface_paint_overscan',
                                    description='Where Blender will write the center-cropped 16-bit PNGs when rendering with overscan')
    overscan_active: BoolProperty(options={'HIDDEN'})
    overscan_resolution: IntVectorProperty(size=3, options={'HIDDEN'})
    overscan_size: IntVectorProperty(size=2, options={'HIDDEN'})
    overscan_source: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    overscan_camera: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    tracking: PointerProperty(name='Tracking Collection', type=bpy.types.Collection,
                              description='Surfaces that need local anchors instead of world tracking. Rebuild after changing')
    anchor_mode: EnumProperty(name='Anchor', items=(
        ('OBJECT', 'Object Space', 'Keep strokes attached to rigid moving props'),
        ('UV', 'Active UV', 'Use a consistent UV map for deforming meshes or Alembic')
    ), description='Coordinates for the tracking collection. Rebuild after changing')
    protected: PointerProperty(name='Keep Sharp Collection', type=bpy.types.Collection,
                               description='Reserve visible pixels of these meshes and curves from paint. Rebuild after changing')
    protect_grease: BoolProperty(name='Keep Grease Pencil Sharp',
                                description='Protect visible Grease Pencil strokes and fills. Refresh Setup after changing')
    diagnostic: EnumProperty(name='Render Preview', items=(
        ('FINAL', 'Final Image', 'Render the painted image', 0),
        ('FOCUS', 'Focus Mask', 'Black stays sharp. White receives the full paint effect', 1),
        ('PROTECTION', 'Protected Coverage', 'White shows the visible Keep Sharp and Grease Pencil coverage', 2),
        ('ANCHORS', 'Local Anchor Coverage', 'White shows the surfaces with full object-space or UV tracking', 3),
    ), default='FINAL', options=set())
    preview: BoolProperty(options={'HIDDEN'})  # Saved 0.1 compositors still drive this property.
    root: PointerProperty(type=bpy.types.NodeTree, options={'HIDDEN'})
    effect: PointerProperty(type=bpy.types.NodeTree, options={'HIDDEN'})
    previous: PointerProperty(type=bpy.types.NodeTree, options={'HIDDEN'})
    layer: StringProperty(options={'HIDDEN'})
    token: StringProperty(options={'HIDDEN'})
    previous_compositing: BoolProperty(options={'HIDDEN'})
    owned_flags: BoolVectorProperty(size=3, options={'HIDDEN'})
    owns_grease_pass: BoolProperty(options={'HIDDEN'})


class SPF_OT_build(Operator):
    bl_idname = 'surface_paint_dof.build'
    bl_label = 'Build Surface Paint'
    bl_description = 'Build or refresh the Surface Paint compositor for this Cycles scene'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            setup.build(context)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, 'Surface Paint is ready. Render with F12.')
        return {'FINISHED'}


class SPF_OT_remove(Operator):
    bl_idname = 'surface_paint_dof.remove'
    bl_label = 'Restore Previous Compositor'
    bl_description = 'Remove Surface Paint and reactivate the previous compositor'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(context.scene and context.scene.surface_paint_dof.root)

    def execute(self, context):
        try:
            setup.remove(context.scene)
        except RuntimeError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class SPF_OT_overscan(Operator):
    bl_idname = 'surface_paint_dof.overscan'
    bl_label = 'Set Up Overscan'
    bl_description = 'Add an overscan camera margin and a cropped PNG output, or restore the original camera and resolution'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        active = scene.surface_paint_dof.overscan_active
        try:
            (overscan.disable if active else overscan.enable)(scene)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError, OSError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, 'Overscan disabled' if active else 'Overscan ready. Cropped PNGs are saved on render.')
        return {'FINISHED'}


class SPF_PT_main(Panel):
    bl_label = 'Surface Paint DOF'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Surface Paint'

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.surface_paint_dof
        if scene.render.engine != 'CYCLES':
            layout.label(text='Choose Cycles to build the effect.', icon='INFO')
        row = layout.row(align=True)
        row.prop(settings, 'amount', slider=True)
        row.operator('surface_paint_dof.help', text='', icon='QUESTION')
        if not settings.root or scene.compositing_node_group != settings.root:
            layout.operator('surface_paint_dof.build', icon='NODETREE')
        elif settings.root.get('surface_paint_revision') != setup.graph.REVISION:
            layout.operator('surface_paint_dof.build', text='Update Surface Paint Setup', icon='FILE_REFRESH')
        elif setup.needs_refresh(settings):
            layout.operator('surface_paint_dof.build', text='Apply Setup Changes', icon='FILE_REFRESH')
        elif settings.diagnostic != 'FINAL':
            layout.label(text='Render preview is active.', icon='INFO')
        if scene.camera and scene.camera.data.dof.use_dof:
            layout.label(text='Camera optical depth of field is enabled.', icon='INFO')

        header, body = layout.panel('surface_paint_look', default_closed=True)
        header.label(text='Paint Look')
        if body:
            body.use_property_split = True
            body.prop(settings, 'brush_style')
            revision = settings.root.get('surface_paint_revision', 0) if settings.root else setup.graph.REVISION
            if settings.looks_initialized and revision >= 5:
                look = getattr(settings, looks.PROFILES[settings.brush_style][0])
                body.prop(look, 'stroke_size')
                body.prop(look, 'simplification')
                body.prop(look, 'stroke_definition', slider=True)
                body.prop(settings, 'stable_lighting')
                if revision == setup.graph.REVISION:
                    body.prop(settings, 'far_strokes', slider=True)
            elif settings.root:
                body.prop(settings, 'stroke_size', text='Stroke Size')
                body.prop(settings, 'simplification', text='Shape Simplification')
                body.prop(settings, 'stroke_definition', text='Stroke Definition', slider=True)
            body.prop(settings, 'scale_with_resolution')
            body.separator()
            body.prop(settings, 'boil_amount', slider=True)
            if settings.boil_amount > 0:
                body.prop(settings, 'boil_hold')

        header, body = layout.panel('surface_paint_overscan', default_closed=True)
        header.label(text='Overscan')
        if body:
            active = settings.overscan_active
            if active:
                width, height = overscan.dimensions(settings)
                body.label(text=f'Cropped PNGs at {width} × {height}')
            form = body.column(align=True)
            form.use_property_split = True
            form.enabled = not active
            if not active:
                form.prop(settings, 'overscan_percent')
            form.prop(settings, 'overscan_folder')
            row = body.row()
            row.enabled = (active or bool(settings.root and scene.compositing_node_group == settings.root
                                          and settings.root.get('surface_paint_revision') == setup.graph.REVISION))
            row.operator('surface_paint_dof.overscan', text='Disable Overscan' if active else 'Enable Overscan')

        header, body = layout.panel('surface_paint_advanced', default_closed=True)
        header.label(text='Advanced')
        if body:
            body.use_property_split = True
            body.prop(settings, 'sharp_width')
            body.prop(settings, 'falloff')
            body.prop(settings, 'tracking')
            if settings.tracking:
                body.prop(settings, 'anchor_mode')
                obj = context.active_object
                if obj and obj.type in setup.SURFACES and obj.name in settings.tracking.all_objects:
                    row = body.row()
                    row.enabled = obj.is_editable
                    row.prop(obj, 'surface_paint_anchor_scale')
            body.prop(settings, 'protected')
            body.prop(settings, 'protect_grease')
            body.prop(settings, 'diagnostic')
            if settings.root:
                body.operator('surface_paint_dof.build', text='Refresh Setup', icon='FILE_REFRESH')
                body.operator('surface_paint_dof.remove')


CLASSES = (looks.SPF_BrushLook, SPF_Settings, SPF_OT_build, SPF_OT_remove, SPF_OT_overscan, SPF_OT_help, SPF_PT_main)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.surface_paint_dof = PointerProperty(type=SPF_Settings)
    bpy.types.Object.surface_paint_anchor_scale = FloatProperty(
        name='Anchor Scale', default=1.0, min=.25, max=4., soft_min=.5, soft_max=2., precision=2,
        options=set(), get=get_anchor_scale, set=set_anchor_scale,
        description='Stroke size on the selected tracked object. Use 2.0 for larger marks or 0.5 for smaller marks')


def unregister():
    del bpy.types.Object.surface_paint_anchor_scale
    del bpy.types.Scene.surface_paint_dof
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
