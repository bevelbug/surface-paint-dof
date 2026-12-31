"""A Cycles beauty goes through isolation, tracked paint, and one focus blend."""
from functools import cache
from pathlib import Path

import bpy

from . import looks

ASSET = 'spf_brush_asset_stable_guide'
REVISION = 6
BRUSH_NODES = ('Fine Brushwork', 'Broad Brushwork', 'Far Brushwork')


def node(tree, kind, label):
    n = tree.nodes.new(kind)
    n.name = n.label = label
    return n


def put(tree, target, value):
    if isinstance(value, bpy.types.NodeSocket):
        tree.links.new(value, target)
    else:
        target.default_value = value


def math(tree, label, operation, a, b=0, clamp=False):
    n = node(tree, 'ShaderNodeMath', label)
    n.operation, n.use_clamp = operation, clamp
    put(tree, n.inputs[0], a)
    put(tree, n.inputs[1], b)
    return n.outputs[0]


def switch(tree, label, active, off, on):
    n = node(tree, 'CompositorNodeSwitch', label)
    for key, value in (('Switch', active), ('Off', off), ('On', on)):
        put(tree, n.inputs[key], value)
    return n.outputs[0]


def mix(tree, label, amount, a, b):
    n = node(tree, 'ShaderNodeMixRGB', label)
    for i, value in enumerate((amount, a, b)):
        put(tree, n.inputs[i], value)
    return n.outputs[0]


def alpha(tree, label, image, value):
    n = node(tree, 'CompositorNodeSetAlpha', label)
    put(tree, n.inputs['Image'], image)
    put(tree, n.inputs['Alpha'], value)
    n.inputs['Type'].default_value = 'Replace Alpha'
    return n.outputs[0]


def smooth(tree, label, value, low, high):
    n = node(tree, 'ShaderNodeMapRange', label)
    n.interpolation_type = 'SMOOTHSTEP'
    for key, setting in (('Value', value), ('From Min', low), ('From Max', high)):
        put(tree, n.inputs[key], setting)
    return n.outputs[0]


def dilate(tree, label, mask, pixels):
    n = node(tree, 'CompositorNodeDilateErode', label)
    put(tree, n.inputs['Mask'], mask)
    n.inputs['Type'].default_value = 'Steps'
    n.inputs['Size'].default_value = pixels
    return n.outputs[0]


def soften(tree, label, image, radius):
    n = node(tree, 'CompositorNodeBlur', label)
    put(tree, n.inputs['Image'], image)
    put(tree, n.inputs['Size'], radius if isinstance(radius, bpy.types.NodeSocket) else (radius, radius))
    n.inputs['Type'].default_value = 'Gaussian'
    n.inputs['Separable'].default_value = True
    return n.outputs[0]


def control(tree, scene, label, prop):
    out = node(tree, 'ShaderNodeValue', label).outputs[0]
    path = 'surface_paint_dof.' + prop
    value = scene.path_resolve(path)
    if isinstance(value, str):
        value = scene.surface_paint_dof.bl_rna.properties[prop].enum_items[value].value
    out.default_value = value
    d = out.driver_add('default_value').driver
    d.type = 'AVERAGE'
    v = d.variables.new()
    v.type = 'SINGLE_PROP'
    v.targets[0].id_type = 'SCENE'
    v.targets[0].id = scene
    v.targets[0].data_path = path
    return out


