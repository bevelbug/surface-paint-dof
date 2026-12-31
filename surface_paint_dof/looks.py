"""Scene-local brush settings and the bridge for pre-profile shots."""

from bpy.props import FloatProperty, IntProperty
from bpy.types import PropertyGroup


PROFILES = {
    'WATERCOLOR': ('watercolor', (14, 3.0, .60)),
    'OIL': ('oil', (16, 2.0, .73)),
    'LOW_TEXTURE': ('low_texture', (18, 3.4, .54)),
}
CHANNELS = ('stroke_size', 'simplification', 'stroke_definition')


class SPF_BrushLook(PropertyGroup):
    stroke_size: IntProperty(name='Stroke Size', default=14, min=2, max=64,
                             description='Brush size in pixels. With resolution scaling, this is the size at 1080p')
    simplification: FloatProperty(name='Shape Simplification', default=3., min=0., max=8.,
                                  description='Group small details into larger color shapes for this brush style')
    stroke_definition: FloatProperty(name='Stroke Definition', default=.60, min=0., max=1., subtype='FACTOR',
                                     description='How closely the color follows each brush mark for this style')


def initialize(settings):
    if settings.looks_initialized:
        return

    legacy = bool(settings.root) or any(settings.is_property_set(prop) for prop in CHANNELS)
    if legacy:
        # Keep F-curves and drivers on their original paths. Each style can
        # offset that animation relative to these values at the upgrade frame.
        settings.legacy_look = tuple(getattr(settings, prop) for prop in CHANNELS)
        settings.use_legacy_look = True
        settings.stable_lighting = False

    for profile, defaults in PROFILES.values():
        look = getattr(settings, profile)
        values = settings.legacy_look if legacy else defaults
        for prop, value in zip(CHANNELS, values):
            if legacy or not look.is_property_set(prop):
                setattr(look, prop, round(value) if prop == 'stroke_size' else value)
    settings.looks_initialized = True