def brush_controls(tree, scene):
    settings = scene.surface_paint_dof
    style = control(tree, scene, 'Brush Style', 'brush_style')
    oil = math(tree, 'Oil Preset', 'COMPARE', style, 1.)
    low_texture = math(tree, 'Low Texture Preset', 'GREATER_THAN', style, 1.5)
    values = []
    for index, (prop, label) in enumerate(zip(looks.CHANNELS, ('Stroke Size', 'Shape Simplification', 'Stroke Definition'))):
        watercolor_value, oil_value, low_value = (
            control(tree, scene, f'{style_name} {label}', f'{path}.{prop}')
            for style_name, (path, _) in zip(('Watercolor', 'Oil', 'Low Texture'), looks.PROFILES.values()))
        # The style selectors and all three inputs are uniform scalars.
        choice = node(tree, 'ShaderNodeMix', 'Watercolor or Oil ' + label)
        for name, value in (('Factor', oil), ('A', watercolor_value), ('B', oil_value)):
            put(tree, choice.inputs[name], value)
        low_choice = node(tree, 'ShaderNodeMix', 'Active ' + label)
        for name, value in (('Factor', low_texture), ('A', choice.outputs[0]), ('B', low_value)):
            put(tree, low_choice.inputs[name], value)
        value = low_choice.outputs[0]
        if settings.use_legacy_look:
            legacy = control(tree, scene, 'Original ' + label, prop)
            offset = math(tree, label + ' Offset', 'SUBTRACT', value, settings.legacy_look[index])
            value = math(tree, label + ' with Animation', 'ADD', legacy, offset)
            limits = looks.SPF_BrushLook.bl_rna.properties[prop]
            bounded = node(tree, 'ShaderNodeClamp', label + ' Limits')
            for name, val in (('Value', value), ('Min', limits.hard_min), ('Max', limits.hard_max)):
                put(tree, bounded.inputs[name], val)
            value = bounded.outputs[0]
        values.append(value)
    return *values, low_texture


def load_asset():
    for group in bpy.data.node_groups:
        if group.get(ASSET):
            return group
    path = Path(__file__).parent / 'assets' / 'paint_filter.blend'
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        if 'Paint Filter' not in src.node_groups:
            raise RuntimeError('The bundled Paint Filter is missing.')
        dst.node_groups = ['Paint Filter']
    group = dst.node_groups[0]
    group.name = 'Surface Paint · Essentials Filter'
    group[ASSET] = True
    # Bypass image feedback in the two stroke guide paths (the coordinate
    # shift and the sample weights). Sharpness still sets the blur threshold.
    # Append our own copy so existing compositors keep the original asset.
    socket = group.interface.new_socket(name='Stable Under Lighting', in_out='INPUT', socket_type='NodeSocketBool')
    exposed = node(group, 'NodeGroupInput', 'Surface Paint Guide Settings')
    for output in exposed.outputs:
        output.hide = output.identifier != socket.identifier
    native_strength = group.nodes['Math.042'].outputs[0]
    destinations = [link.to_socket for link in native_strength.links]
    stable = exposed.outputs[socket.name]
    use_image = math(group, 'Use Image Detail for Stroke Guide', 'SUBTRACT', 1., stable)
    put(group, group.nodes['Mix'].inputs['Factor'], use_image)
    strength = math(group, 'Image Detail in Stroke Guide', 'MULTIPLY', native_strength, use_image)
    for target in destinations:
        put(group, target, strength)
    exposed.location = (-400, -1350)
    use_image.node.location = (-175, -1350)
    strength.node.location = (50, -1350)
    return group


def arrange(tree):
    parents = {n.name: [] for n in tree.nodes}
    for link in tree.links:
        parents[link.to_node.name].append(link.from_node.name)

    @cache
    def column(name):
        return max((column(upstream) + 1 for upstream in parents[name]), default=0)

    rows = {}
    for n in tree.nodes:
        col = column(n.name)
        row = rows.get(col, 0)
        n.location = (col * 210, -row * 200)
        rows[col] = row + 1


def brush_style(tree, style):
    # The Essentials group has two inputs named Texture. Socket_7 is the brush.
    for name in BRUSH_NODES:
        paint = tree.nodes.get(name)
        if paint and paint.bl_idname == 'CompositorNodeGroup':
            socket = next((s for s in paint.inputs if s.identifier == 'Socket_7'), None)
            if socket is not None:
                socket.default_value = 'Oil Paint' if style == 'OIL' else 'Watercolor'


def scaled_brush(tree, label, original_size, position, resolution):
    # The Essentials brush uses both Position / Size and Depth / Size to
    # position its noise field. Preserve both ratios for the integer pixel size.
    base = math(tree, label + ' Reference Size', 'FLOOR', original_size)
    pixels = math(tree, label + ' Pixel Size', 'MULTIPLY', base, resolution)
    pixels = math(tree, label + ' Whole Pixels', 'ROUND', pixels)
    pixels = math(tree, label + ' Minimum Size', 'MAXIMUM', pixels, 1.0)
    correction = math(tree, label + ' Coordinate Correction', 'DIVIDE', pixels, base)
    coords = node(tree, 'ShaderNodeVectorMath', label + ' Resolution-adjusted Anchor')
    coords.operation = 'SCALE'
    put(tree, coords.inputs[0], position)
    put(tree, coords.inputs['Scale'], correction)
    return pixels, coords.outputs[0], correction


def brush(tree, label, asset, image, size, position, tracking_depth, simplification, definition, pooling, stable):
    paint = node(tree, 'CompositorNodeGroup', label)
    paint.node_tree = asset
    for key, value in (('Image', image), ('Position', position), ('Use Tracking', True),
                       ('Depth', tracking_depth), ('Size', size), ('Accidental Colors', 0.0), ('Edge Breakup', 0),
                       ('Overlay Texture', 0.0), ('Pooling', pooling), ('Sharpness', definition),
                       ('Simplification', simplification), ('Stable Under Lighting', stable)):
        put(tree, paint.inputs[key], value)
    return paint.outputs


def boil(tree, scene, position, focus, size):
    amount = control(tree, scene, 'Boil Amount', 'boil_amount')
    hold = control(tree, scene, 'Boil Hold Frames', 'boil_hold')
    time = node(tree, 'CompositorNodeSceneTime', 'Scene Frame').outputs['Frame']
    frame = math(tree, 'One-based Boil Frame', 'SUBTRACT', time, 1)
    step = math(tree, 'Boil Step Position', 'DIVIDE', frame, hold)
    step = math(tree, 'Held Boil Step', 'FLOOR', step)
    phase = math(tree, 'Boil Evolution', 'MULTIPLY', step, .35)

    # Deform the existing surface coordinates with a slowly evolving field.
    # Hold the field's time, while the coordinates still move with the surface.
    noise = node(tree, 'ShaderNodeTexNoise', 'Surface Boil')
    noise.noise_dimensions = '4D'
    for key, value in (('Vector', position), ('W', phase), ('Scale', 5.), ('Detail', 1.)):
        put(tree, noise.inputs[key], value)
    offset = node(tree, 'ShaderNodeVectorMath', 'Centered Boil Offset')
    offset.operation = 'SUBTRACT'
    put(tree, offset.inputs[0], noise.outputs['Color'])
    offset.inputs[1].default_value = (.5, .5, .5)
    radius = math(tree, 'Boil Radius by Stroke Size', 'MULTIPLY', size, .006)
    enabled = math(tree, 'Boil Enabled', 'GREATER_THAN', amount, 0)

    def coordinates(prefix, strength):
        movement = node(tree, 'ShaderNodeVectorMath', prefix + ' Boil Displacement')
        movement.operation = 'SCALE'
        put(tree, movement.inputs[0], offset.outputs[0])
        put(tree, movement.inputs['Scale'], math(tree, prefix + ' Boil Scale', 'MULTIPLY', radius, strength))
        result = node(tree, 'ShaderNodeVectorMath', prefix + ' Boiled Coordinates')
        result.operation = 'ADD'
        put(tree, result.inputs[0], position)
        put(tree, result.inputs[1], movement.outputs[0])
        return switch(tree, prefix + ' Boil Bypass', enabled, position, result.outputs[0])

    strength = math(tree, 'Visible Boil', 'MULTIPLY', focus, amount)
    # Far paint fades through the depth mask. Keep the boil held at the same
    # scale there, so a focus pull cannot also move its stroke coordinates.
    return coordinates('Base', strength), coordinates('Far', amount)


def build(scene, tree, has_anchors, has_protected):
    # All input data refers to one Cycles view layer and the same camera image.
    for name, kind in (('Image', 'NodeSocketColor'), ('Depth', 'NodeSocketFloat'),
                       ('Position', 'NodeSocketVector'), ('Anchor', 'NodeSocketColor'),
                       ('Anchor Coverage', 'NodeSocketFloat'), ('Protected', 'NodeSocketFloat'),
                       ('Delivery Height Ratio', 'NodeSocketFloat')):
        socket = tree.interface.new_socket(name=name, in_out='INPUT', socket_type=kind)
        if name == 'Delivery Height Ratio':
            socket.default_value = 1.
    for name, kind in (('Image', 'NodeSocketColor'), ('Focus Mask', 'NodeSocketFloat'),
                       ('Stroke Pattern', 'NodeSocketColor'), ('Protection', 'NodeSocketFloat'),
                       ('Anchor Coverage', 'NodeSocketFloat')):
        tree.interface.new_socket(name=name, in_out='OUTPUT', socket_type=kind)
    inp = node(tree, 'NodeGroupInput', 'Cycles Passes').outputs
    out = node(tree, 'NodeGroupOutput', 'Surface Paint Output').inputs
    beauty, depth = inp['Image'], inp['Depth']
    amount = control(tree, scene, 'Paint Amount', 'amount')
    sharp_width = control(tree, scene, 'Sharp Zone', 'sharp_width')
    falloff = control(tree, scene, 'Focus Falloff', 'falloff')
    size, simplify, definition, low_texture = brush_controls(tree, scene)
    preview = control(tree, scene, 'Render Preview', 'diagnostic')

    scale_with_resolution = control(tree, scene, 'Scale with Resolution', 'scale_with_resolution')
    height = node(tree, 'CompositorNodeRelativeToPixel', 'Render Height Relative to 1080p')
    height.data_type, height.reference_dimension = 'FLOAT', 'Y'
    next(s for s in height.inputs if s.identifier == 'Float Value').default_value = 1 / 1080
    put(tree, height.inputs['Image'], beauty)
    # This is a uniform scalar even though the dimensions come from the render.
    delivery_height = math(tree, 'Height without Overscan', 'MULTIPLY',
                           height.outputs['Value'], inp['Delivery Height Ratio'])
    delta = math(tree, 'Render Scale Difference', 'SUBTRACT', delivery_height, 1.0)
    delta = math(tree, 'Enabled Render Scale Difference', 'MULTIPLY', delta, scale_with_resolution)
    resolution = math(tree, 'Brush Resolution Factor', 'ADD', 1.0, delta)

    camera = node(tree, 'GeometryNodeInputActiveCamera', 'Scene Camera')
    info = node(tree, 'GeometryNodeCameraInfo', 'Camera Focus')
    put(tree, info.inputs['Camera'], camera.outputs['Active Camera'])
    signed = math(tree, 'Distance from Focus', 'SUBTRACT', depth, info.outputs['Focus Distance'])
    distance = math(tree, 'Focus Distance Difference', 'ABSOLUTE', signed)
    distance = math(tree, 'Outside Sharp Zone', 'SUBTRACT', distance, sharp_width)
    valid_near = math(tree, 'Positive Depth', 'GREATER_THAN', depth, .00001)
    valid_far = math(tree, 'Finite Surface Depth', 'LESS_THAN', depth, 1e8)
    valid = math(tree, 'Has Surface Depth', 'MULTIPLY', valid_near, valid_far)
    ramp = smooth(tree, 'Soft Focus Falloff', distance, 0., falloff)
    focus = math(tree, 'Surface Focus Mask', 'MULTIPLY', ramp, valid)
    sharp = math(tree, 'Inside Sharp Zone', 'LESS_THAN', distance, 0.00001)
    sharp = math(tree, 'Sharp Visible Surface', 'MULTIPLY', sharp, valid)

    protected = inp['Protected']
    sample_guard = sharp
    if has_protected:
        # Keep mixed colors out of the brush samples, but use subpixel coverage
        # for the final image so a faint stroke cannot hold a solid strip of wall.
        protect = math(tree, 'Cut Protected Samples', 'GREATER_THAN', protected, 1 / 128)
        sample_guard = math(tree, 'Sharp and Protected Samples', 'MAXIMUM', sharp, protect)
        keep = smooth(tree, 'Protect Visible Coverage', protected, 0., .32)
        focus = math(tree, 'Focus with Exclusions', 'MULTIPLY', focus,
                     math(tree, 'Unprotected Coverage', 'SUBTRACT', 1., keep))

    # Use separate sample and output masks. The extra sampling pixel removes
    # mixed silhouette color before the filter can smear it onto the wall.
    expanded = dilate(tree, 'Remove Silhouette from Samples', sample_guard, 2)
    keep_samples = math(tree, 'Keep Out-of-focus Color', 'SUBTRACT', 1., expanded)
    cut = alpha(tree, 'Exclude Silhouette Colors', beauty, keep_samples)
    fill = node(tree, 'CompositorNodeInpaint', 'Extend Visible Background')
    put(tree, fill.inputs['Image'], cut)
    fill_size = math(tree, 'Extend by Brush Radius', 'MULTIPLY', size, 5.0)
    put(tree, fill.inputs['Size'], math(tree, 'Scaled Extension Radius', 'MULTIPLY', fill_size, resolution))

    position = inp['Position']
    coverage = inp['Anchor Coverage']
    if has_anchors:
        norm = math(tree, 'Safe Anchor Coverage', 'MAXIMUM', coverage, .0001)
        reciprocal = math(tree, 'Normalize Anchor Coverage', 'DIVIDE', 1., norm)
        scale = node(tree, 'ShaderNodeVectorMath', 'Anchored Surface Coordinates')
        scale.operation = 'SCALE'
        put(tree, scale.inputs[0], inp['Anchor'])
        put(tree, scale.inputs['Scale'], reciprocal)
        present = math(tree, 'Use Local Surface Anchor', 'GREATER_THAN', coverage, .50)
        coord = node(tree, 'ShaderNodeMix', 'World or Local Stroke Coordinates')
        coord.data_type = 'VECTOR'
        coord.factor_mode = 'UNIFORM'
        for key, value in ((0, present), (4, position), (5, scale.outputs[0])):
            put(tree, coord.inputs[key], value)
        position = coord.outputs[1]
        # Fade brush color at a mixed sample instead of interpolating two unrelated
        # coordinate spaces or letting the pattern flip as coverage crosses 50%.
        world = math(tree, 'World Anchor Confidence', 'SUBTRACT', 1.,
                     smooth(tree, 'Mixed World Samples', coverage, .12, .50))
        local = smooth(tree, 'Local Anchor Confidence', coverage, .50, .88)
        confident = math(tree, 'Reliable Stroke Anchor', 'MAXIMUM', world, local)
        focus = math(tree, 'Suppress Mixed Anchors', 'MULTIPLY', focus, confident)

    # Keep mixed-depth pixels next to a sharp subject.
    rim = dilate(tree, 'Keep Sharp Silhouette Rim', sharp, 1)
    rim_weight = math(tree, 'Paint Outside Sharp Rim', 'SUBTRACT', 1., rim)
    focus = math(tree, 'Final Focus Mask', 'MULTIPLY', focus, rim_weight)
    weight = math(tree, 'Visible Paint Amount', 'MULTIPLY', focus, amount)
    position, far_position = boil(tree, scene, position, focus, size)

    # The layers use fixed brush sizes and the same surface anchors during
    # focus pulls. Strength reveals larger color shapes without resizing a pattern.
    asset = load_asset()
    stable = control(tree, scene, 'Stable Under Lighting', 'stable_lighting')
    definition_scale = math(tree, 'Low Texture Definition Reduction', 'MULTIPLY', low_texture, .55)
    definition_scale = math(tree, 'Stroke Definition Factor', 'SUBTRACT', 1.0, definition_scale)
    definition = math(tree, 'Preset Stroke Definition', 'MULTIPLY', definition, definition_scale)
    low_simplify = math(tree, 'Low Texture Simplification', 'MULTIPLY', low_texture, 2.5)
    simplify = math(tree, 'Preset Shape Simplification', 'ADD', simplify, low_simplify)
    pooling_shift = math(tree, 'Low Texture Pigment Reduction', 'MULTIPLY', low_texture, .04)
    pooling = math(tree, 'Preset Pigment Pooling', 'SUBTRACT', .05, pooling_shift)

    fine_mapping = scaled_brush(tree, 'Fine', size, position, resolution)
    fine_radius = math(tree, 'Fine Color Radius', 'MULTIPLY', resolution, 3.0)
    fine_color = soften(tree, 'Fine Color Softening', fill.outputs[0], fine_radius)
    fine = brush(tree, BRUSH_NODES[0], asset, fine_color, *fine_mapping, simplify, definition, pooling, stable)
    put(tree, out['Stroke Pattern'], fine['Stroke Texture'])

    broad_reference = math(tree, 'Broad Stroke Size', 'MULTIPLY', size, 1.85)
    broad_mapping = scaled_brush(tree, 'Broad', broad_reference, position, resolution)
    # Gate the heavy branch with a uniform value. A depth-dependent Switch
    # would need both branches even at the lowest setting.
    use_broad = math(tree, 'Broad Paint Enabled', 'GREATER_THAN', amount, .34)
    broad_radius = math(tree, 'Broad Color Radius', 'MULTIPLY', size, .7)
    broad_color = soften(tree, 'Broad Color Softening', fill.outputs[0],
                         math(tree, 'Scaled Broad Color Radius', 'MULTIPLY', broad_radius, resolution))
    broad_simplify = math(tree, 'Broad Shape Simplification', 'MULTIPLY', simplify, 5.5 / 3)
    broad = brush(tree, BRUSH_NODES[1], asset, broad_color, *broad_mapping, broad_simplify, definition, pooling, stable)
    broad_weight = smooth(tree, 'Broader Shapes Farther from Focus', weight, .34, .92)
    layered = mix(tree, 'Fine to Broad Brushwork', broad_weight, fine['Image'], broad['Image'])
    painted = switch(tree, 'Skip Broad Brushwork at Low Amount', use_broad, fine['Image'], layered)

    far_amount = control(tree, scene, 'Larger Far Strokes', 'far_strokes')
    use_far = math(tree, 'Far Brushwork Enabled', 'GREATER_THAN', far_amount, 0.)
    behind = math(tree, 'Behind Focus Plane', 'GREATER_THAN', signed, 0.)
    distant = smooth(tree, 'Deep in Focus Falloff', focus, .50, 1.)
    far_weight = math(tree, 'Far Side of Falloff', 'MULTIPLY', behind, distant)
    far_weight = math(tree, 'Visible Far Brushwork', 'MULTIPLY', far_weight, far_amount)
    far_reference = math(tree, 'Far Stroke Size', 'MULTIPLY', broad_reference, 1.8)
    far_mapping = scaled_brush(tree, 'Far', far_reference, far_position, resolution)
    # Keep this guide independent of the beauty (including the silhouette
    # fill, which can change when a focus pull selects a different subject).
    far = brush(tree, BRUSH_NODES[2], asset, broad_color, *far_mapping, broad_simplify, definition, pooling, True)
    far_paint = mix(tree, 'Reveal Larger Far Strokes', far_weight, painted, far['Image'])
    painted = switch(tree, 'Skip Far Brushwork at Zero', use_far, painted, far_paint)
    brush_style(tree, scene.surface_paint_dof.brush_style)

    result = mix(tree, 'Paint Only Out-of-focus Surfaces', weight, beauty, painted)
    channels = node(tree, 'CompositorNodeSeparateColor', 'Original Alpha')
    put(tree, channels.inputs[0], beauty)
    result = alpha(tree, 'Restore Original Alpha', result, channels.outputs['Alpha'])
    enabled = math(tree, 'Paint Amount Enabled', 'GREATER_THAN', amount, 0)
    result = switch(tree, 'Zero Amount Bypass', enabled, beauty, result)
    for value, label, guide in ((1, 'Focus Mask', focus), (2, 'Protection Coverage', protected),
                                (3, 'Local Anchor Coverage', coverage)):
        active = math(tree, 'Show ' + label, 'COMPARE', preview, value)
        # Compare uses its third input as epsilon.
        active.node.inputs[2].default_value = .1
        result = switch(tree, label + ' Preview', active, result, guide)
    put(tree, out['Image'], result)
    put(tree, out['Focus Mask'], focus)
    put(tree, out['Protection'], protected)
    put(tree, out['Anchor Coverage'], coverage)
    arrange(tree)
